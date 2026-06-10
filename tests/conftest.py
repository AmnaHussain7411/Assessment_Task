"""Shared fixtures: a TestClient and a clean platform state per test."""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.domain.payments import payments_service
from app.events.bus import event_bus
from app.main import app
from app.platform.audit import audit_log
from app.platform.stores import platform
from app.sor.acl import acl
from app.sor.ost_infinity import ost_infinity


@pytest.fixture
def client():
    # Reset every in-memory store so tests are isolated.
    platform.reset()
    ost_infinity.reset()
    acl.reset()
    payments_service.reset()
    event_bus.reset()
    audit_log.reset()
    with TestClient(app) as c:
        yield c


def register_customer(client, email="founder@acme.example.com", recaptcha="human"):
    payload = {
        "email": email,
        "password": "supersecret1",
        "full_name": "Ada Founder",
        "recaptcha_token": recaptcha,
        "organisation": {
            "name": "Acme Ltd", "country": "UK", "city": "London",
            "address": "1 High St", "postcode": "EC1A1BB", "telephone": "+44200000000",
            "directors": ["Ada Founder"],
        },
        "sites": [{"name": "HQ", "location": "London", "responsible_manager": "Ada"}],
    }
    return client.post("/onboarding/register", json=payload)
