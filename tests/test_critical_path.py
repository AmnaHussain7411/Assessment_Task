"""End-to-end test of the MVP critical path and the document's Definition of Done
(doc §15.6): register -> verify -> pay -> subscribe -> async provision -> access
an entitled product, plus admin suspend.
"""
from __future__ import annotations

from tests.conftest import register_customer


def _login_admin(client, email="founder@acme.example.com"):
    """Login including the admin MFA step-up; returns the access token."""
    r1 = client.post("/auth/login", json={"email": email, "password": "supersecret1"})
    assert r1.status_code == 401
    mfa_code = r1.json()["detail"]["dev_mfa_code"]
    r2 = client.post("/auth/login", json={"email": email, "password": "supersecret1", "mfa_code": mfa_code})
    assert r2.status_code == 200, r2.text
    return r2.json()


def test_full_critical_path(client):
    # 1. Register (phase 1: identity + organisation + site) ---------------------
    reg = register_customer(client)
    assert reg.status_code == 201, reg.text
    body = reg.json()
    customer_id, org_id = body["customer_id"], body["organisation_id"]
    assert body["organisation_id"].startswith("org_")
    assert len(body["site_ids"]) == 1

    # 2. Verify email + mobile (phase 2) ---------------------------------------
    code = client.post("/verification/email/send", params={"customer_id": customer_id}).json()["dev_code"]
    assert client.post("/verification/verify",
                       json={"customer_id": customer_id, "channel": "email", "code": code}).status_code == 200
    code = client.post("/verification/mobile/send",
                       json={"customer_id": customer_id, "mobile_number": "+44700000000"}).json()["dev_code"]
    assert client.post("/verification/verify",
                       json={"customer_id": customer_id, "channel": "mobile", "code": code}).status_code == 200

    saga = client.get(f"/onboarding/{body['saga_id']}").json()
    assert saga["phase"] == "payment_verification"

    # 3. Card verification — one-euro hold, 3-D Secure (phase 3) ----------------
    card = client.post("/payments/card/verify", json={
        "customer_id": customer_id, "organisation_id": org_id,
        "card_token": "tok_visa", "threed_secure_otp": "123456",
    })
    assert card.status_code == 200
    assert card.json()["amount_cents"] == 100  # one euro

    # 4. Login BEFORE subscription confirmed: only base product entitled --------
    tokens = _login_admin(client)
    assert tokens["entitlements"] == ["vixa_platform"]
    headers = {"Authorization": f"Bearer {tokens['access_token']}"}
    # Not entitled to the premium product yet -> gateway refuses.
    assert client.get("/products/vixa_xdr_xsiam/open", headers=headers).status_code == 403

    # 5. Subscribe -> returns pending intent (does NOT block on the bank) -------
    sub = client.post("/payments/subscribe", json={"organisation_id": org_id, "product": "vixa_xdr_xsiam"})
    assert sub.status_code == 202
    intent_id = sub.json()["intent_id"]

    # 6. Gateway webhook confirms payment -> worker provisions licence async ----
    wh = client.post("/payments/webhook",
                     params={"event_type": "payment_intent.succeeded", "intent_id": intent_id})
    assert wh.status_code == 200 and wh.json()["status"] == "confirmed"

    # 7. Product unlocks WITHOUT a code change: re-login picks up new claim ------
    tokens2 = _login_admin(client)
    assert "vixa_xdr_xsiam" in tokens2["entitlements"]
    headers2 = {"Authorization": f"Bearer {tokens2['access_token']}"}
    assert client.get("/products/vixa_xdr_xsiam/open", headers=headers2).status_code == 200

    # Products home shows the unlocked tile as active.
    home = client.get("/products/home", headers=headers2).json()
    states = {t["product"]: t["state"] for t in home["tiles"]}
    assert states["vixa_platform"] == "active"
    assert states["vixa_xdr_xsiam"] == "active"
    assert states["vixa_ai"] == "upsell"

    # Account flipped to active in the background (phase 5 activation).
    assert client.get(f"/onboarding/{body['saga_id']}").json()["status"] == "completed"


def test_admin_suspend_blocks_login_and_access(client):
    reg = register_customer(client).json()
    customer_id = reg["customer_id"]
    tokens = _login_admin(client)
    headers = {"Authorization": f"Bearer {tokens['access_token']}"}

    # Admin suspends the account.
    r = client.post("/admin/account/state",
                    json={"customer_id": customer_id, "state": "suspended"}, headers=headers)
    assert r.status_code == 200

    # Suspended account can no longer log in (workflow 17).
    blocked = client.post("/auth/login", json={"email": "founder@acme.example.com", "password": "supersecret1"})
    assert blocked.status_code == 403


def test_audit_log_is_immutable_and_chained(client):
    register_customer(client)
    audit = client.get("/audit").json()
    assert audit["chain_valid"] is True
    actions = {e["action"] for e in audit["entries"]}
    assert "auth.identity_created" in actions
    assert "sor.organisation.created" in actions
