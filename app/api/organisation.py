"""Organisation management routes (doc §5.4, workflow 14).

Department creation / structure mapping beneath the organisation. Admin only
(RBAC permission `org:manage`).
"""
from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status

from app.domain.organisation import organisation_service
from app.edge.gateway import Principal, require_permission
from app.models.schemas import DepartmentInput
from app.sor.acl import acl

router = APIRouter(prefix="/organisation", tags=["organisation"])


@router.post("/departments", status_code=status.HTTP_201_CREATED)
def create_department(
    req: DepartmentInput,
    principal: Annotated[Principal, Depends(require_permission("org:manage"))],
) -> dict:
    if principal.org_id != req.organisation_id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="cross-organisation access denied")
    try:
        dept = organisation_service.create_department(
            req.organisation_id,
            {"name": req.name, "parent_department_id": req.parent_department_id},
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    return dept


@router.get("/departments")
def list_departments(principal: Annotated[Principal, Depends(require_permission("org:manage"))]) -> dict:
    return {"departments": acl.departments_for_org(principal.org_id)}
