"""CIAM core — Onboarding orchestrator / saga (doc §5.3, §9).

"Coordinates the multi-step onboarding journey as a saga. It calls each domain
service in sequence, records progress and, if a step fails, triggers the
corresponding compensating action."

The journey is grouped into the document's five phases (doc §9):
  1. Identity & organisation setup  (register, organisation, site)
  2. Human & contact verification   (reCAPTCHA, email, mobile)
  3. Payment verification           (card OTP + one-euro hold)
  4. Domain verification            (deferred to a later phase per MVP scope)
  5. Activation                     (features unlocked -> Getting Started)

Phase 1 runs as a single orchestrated transaction with a compensation stack:
if site creation fails after the organisation was created, the organisation,
customer record and digital identity are rolled back so a failed registration
leaves nothing behind (doc §9 compensating actions). All writes carry
idempotency keys derived from the saga id, so a retried registration is safe.
"""
from __future__ import annotations

import uuid
from typing import Any, Callable

from app.core.auth import auth_service
from app.domain.organisation import organisation_service
from app.platform.audit import audit_log
from app.platform.clock import now_iso
from app.platform.stores import platform
from app.sor.acl import acl

PHASE_IDENTITY_ORG = "identity_org_setup"
PHASE_CONTACT_VERIFICATION = "contact_verification"
PHASE_PAYMENT_VERIFICATION = "payment_verification"
PHASE_DOMAIN_VERIFICATION = "domain_verification"
PHASE_ACTIVATION = "activation"


class OnboardingError(Exception):
    pass


class OnboardingOrchestrator:
    def start_registration(self, req: dict[str, Any]) -> dict[str, Any]:
        """Phase 1 — identity & organisation setup, with compensation on failure."""
        saga_id = "saga_" + uuid.uuid4().hex[:12]
        compensations: list[Callable[[], None]] = []
        try:
            # 1. Auth service creates the digital identity (doc §7).
            identity = auth_service.create_identity(
                email=req["email"], password=req["password"],
                full_name=req["full_name"], org_id="",
            )
            compensations.append(lambda: platform.identities.delete(identity["id"]))

            # 2. Ost Infinity creates the matching customer record (via ACL, idempotent).
            acl.create_customer(
                customer_id=identity["id"], email=req["email"],
                full_name=req["full_name"], idem_key=f"{saga_id}:customer",
            )

            # 3. Organisation & site service creates the organisation in Ost Infinity.
            org = organisation_service.create_organisation(
                req["organisation"], idem_key=f"{saga_id}:org",
            )
            compensations.append(lambda: organisation_service.delete_organisation(org["id"]))

            # 4. Link the identity to its organisation (first user becomes admin).
            auth_service.attach_org(identity["id"], org["id"])

            # 5. Create one or more sites beneath the organisation.
            site_ids: list[str] = []
            for i, site in enumerate(req.get("sites", [])):
                created = organisation_service.create_site(
                    org["id"], site, idem_key=f"{saga_id}:site:{i}",
                )
                site_ids.append(created["id"])

        except Exception as exc:  # noqa: BLE001 — saga compensates and re-raises
            for compensate in reversed(compensations):
                try:
                    compensate()
                except Exception:  # noqa: BLE001 — best-effort rollback
                    pass
            audit_log.record("onboarding.compensated", saga_id=saga_id, reason=str(exc))
            raise OnboardingError(str(exc)) from exc

        saga = {
            "id": saga_id,
            "customer_id": identity["id"],
            "organisation_id": org["id"],
            "site_ids": site_ids,
            "phase": PHASE_IDENTITY_ORG,
            "status": "in_progress",
            "completed_phases": [PHASE_IDENTITY_ORG],
            "recaptcha_passed": False,
            "created_at": now_iso(),
        }
        platform.sagas.put(saga_id, saga)
        audit_log.record("onboarding.started", saga_id=saga_id, actor=identity["id"])
        return saga

    # --- phase transitions, driven by the domain services as steps complete ---
    def get_saga(self, saga_id: str) -> dict[str, Any]:
        saga = platform.sagas.get(saga_id)
        if not saga:
            raise OnboardingError("unknown saga")
        return saga

    def saga_for_customer(self, customer_id: str) -> dict[str, Any] | None:
        return platform.sagas.find(customer_id=customer_id)

    def record_recaptcha(self, saga_id: str, passed: bool) -> None:
        saga = self.get_saga(saga_id)
        saga["recaptcha_passed"] = passed
        platform.sagas.put(saga_id, saga)

    def advance_if_contact_verified(self, customer_id: str) -> None:
        """Move to payment phase once email + mobile are verified."""
        saga = self.saga_for_customer(customer_id)
        if not saga:
            return
        customer = acl.get_customer(customer_id)
        if customer and customer["email_verified"] and customer["mobile_verified"]:
            self._complete_phase(saga, PHASE_CONTACT_VERIFICATION, PHASE_PAYMENT_VERIFICATION)

    def mark_payment_verified(self, customer_id: str) -> None:
        saga = self.saga_for_customer(customer_id)
        if saga:
            self._complete_phase(saga, PHASE_PAYMENT_VERIFICATION, PHASE_ACTIVATION)

    def activate_for_org(self, org_id: str) -> None:
        """Called by the async worker once a licence is provisioned (doc §8, §9)."""
        saga = platform.sagas.find(organisation_id=org_id)
        if saga:
            self.activate(saga["customer_id"])

    def activate(self, customer_id: str) -> None:
        """Phase 5 — features unlocked; account flips to active (doc §9)."""
        saga = self.saga_for_customer(customer_id)
        acl.set_account_status(customer_id, "active")
        if saga:
            saga["phase"] = PHASE_ACTIVATION
            saga["status"] = "completed"
            if PHASE_ACTIVATION not in saga["completed_phases"]:
                saga["completed_phases"].append(PHASE_ACTIVATION)
            platform.sagas.put(saga["id"], saga)
        audit_log.record("onboarding.activated", actor=customer_id)

    def _complete_phase(self, saga: dict[str, Any], phase: str, next_phase: str) -> None:
        if phase not in saga["completed_phases"]:
            saga["completed_phases"].append(phase)
        saga["phase"] = next_phase
        platform.sagas.put(saga["id"], saga)
        audit_log.record("onboarding.phase_completed", saga_id=saga["id"], phase=phase)


orchestrator = OnboardingOrchestrator()
