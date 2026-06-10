"""System of record — Ost Infinity (doc §5.6).

"The authoritative store for customer master data, organisation and site
structures, licences, subscription state, account status and activation codes."

This is a stand-in for the external Ost Infinity system. It is deliberately a
*separate* model from the CIAM identity model — the only thing CIAM stores about
a person is their digital identity (in app/platform/stores.py); everything below
is business data owned by Ost Infinity. Nothing in the platform talks to this
class directly: every read/write goes through the anti-corruption layer.
"""
from __future__ import annotations

import threading
import uuid
from typing import Any, Optional

from app.platform.clock import now_iso


class OstInfinity:
    def __init__(self) -> None:
        self._lock = threading.RLock()
        self.customers: dict[str, dict[str, Any]] = {}
        self.organisations: dict[str, dict[str, Any]] = {}
        self.sites: dict[str, dict[str, Any]] = {}
        self.subscriptions: dict[str, dict[str, Any]] = {}  # keyed by (org, product)
        self.licences: dict[str, dict[str, Any]] = {}
        self.departments: dict[str, dict[str, Any]] = {}      # workflow 14
        self.payment_methods: dict[str, dict[str, Any]] = {}  # workflow 9, keyed by org

    # --- customer master data (workflow 1) ---
    def create_customer(self, *, customer_id: str, email: str, full_name: str) -> dict[str, Any]:
        with self._lock:
            record = {
                "id": customer_id,
                "email": email,
                "full_name": full_name,
                "account_status": "pending",  # active | suspended | closed
                "email_verified": False,
                "mobile_verified": False,
                "domain_verified": False,
                "created_at": now_iso(),
            }
            self.customers[customer_id] = record
            return record

    def set_account_status(self, customer_id: str, status: str) -> dict[str, Any]:
        with self._lock:
            self.customers[customer_id]["account_status"] = status
            return self.customers[customer_id]

    def mark_verified(self, customer_id: str, field: str) -> dict[str, Any]:
        with self._lock:
            self.customers[customer_id][field] = True
            return self.customers[customer_id]

    def get_customer(self, customer_id: str) -> Optional[dict[str, Any]]:
        return self.customers.get(customer_id)

    # --- organisation & site structures (workflows 2, 3, 14) ---
    def create_organisation(self, profile: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            org_id = "org_" + uuid.uuid4().hex[:12]
            record = {"id": org_id, **profile, "created_at": now_iso()}
            self.organisations[org_id] = record
            return record

    def delete_organisation(self, org_id: str) -> None:
        with self._lock:
            self.organisations.pop(org_id, None)

    def create_site(self, org_id: str, profile: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            site_id = "site_" + uuid.uuid4().hex[:12]
            record = {"id": site_id, "organisation_id": org_id, **profile, "created_at": now_iso()}
            self.sites[site_id] = record
            return record

    def get_organisation(self, org_id: str) -> Optional[dict[str, Any]]:
        return self.organisations.get(org_id)

    def set_org_domain_verified(self, org_id: str, domain: str) -> dict[str, Any]:
        """Workflow 11 — organisation marked domain-verified."""
        with self._lock:
            org = self.organisations[org_id]
            org["domain"] = domain
            org["domain_verified"] = True
            return org

    def sites_for_org(self, org_id: str) -> list[dict[str, Any]]:
        return [s for s in self.sites.values() if s["organisation_id"] == org_id]

    # --- department / structure mapping (workflow 14) ---
    def create_department(self, org_id: str, profile: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            dept_id = "dept_" + uuid.uuid4().hex[:12]
            record = {"id": dept_id, "organisation_id": org_id, **profile, "created_at": now_iso()}
            self.departments[dept_id] = record
            return record

    def departments_for_org(self, org_id: str) -> list[dict[str, Any]]:
        return [d for d in self.departments.values() if d["organisation_id"] == org_id]

    # --- payment preferences (workflow 9) ---
    def upsert_payment_method(self, org_id: str, method: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            record = {"organisation_id": org_id, **method, "updated_at": now_iso()}
            self.payment_methods[org_id] = record
            return record

    def get_payment_method(self, org_id: str) -> Optional[dict[str, Any]]:
        return self.payment_methods.get(org_id)

    # --- subscription state & licences (workflows 15, 16) ---
    def upsert_subscription(self, org_id: str, product: str, state: str) -> dict[str, Any]:
        with self._lock:
            key = f"{org_id}:{product}"
            record = {
                "organisation_id": org_id,
                "product": product,
                "state": state,  # none | pending | active | cancelled
                "updated_at": now_iso(),
            }
            self.subscriptions[key] = record
            return record

    def assign_licence(self, org_id: str, product: str) -> dict[str, Any]:
        with self._lock:
            licence_id = "lic_" + uuid.uuid4().hex[:12]
            record = {
                "id": licence_id,
                "organisation_id": org_id,
                "product": product,
                "status": "active",
                "assigned_at": now_iso(),
            }
            self.licences[licence_id] = record
            self.upsert_subscription(org_id, product, "active")
            return record

    def subscriptions_for_org(self, org_id: str) -> list[dict[str, Any]]:
        with self._lock:
            return [s for s in self.subscriptions.values() if s["organisation_id"] == org_id]

    def reset(self) -> None:
        with self._lock:
            self.__init__()


ost_infinity = OstInfinity()
