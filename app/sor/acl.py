"""System of record — Anti-corruption layer (doc §5.6, §3, §7, §14).

"A deliberate boundary in front of Ost Infinity. It translates the CIAM domain
model into the Ost Infinity API, enforces idempotency keys, and ensures that a
change on either side does not ripple across the whole platform."

Every write to the system of record passes through here. The idempotency cache
guarantees that a retried saga step (or a replayed event) never creates a
duplicate organisation or double-assigns a licence — the cornerstone of the
document's "idempotent integration" principle (§3).
"""
from __future__ import annotations

import threading
from typing import Any, Callable

from app.platform.audit import audit_log
from app.sor.ost_infinity import ost_infinity


class AntiCorruptionLayer:
    def __init__(self) -> None:
        self._idempotency: dict[str, Any] = {}
        self._lock = threading.Lock()

    def _idempotent(self, key: str | None, op: Callable[[], Any]) -> Any:
        """Run `op` at most once per idempotency key; replay returns the first result."""
        if key is None:
            return op()
        with self._lock:
            if key in self._idempotency:
                return self._idempotency[key]
        result = op()
        with self._lock:
            self._idempotency[key] = result
        return result

    # --- customer master data ---
    def create_customer(self, *, customer_id: str, email: str, full_name: str,
                         idem_key: str | None = None) -> dict[str, Any]:
        def op() -> dict[str, Any]:
            rec = ost_infinity.create_customer(customer_id=customer_id, email=email, full_name=full_name)
            audit_log.record("sor.customer.created", actor=customer_id, customer_id=customer_id)
            return rec
        return self._idempotent(idem_key, op)

    def set_account_status(self, customer_id: str, status: str) -> dict[str, Any]:
        rec = ost_infinity.set_account_status(customer_id, status)
        audit_log.record("sor.customer.status_changed", actor=customer_id, status=status)
        return rec

    def mark_verified(self, customer_id: str, field: str) -> dict[str, Any]:
        return ost_infinity.mark_verified(customer_id, field)

    def get_customer(self, customer_id: str) -> dict[str, Any] | None:
        return ost_infinity.get_customer(customer_id)

    # --- organisation & site ---
    def create_organisation(self, profile: dict[str, Any], idem_key: str | None = None) -> dict[str, Any]:
        def op() -> dict[str, Any]:
            rec = ost_infinity.create_organisation(profile)
            audit_log.record("sor.organisation.created", organisation_id=rec["id"])
            return rec
        return self._idempotent(idem_key, op)

    def delete_organisation(self, org_id: str) -> None:
        ost_infinity.delete_organisation(org_id)
        audit_log.record("sor.organisation.deleted", organisation_id=org_id)

    def create_site(self, org_id: str, profile: dict[str, Any], idem_key: str | None = None) -> dict[str, Any]:
        def op() -> dict[str, Any]:
            rec = ost_infinity.create_site(org_id, profile)
            audit_log.record("sor.site.created", organisation_id=org_id, site_id=rec["id"])
            return rec
        return self._idempotent(idem_key, op)

    # --- subscription & licences ---
    def upsert_subscription(self, org_id: str, product: str, state: str) -> dict[str, Any]:
        return ost_infinity.upsert_subscription(org_id, product, state)

    def assign_licence(self, org_id: str, product: str, idem_key: str | None = None) -> dict[str, Any]:
        def op() -> dict[str, Any]:
            rec = ost_infinity.assign_licence(org_id, product)
            audit_log.record("sor.licence.assigned", organisation_id=org_id, product=product)
            return rec
        return self._idempotent(idem_key, op)

    def subscriptions_for_org(self, org_id: str) -> list[dict[str, Any]]:
        return ost_infinity.subscriptions_for_org(org_id)

    def get_organisation(self, org_id: str) -> dict[str, Any] | None:
        return ost_infinity.get_organisation(org_id)

    def sites_for_org(self, org_id: str) -> list[dict[str, Any]]:
        return ost_infinity.sites_for_org(org_id)

    # --- domain verification (workflow 11) ---
    def set_org_domain_verified(self, org_id: str, domain: str) -> dict[str, Any]:
        rec = ost_infinity.set_org_domain_verified(org_id, domain)
        audit_log.record("sor.organisation.domain_verified", organisation_id=org_id, domain=domain)
        return rec

    # --- departments (workflow 14) ---
    def create_department(self, org_id: str, profile: dict[str, Any], idem_key: str | None = None) -> dict[str, Any]:
        def op() -> dict[str, Any]:
            rec = ost_infinity.create_department(org_id, profile)
            audit_log.record("sor.department.created", organisation_id=org_id, department_id=rec["id"])
            return rec
        return self._idempotent(idem_key, op)

    def departments_for_org(self, org_id: str) -> list[dict[str, Any]]:
        return ost_infinity.departments_for_org(org_id)

    # --- payment preferences (workflow 9) ---
    def upsert_payment_method(self, org_id: str, method: dict[str, Any]) -> dict[str, Any]:
        rec = ost_infinity.upsert_payment_method(org_id, method)
        audit_log.record("sor.payment_method.updated", organisation_id=org_id)
        return rec

    def get_payment_method(self, org_id: str) -> dict[str, Any] | None:
        return ost_infinity.get_payment_method(org_id)

    def reset(self) -> None:
        with self._lock:
            self._idempotency.clear()


acl = AntiCorruptionLayer()
