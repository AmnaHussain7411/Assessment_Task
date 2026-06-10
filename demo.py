"""Walk the full MVP critical path against a running server and print each step.

Usage:
    1) start the API:   uvicorn app.main:app
    2) in another shell: python demo.py   (or: python demo.py http://127.0.0.1:8000)

This narrates the document's Definition of Done (doc §15.6) end to end:
register -> verify -> pay -> subscribe -> async licence provisioning -> access.
"""
from __future__ import annotations

import sys

import httpx

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8000"
EMAIL = "founder@acme.example.com"
PASSWORD = "supersecret1"


def step(title: str) -> None:
    print(f"\n=== {title} ===")


def main() -> None:
    c = httpx.Client(base_url=BASE, timeout=10)

    step("1. Register (identity + organisation + site)")
    reg = c.post("/onboarding/register", json={
        "email": EMAIL, "password": PASSWORD, "full_name": "Ada Founder",
        "recaptcha_token": "human",
        "organisation": {"name": "Acme Ltd", "country": "UK", "city": "London",
                         "address": "1 High St", "postcode": "EC1A1BB",
                         "telephone": "+44200000000", "directors": ["Ada Founder"]},
        "sites": [{"name": "HQ", "location": "London", "responsible_manager": "Ada"}],
    }).json()
    print(reg)
    customer_id, org_id, saga_id = reg["customer_id"], reg["organisation_id"], reg["saga_id"]

    step("2. Verify email + mobile (OTP)")
    code = c.post("/verification/email/send", params={"customer_id": customer_id}).json()["dev_code"]
    print("email verify:", c.post("/verification/verify",
          json={"customer_id": customer_id, "channel": "email", "code": code}).json())
    code = c.post("/verification/mobile/send",
                  json={"customer_id": customer_id, "mobile_number": "+44700000000"}).json()["dev_code"]
    print("mobile verify:", c.post("/verification/verify",
          json={"customer_id": customer_id, "channel": "mobile", "code": code}).json())

    step("3. Card verification — one-euro hold (3-D Secure)")
    print(c.post("/payments/card/verify", json={
        "customer_id": customer_id, "organisation_id": org_id,
        "card_token": "tok_visa", "threed_secure_otp": "123456"}).json())

    step("4. Login (admin MFA step-up) — only base product entitled")
    mfa = c.post("/auth/login", json={"email": EMAIL, "password": PASSWORD}).json()["detail"]["dev_mfa_code"]
    tokens = c.post("/auth/login", json={"email": EMAIL, "password": PASSWORD, "mfa_code": mfa}).json()
    print("entitlements:", tokens["entitlements"])
    h = {"Authorization": f"Bearer {tokens['access_token']}"}
    print("open vixa_xdr_xsiam (expect 403):",
          c.get("/products/vixa_xdr_xsiam/open", headers=h).status_code)

    step("5. Subscribe (returns pending intent — does not block on the bank)")
    intent_id = c.post("/payments/subscribe",
                       json={"organisation_id": org_id, "product": "vixa_xdr_xsiam"}).json()["intent_id"]
    print("intent:", intent_id)

    step("6. Gateway webhook confirms payment -> worker provisions licence async")
    print(c.post("/payments/webhook",
          params={"event_type": "payment_intent.succeeded", "intent_id": intent_id}).json())

    step("7. Re-login — product unlocked WITHOUT a code change")
    mfa = c.post("/auth/login", json={"email": EMAIL, "password": PASSWORD}).json()["detail"]["dev_mfa_code"]
    tokens = c.post("/auth/login", json={"email": EMAIL, "password": PASSWORD, "mfa_code": mfa}).json()
    print("entitlements:", tokens["entitlements"])
    h = {"Authorization": f"Bearer {tokens['access_token']}"}
    print("open vixa_xdr_xsiam (expect 200):",
          c.get("/products/vixa_xdr_xsiam/open", headers=h).status_code)
    print("products home:", c.get("/products/home", headers=h).json())

    step("8. Saga + audit")
    print("saga:", c.get(f"/onboarding/{saga_id}").json()["status"])
    audit = c.get("/audit").json()
    print("audit chain valid:", audit["chain_valid"], "| events:", len(audit["entries"]))


if __name__ == "__main__":
    main()
