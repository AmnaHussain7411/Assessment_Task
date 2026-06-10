"""Domain service — Verification (doc §5.4, workflows 5, 6, 10, 11).

"Owns email, mobile and domain verification — generating one-time passwords and
the DNS TXT / CNAME records and confirming ownership." On confirmation it marks
the relevant flag verified in Ost Infinity (through the ACL).

The email/SMS providers are external; here they are mocked but the generated OTP
is returned to the caller in the MVP so the flow is demonstrable end-to-end
(in production the code is only ever sent over the channel, never returned).
"""
from __future__ import annotations

import secrets
import uuid

from app.config import settings
from app.platform.audit import audit_log
from app.platform.clock import now, now_iso
from app.platform.stores import platform
from app.sor.acl import acl


class VerificationService:
    def _issue_otp(self, customer_id: str, channel: str) -> str:
        code = "".join(secrets.choice("0123456789") for _ in range(settings.OTP_LENGTH))
        platform.otps.put(
            f"{customer_id}:{channel}",
            {
                "customer_id": customer_id,
                "channel": channel,
                "code": code,
                "expires_at": now().timestamp() + settings.OTP_TTL_SECONDS,
                "consumed": False,
            },
        )
        audit_log.record("verification.otp_issued", actor=customer_id, channel=channel)
        return code

    # --- email (workflow 5) ---
    def send_email_otp(self, customer_id: str) -> str:
        # mock email provider send
        return self._issue_otp(customer_id, "email")

    # --- mobile (workflow 6) ---
    def send_mobile_otp(self, customer_id: str, mobile_number: str) -> str:
        # mock SMS provider send (external synchronous edge, doc §8)
        return self._issue_otp(customer_id, "mobile")

    def verify_otp(self, customer_id: str, channel: str, code: str) -> bool:
        rec = platform.otps.get(f"{customer_id}:{channel}")
        if not rec or rec["consumed"]:
            return False
        if rec["expires_at"] < now().timestamp():
            return False
        if not secrets.compare_digest(rec["code"], code):
            return False
        rec["consumed"] = True
        platform.otps.put(f"{customer_id}:{channel}", rec)
        field = "email_verified" if channel == "email" else "mobile_verified"
        acl.mark_verified(customer_id, field)
        audit_log.record("verification.confirmed", actor=customer_id, channel=channel)
        return True

    # --- domain (workflows 10, 11) ---
    def generate_domain_records(self, org_id: str, domain: str) -> dict[str, str]:
        """Workflow 10 — auto-generate the TXT/CNAME records for the org to add."""
        token = uuid.uuid4().hex
        expected = f"vixa-site-verification={token}"
        platform.otps.put(f"domain:{org_id}", {"domain": domain, "expected": expected})
        return {
            "type": "TXT",
            "host": f"_vixa-verify.{domain}",
            "value": expected,
            "ttl": "3600",
            "created_at": now_iso(),
        }

    def verify_domain(self, org_id: str, dns_value: str | None = None) -> bool:
        """Workflow 11 — check the DNS record and mark the org domain-verified.

        `dns_value` simulates what a DNS TXT lookup returns. When omitted the MVP
        simulates a correctly-published record (success); a wrong value fails.
        """
        rec = platform.otps.get(f"domain:{org_id}")
        if not rec:
            return False
        looked_up = dns_value if dns_value is not None else rec["expected"]
        if not secrets.compare_digest(looked_up, rec["expected"]):
            audit_log.record("verification.domain_failed", organisation_id=org_id)
            return False
        acl.set_org_domain_verified(org_id, rec["domain"])
        return True


verification_service = VerificationService()
