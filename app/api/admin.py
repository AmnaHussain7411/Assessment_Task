"""Admin routes (doc §5.4, workflow 17, 12).

Suspend / close account. Authenticated administrators only (RBAC permission
`account:manage`). On a state change the account is updated in Ost Infinity and
CIAM restricts or blocks login and access accordingly — existing sessions are
ended for a suspended/closed account.
"""
from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status

from app.core.mfa import mfa_service
from app.edge.gateway import Principal, require_permission
from app.models.schemas import AccountStateRequest
from app.platform.stores import platform
from app.sor.acl import acl

router = APIRouter(prefix="/admin", tags=["admin"])

_VALID_STATES = {"active", "suspended", "closed"}


@router.post("/account/state")
def set_account_state(
    req: AccountStateRequest,
    principal: Annotated[Principal, Depends(require_permission("account:manage"))],
) -> dict:
    if req.state not in _VALID_STATES:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="invalid account state")
    if not acl.get_customer(req.customer_id):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="unknown customer")
    acl.set_account_status(req.customer_id, req.state)
    if req.state in ("suspended", "closed"):
        mfa_service.end_sessions_for(req.customer_id)
    return {"customer_id": req.customer_id, "state": req.state, "changed_by": principal.id}


@router.get("/console")
def admin_console(
    principal: Annotated[Principal, Depends(require_permission("org:manage"))],
) -> dict:
    """Workflow 12 — admin console: organisation profile, subscriptions, users,
    departments and sites, governed by RBAC role claims (doc §5.4)."""
    org_id = principal.org_id
    users = [
        {"id": i["id"], "email": i["email"], "role": i["role"]}
        for i in platform.identities.all() if i.get("org_id") == org_id
    ]
    return {
        "organisation": acl.get_organisation(org_id),
        "subscriptions": acl.subscriptions_for_org(org_id),
        "sites": acl.sites_for_org(org_id),
        "departments": acl.departments_for_org(org_id),
        "payment_method": acl.get_payment_method(org_id),
        "users": users,
    }
