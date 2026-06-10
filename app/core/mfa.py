"""CIAM core — MFA and session (doc §5.3).

"Sends and verifies one-time passwords (email and SMS) during sensitive steps,
supports single sign-on, and holds session state in Redis so it is shared across
instances." Sessions live in the platform `sessions` store (the Redis stand-in).
"""
from __future__ import annotations

import secrets
import uuid

from app.config import settings
from app.platform.audit import audit_log
from app.platform.clock import now
from app.platform.stores import platform


class MfaSessionService:
    # --- MFA step-up (doc §11.2: risk-based step-up OTP) ---
    def issue_mfa_challenge(self, customer_id: str) -> str:
        code = "".join(secrets.choice("0123456789") for _ in range(settings.OTP_LENGTH))
        platform.otps.put(
            f"{customer_id}:mfa",
            {"customer_id": customer_id, "channel": "mfa", "code": code,
             "expires_at": now().timestamp() + settings.OTP_TTL_SECONDS, "consumed": False},
        )
        audit_log.record("mfa.challenge_issued", actor=customer_id)
        return code

    def verify_mfa(self, customer_id: str, code: str | None) -> bool:
        rec = platform.otps.get(f"{customer_id}:mfa")
        if not rec or rec["consumed"] or not code:
            return False
        if rec["expires_at"] < now().timestamp() or not secrets.compare_digest(rec["code"], code):
            return False
        rec["consumed"] = True
        platform.otps.put(f"{customer_id}:mfa", rec)
        return True

    # --- sessions (Redis stand-in) ---
    def create_session(self, customer_id: str) -> str:
        session_id = uuid.uuid4().hex
        platform.sessions.put(session_id, {"customer_id": customer_id, "created_at": now().timestamp()})
        return session_id

    def end_sessions_for(self, customer_id: str) -> None:
        for s in platform.sessions.all():
            if s.get("customer_id") == customer_id:
                # mark as revoked
                s["revoked"] = True


mfa_service = MfaSessionService()
