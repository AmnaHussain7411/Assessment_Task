"""CIAM core — Auth service (doc §5.3, §7, workflows 1, 8).

"Issues and validates tokens. On login it verifies credentials and returns a
short-lived access JWT and a longer-lived rotating refresh token... It owns the
digital identity stored in the identity database."

This service owns the *only* thing CIAM stores about a person: their digital
identity (credential + user principal) in the identity store (PostgreSQL
stand-in). The customer's master data lives in Ost Infinity (doc §7).
"""
from __future__ import annotations

import hashlib
import secrets
import uuid

from app.config import settings
from app.core.tokens import issue_access_token
from app.domain.licensing import ROLE_ADMIN, ROLE_STANDARD, licensing_service
from app.platform.audit import audit_log
from app.platform.clock import now
from app.platform.stores import platform


class AuthError(Exception):
    """Raised for any authentication failure (mapped to 401 at the edge)."""


def _hash_password(password: str, salt: str | None = None) -> str:
    salt = salt or secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), 200_000).hex()
    return f"{salt}${digest}"


def _verify_password(password: str, stored: str) -> bool:
    salt, _ = stored.split("$", 1)
    return secrets.compare_digest(_hash_password(password, salt), stored)


class AuthService:
    # --- workflow 1: create the digital identity ---
    def create_identity(self, email: str, password: str, full_name: str,
                        org_id: str, role: str = ROLE_ADMIN) -> dict:
        if platform.identities.find(email=email.lower()):
            raise AuthError("an identity with this email already exists")
        identity_id = "usr_" + uuid.uuid4().hex[:12]
        identity = {
            "id": identity_id,
            "email": email.lower(),
            "full_name": full_name,
            "password_hash": _hash_password(password),
            "org_id": org_id,
            "role": role,  # first user of an org is its admin (doc §5.4 RBAC)
            "created_at": now().isoformat(),
        }
        platform.identities.put(identity_id, identity)
        audit_log.record("auth.identity_created", actor=identity_id, email=email.lower())
        return identity

    def attach_org(self, identity_id: str, org_id: str) -> None:
        identity = platform.identities.get(identity_id)
        if identity:
            identity["org_id"] = org_id
            platform.identities.put(identity_id, identity)

    # --- workflow 8: login ---
    def authenticate(self, email: str, password: str) -> dict:
        identity = platform.identities.find(email=email.lower())
        if not identity or not _verify_password(password, identity["password_hash"]):
            audit_log.record("auth.login_failed", email=email.lower())
            raise AuthError("invalid credentials")
        return identity

    def issue_tokens(self, identity: dict) -> tuple[str, int, str, list[str]]:
        """Return (access_token, expires_in, refresh_token, entitlements)."""
        entitlements = licensing_service.resolve_entitlements(identity["org_id"])
        permissions = licensing_service.permissions_for_role(identity["role"])
        access_token, expires_in = issue_access_token(
            subject=identity["id"],
            org_id=identity["org_id"],
            role=identity["role"],
            entitlements=entitlements,
            permissions=permissions,
        )
        refresh_token = self._issue_refresh_token(identity["id"])
        audit_log.record("auth.login_succeeded", actor=identity["id"])
        return access_token, expires_in, refresh_token, entitlements

    def _issue_refresh_token(self, identity_id: str) -> str:
        token = secrets.token_urlsafe(48)
        platform.refresh_tokens.put(
            token,
            {"identity_id": identity_id,
             "expires_at": now().timestamp() + settings.REFRESH_TOKEN_TTL_SECONDS,
             "used": False},
        )
        return token

    def rotate_refresh_token(self, refresh_token: str) -> tuple[str, int, str, list[str]]:
        """Rotating refresh (doc §12): old token is single-use; issue a fresh pair."""
        rec = platform.refresh_tokens.get(refresh_token)
        if not rec or rec["used"] or rec["expires_at"] < now().timestamp():
            raise AuthError("invalid or expired refresh token")
        rec["used"] = True
        platform.refresh_tokens.put(refresh_token, rec)
        identity = platform.identities.get(rec["identity_id"])
        if not identity:
            raise AuthError("identity no longer exists")
        return self.issue_tokens(identity)


auth_service = AuthService()
