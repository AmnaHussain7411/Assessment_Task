"""Tests for the remaining document workflows (doc §10):
9 (update payment preferences), 10/11 (domain verification),
12 (admin console), 14 (department / structure mapping).
"""
from __future__ import annotations

from tests.conftest import register_customer

EMAIL = "founder@acme.example.com"
PASSWORD = "supersecret1"


def _admin_headers(client):
    r1 = client.post("/auth/login", json={"email": EMAIL, "password": PASSWORD})
    mfa = r1.json()["detail"]["dev_mfa_code"]
    tokens = client.post("/auth/login", json={"email": EMAIL, "password": PASSWORD, "mfa_code": mfa}).json()
    return {"Authorization": f"Bearer {tokens['access_token']}"}, tokens


def test_domain_verification_workflow(client):
    reg = register_customer(client).json()
    org_id = reg["organisation_id"]

    records = client.post("/verification/domain/records",
                          json={"organisation_id": org_id, "domain": "acme.example.com"}).json()
    assert records["type"] == "TXT"
    assert records["value"].startswith("vixa-site-verification=")

    # Wrong DNS value fails.
    bad = client.post("/verification/domain/verify",
                      json={"organisation_id": org_id, "dns_value": "wrong"})
    assert bad.status_code == 400

    # Correct (simulated) DNS publish succeeds and marks the org domain-verified.
    ok = client.post("/verification/domain/verify", json={"organisation_id": org_id})
    assert ok.status_code == 200 and ok.json()["domain_verified"] is True


def test_departments_workflow(client):
    reg = register_customer(client).json()
    org_id = reg["organisation_id"]
    headers, _ = _admin_headers(client)

    created = client.post("/organisation/departments",
                          json={"organisation_id": org_id, "name": "Engineering"}, headers=headers)
    assert created.status_code == 201
    dept_id = created.json()["id"]

    # Nested structure mapping (parent department).
    child = client.post("/organisation/departments",
                        json={"organisation_id": org_id, "name": "Platform", "parent_department_id": dept_id},
                        headers=headers)
    assert child.status_code == 201

    listed = client.get("/organisation/departments", headers=headers).json()["departments"]
    assert len(listed) == 2

    # A standard (non-admin) user cannot create departments.
    assert client.post("/organisation/departments",
                       json={"organisation_id": org_id, "name": "X"}).status_code == 401


def test_update_payment_preferences_workflow(client):
    reg = register_customer(client).json()
    org_id = reg["organisation_id"]
    headers, _ = _admin_headers(client)

    r = client.post("/payments/method",
                    json={"organisation_id": org_id, "card_token": "tok_mastercard", "threed_secure_otp": "111"},
                    headers=headers)
    assert r.status_code == 200
    assert r.json()["last4"] == "tok_mastercard"[-4:]  # last4 derived from the gateway token

    # Raw (untokenised) card is rejected (PCI-DSS).
    bad = client.post("/payments/method",
                     json={"organisation_id": org_id, "card_token": "4111111111111111", "threed_secure_otp": "1"},
                     headers=headers)
    assert bad.status_code == 400


def test_admin_console_workflow(client):
    reg = register_customer(client).json()
    org_id = reg["organisation_id"]
    headers, _ = _admin_headers(client)

    console = client.get("/admin/console", headers=headers).json()
    assert console["organisation"]["id"] == org_id
    assert len(console["sites"]) == 1
    assert any(u["role"] == "admin" for u in console["users"])
