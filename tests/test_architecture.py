"""Tests for the architectural guarantees the document emphasises:
saga compensation (§9), idempotency through the ACL (§3), event-driven async
provisioning + DLQ (§5.5), reCAPTCHA gate (§5.2) and rotating refresh (§12).
"""
from __future__ import annotations

import pytest

from app.core.orchestrator import OnboardingError, orchestrator
from app.domain.organisation import organisation_service
from app.platform.stores import platform
from app.sor.acl import acl
from app.sor.ost_infinity import ost_infinity
from tests.conftest import register_customer


def _reset_all():
    platform.reset(); ost_infinity.reset(); acl.reset()


def test_saga_compensates_and_leaves_nothing_behind(monkeypatch):
    """If site creation fails, identity + customer + organisation are rolled back."""
    _reset_all()

    def boom(*a, **k):
        raise ValueError("site service unavailable")

    monkeypatch.setattr(organisation_service, "create_site", boom)
    with pytest.raises(OnboardingError):
        orchestrator.start_registration({
            "email": "x@y.example.com", "password": "supersecret1", "full_name": "X",
            "organisation": {"name": "Acme", "country": "UK", "city": "L", "address": "1",
                             "postcode": "EC1", "telephone": "+44"},
            "sites": [{"name": "HQ", "location": "London"}],
        })
    # Nothing left behind anywhere.
    assert platform.identities.find(email="x@y.example.com") is None
    assert ost_infinity.organisations == {}


def test_acl_idempotency_prevents_duplicate_writes():
    _reset_all()
    p = {"name": "Acme", "country": "UK", "city": "L", "address": "1",
         "postcode": "EC1", "telephone": "+44"}
    a = acl.create_organisation(p, idem_key="same-key")
    b = acl.create_organisation(p, idem_key="same-key")
    assert a["id"] == b["id"]                 # retried write returns the first result
    assert len(ost_infinity.organisations) == 1


def test_duplicate_webhook_does_not_double_provision(client):
    reg = register_customer(client).json()
    org_id = reg["organisation_id"]
    intent_id = client.post("/payments/subscribe",
                            json={"organisation_id": org_id, "product": "vixa_ai"}).json()["intent_id"]
    p = {"event_type": "payment_intent.succeeded", "intent_id": intent_id}
    first = client.post("/payments/webhook", params=p).json()
    second = client.post("/payments/webhook", params=p).json()
    assert first["status"] == "confirmed"
    assert second["status"] == "duplicate_ignored"
    # Exactly one active subscription for the product.
    active = [s for s in acl.subscriptions_for_org(org_id) if s["product"] == "vixa_ai" and s["state"] == "active"]
    assert len(active) == 1


def test_recaptcha_blocks_bots(client):
    bot = register_customer(client, email="bot@bots.example.com", recaptcha="bot-token")
    assert bot.status_code == 400


def test_rotating_refresh_token_is_single_use(client):
    register_customer(client)
    r1 = client.post("/auth/login", json={"email": "founder@acme.example.com", "password": "supersecret1"})
    mfa = r1.json()["detail"]["dev_mfa_code"]
    login = client.post("/auth/login",
                        json={"email": "founder@acme.example.com", "password": "supersecret1", "mfa_code": mfa})
    refresh_cookie = login.cookies.get("refresh_token")
    assert refresh_cookie
    first = client.post("/auth/refresh", json={"refresh_token": refresh_cookie})
    assert first.status_code == 200
    # The old refresh token cannot be reused (rotation).
    reused = client.post("/auth/refresh", json={"refresh_token": refresh_cookie})
    assert reused.status_code == 401


def test_unentitled_product_access_is_denied(client):
    register_customer(client)
    r1 = client.post("/auth/login", json={"email": "founder@acme.example.com", "password": "supersecret1"})
    mfa = r1.json()["detail"]["dev_mfa_code"]
    tokens = client.post("/auth/login",
                        json={"email": "founder@acme.example.com", "password": "supersecret1", "mfa_code": mfa}).json()
    headers = {"Authorization": f"Bearer {tokens['access_token']}"}
    assert client.get("/products/vixa_vault/open", headers=headers).status_code == 403
    # No token at all -> 401 (logged out is the absence of entitlement, doc §6).
    assert client.get("/products/vixa_platform/open").status_code == 401
