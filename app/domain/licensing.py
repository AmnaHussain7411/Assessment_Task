"""Domain service — Licensing and RBAC (doc §5.4, §6, workflows 16, 12).

"Assigns licences to products once payment clears, resolves entitlements, and
manages roles, permissions and account state."

Entitlement resolution (doc §6) reads subscription/licence state from Ost
Infinity (via the ACL) and produces the set of products a user may open. These
become the JWT claims the API gateway enforces. ViXa Platform is the base
product every onboarded customer always receives.
"""
from __future__ import annotations

from app.config import settings
from app.platform.audit import audit_log
from app.sor.acl import acl

# RBAC roles (doc §5.4, workflow 12 — admin/standard for the MVP).
ROLE_ADMIN = "admin"
ROLE_STANDARD = "standard"
ROLE_PERMISSIONS = {
    ROLE_ADMIN: {"org:manage", "billing:manage", "users:manage", "account:manage", "product:open"},
    ROLE_STANDARD: {"product:open"},
}


class LicensingService:
    def provision_licence(self, org_id: str, product: str, idem_key: str | None = None) -> dict:
        """Workflow 16 — invoked by the async worker on confirmed payment."""
        if product not in settings.PRODUCTS:
            raise ValueError(f"unknown product: {product}")
        licence = acl.assign_licence(org_id, product, idem_key=idem_key)
        audit_log.record("licensing.provisioned", organisation_id=org_id, product=product)
        return licence

    def resolve_entitlements(self, org_id: str) -> list[str]:
        """Doc §6 — resolve subscription/licence state into a set of products."""
        entitlements = {settings.BASE_PRODUCT}  # ViXa Platform is always available
        for sub in acl.subscriptions_for_org(org_id):
            if sub["state"] == "active":
                entitlements.add(sub["product"])
        return sorted(entitlements)

    def permissions_for_role(self, role: str) -> list[str]:
        return sorted(ROLE_PERMISSIONS.get(role, ROLE_PERMISSIONS[ROLE_STANDARD]))


licensing_service = LicensingService()
