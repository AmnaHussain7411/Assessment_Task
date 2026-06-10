"""Domain service — Organisation and site (doc §5.4, workflows 2, 3, 14).

"Creates and maintains organisation profiles and the site structures beneath
them." Crucially (doc §7): this service is the *logic*; it validates and
assembles profiles but does NOT store them itself — it writes through the
anti-corruption layer into Ost Infinity, the system of record.
"""
from __future__ import annotations

from typing import Any

from app.sor.acl import acl


class OrganisationService:
    def create_organisation(self, profile: dict[str, Any], idem_key: str | None = None) -> dict[str, Any]:
        self._validate_org(profile)
        return acl.create_organisation(profile, idem_key=idem_key)

    def create_site(self, org_id: str, profile: dict[str, Any], idem_key: str | None = None) -> dict[str, Any]:
        if not profile.get("name") or not profile.get("location"):
            raise ValueError("site requires name and location")
        return acl.create_site(org_id, profile, idem_key=idem_key)

    def create_department(self, org_id: str, profile: dict[str, Any], idem_key: str | None = None) -> dict[str, Any]:
        """Workflow 14 — department creation / structure mapping beneath the org."""
        if not profile.get("name"):
            raise ValueError("department requires a name")
        return acl.create_department(org_id, profile, idem_key=idem_key)

    def delete_organisation(self, org_id: str) -> None:
        """Compensating action for the saga (doc §9)."""
        acl.delete_organisation(org_id)

    @staticmethod
    def _validate_org(profile: dict[str, Any]) -> None:
        required = ("name", "country", "city", "address", "postcode", "telephone")
        missing = [f for f in required if not profile.get(f)]
        if missing:
            raise ValueError(f"organisation missing required fields: {', '.join(missing)}")


organisation_service = OrganisationService()
