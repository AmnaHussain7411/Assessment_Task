"""CIAM core — token strategy (doc §5.3 Auth service, §12 token strategy).

Short-lived access JWT carrying entitlement claims, plus a longer-lived rotating
refresh token. Signing key comes from the secrets vault, never hard-coded.
"""
from __future__ import annotations

import uuid

import jwt

from app.config import settings
from app.platform.clock import now
from app.platform.vault import vault


def issue_access_token(*, subject: str, org_id: str, role: str,
                       entitlements: list[str], permissions: list[str]) -> tuple[str, int]:
    """Return (jwt, expires_in_seconds). Entitlements are stamped as claims (doc §6)."""
    issued = now()
    expires_in = settings.ACCESS_TOKEN_TTL_SECONDS
    claims = {
        "iss": settings.JWT_ISSUER,
        "sub": subject,
        "org": org_id,
        "role": role,
        "entitlements": entitlements,  # products the user may open (gateway enforces)
        "permissions": permissions,    # RBAC permissions
        "iat": int(issued.timestamp()),
        "exp": int(issued.timestamp()) + expires_in,
        "jti": uuid.uuid4().hex,
    }
    token = jwt.encode(claims, vault.get("jwt_signing_key"), algorithm=settings.JWT_ALGORITHM)
    return token, expires_in


def decode_access_token(token: str) -> dict:
    """Validate signature, issuer and expiry. Raises jwt exceptions on failure."""
    return jwt.decode(
        token,
        vault.get("jwt_signing_key"),
        algorithms=[settings.JWT_ALGORITHM],
        issuer=settings.JWT_ISSUER,
        options={"require": ["exp", "iat", "sub"]},
    )
