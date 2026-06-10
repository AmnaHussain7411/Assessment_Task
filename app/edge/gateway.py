"""Edge — API gateway (doc §5.2, §6, §12).

"The single entry point for all API traffic. It... validates the JWT and its
entitlement claims, enforces per-user and per-endpoint rate limits... and routes
each request to the correct internal service. It also enforces the entitlement
gate that decides whether a user may open a given product."

Implemented as FastAPI middleware + dependencies:
  * RateLimitMiddleware — per-client + per-endpoint sliding window (credential
    stuffing / OTP abuse mitigation, doc §12).
  * require_principal   — validates the JWT and returns the caller principal.
  * require_permission  — RBAC check for admin-only routes.
  * entitlement_gate    — the product entitlement check (doc §6).
"""
from __future__ import annotations

import time
from collections import defaultdict, deque
from typing import Annotated

import jwt
from fastapi import Depends, Header, HTTPException, Request, status
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import JSONResponse

from app.config import settings
from app.core.tokens import decode_access_token
from app.platform.audit import audit_log


# --- rate limiting -----------------------------------------------------------
class RateLimitMiddleware(BaseHTTPMiddleware):
    def __init__(self, app) -> None:
        super().__init__(app)
        self._hits: dict[str, deque] = defaultdict(deque)

    async def dispatch(self, request: Request, call_next):
        client = request.client.host if request.client else "anonymous"
        key = f"{client}:{request.url.path}"
        window_start = time.monotonic() - settings.RATE_LIMIT_WINDOW_SECONDS
        hits = self._hits[key]
        while hits and hits[0] < window_start:
            hits.popleft()
        if len(hits) >= settings.RATE_LIMIT_MAX_REQUESTS:
            audit_log.record("gateway.rate_limited", actor=client, path=request.url.path)
            return JSONResponse(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                content={"detail": "rate limit exceeded"},
            )
        hits.append(time.monotonic())
        return await call_next(request)


# --- JWT validation + principal ----------------------------------------------
class Principal:
    def __init__(self, claims: dict) -> None:
        self.id: str = claims["sub"]
        self.org_id: str = claims.get("org", "")
        self.role: str = claims.get("role", "standard")
        self.entitlements: list[str] = claims.get("entitlements", [])
        self.permissions: list[str] = claims.get("permissions", [])


def require_principal(authorization: Annotated[str | None, Header()] = None) -> Principal:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="missing bearer token")
    token = authorization.split(" ", 1)[1]
    try:
        claims = decode_access_token(token)
    except jwt.ExpiredSignatureError:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="token expired")
    except jwt.InvalidTokenError:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="invalid token")
    return Principal(claims)


def require_permission(permission: str):
    """Dependency factory: enforce an RBAC permission claim (doc §5.4, workflow 12)."""
    def _dep(principal: Annotated[Principal, Depends(require_principal)]) -> Principal:
        if permission not in principal.permissions:
            audit_log.record("gateway.permission_denied", actor=principal.id, permission=permission)
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=f"missing permission: {permission}")
        return principal
    return _dep


def entitlement_gate(product: str):
    """Dependency factory: the product entitlement check (doc §6).

    Being logged out is simply the absence of any entitlement; an authenticated
    user without the product's claim is refused at the gate.
    """
    def _dep(principal: Annotated[Principal, Depends(require_principal)]) -> Principal:
        if product not in principal.entitlements:
            audit_log.record("gateway.entitlement_denied", actor=principal.id, product=product)
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"not entitled to product: {product}",
            )
        return principal
    return _dep
