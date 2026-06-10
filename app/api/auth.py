"""Auth routes (doc §5.3, §11.2, workflow 8).

Login validates credentials, applies MFA where required, and issues a short-lived
access JWT (with entitlement claims) plus a rotating refresh token kept in an
HTTP-only cookie (doc §12). /auth/refresh rotates the pair so the user is not
bounced to the login screen mid-session.
"""
from __future__ import annotations

from fastapi import APIRouter, HTTPException, Response, status

from app.core.auth import AuthError, auth_service
from app.core.mfa import mfa_service
from app.models.schemas import LoginRequest, RefreshRequest, TokenResponse
from app.sor.acl import acl

router = APIRouter(prefix="/auth", tags=["auth"])


def _set_refresh_cookie(response: Response, refresh_token: str) -> None:
    # HTTP-only cookie — not exposed to JavaScript (doc §12 token strategy).
    response.set_cookie(
        key="refresh_token", value=refresh_token, httponly=True,
        secure=True, samesite="strict", max_age=1_209_600,
    )


@router.post("/login", response_model=TokenResponse)
def login(req: LoginRequest, response: Response) -> TokenResponse:
    try:
        identity = auth_service.authenticate(req.email, req.password)
    except AuthError as exc:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=str(exc))

    # Workflow 17: a suspended/closed account is blocked from logging in.
    customer = acl.get_customer(identity["id"])
    if customer and customer["account_status"] in ("suspended", "closed"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"account is {customer['account_status']}",
        )

    # Risk-based step-up MFA (doc §11.2). Admins are always challenged in the MVP.
    if identity["role"] == "admin":
        if req.mfa_code is None:
            code = mfa_service.issue_mfa_challenge(identity["id"])
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail={"mfa_required": True, "dev_mfa_code": code},
            )
        if not mfa_service.verify_mfa(identity["id"], req.mfa_code):
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="invalid MFA code")

    access_token, expires_in, refresh_token, entitlements = auth_service.issue_tokens(identity)
    mfa_service.create_session(identity["id"])
    _set_refresh_cookie(response, refresh_token)
    return TokenResponse(access_token=access_token, expires_in=expires_in, entitlements=entitlements)


@router.post("/refresh", response_model=TokenResponse)
def refresh(req: RefreshRequest, response: Response) -> TokenResponse:
    try:
        access_token, expires_in, refresh_token, entitlements = auth_service.rotate_refresh_token(req.refresh_token)
    except AuthError as exc:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=str(exc))
    _set_refresh_cookie(response, refresh_token)
    return TokenResponse(access_token=access_token, expires_in=expires_in, entitlements=entitlements)
