"""Event backbone — async workers (doc §5.5, §8).

"Consume events and perform the slow work — provisioning licences, sending
notifications — retrying on failure." This is the asynchronous loop from §8:
a confirmed payment lands as an event, the worker provisions the licence into
Ost Infinity and the account/product flips to active in the background, so a
slow bank redirect never freezes the user.

Handlers are idempotent (the licence write carries an idempotency key), so the
bus's at-least-once retry semantics are safe.
"""
from __future__ import annotations

from typing import Any

from app.domain.licensing import licensing_service
from app.events.bus import (
    TOPIC_LICENCE_PROVISIONED,
    TOPIC_NOTIFICATION,
    TOPIC_PAYMENT_CONFIRMED,
    event_bus,
)
from app.platform.audit import audit_log


async def on_payment_confirmed(payload: dict[str, Any]) -> None:
    """Provision the licence and update subscription state, then notify."""
    org_id = payload["organisation_id"]
    product = payload["product"]
    licence = licensing_service.provision_licence(org_id, product, idem_key=payload.get("idem_key"))
    # Phase 5 activation — account flips to active in the background (doc §8, §9).
    from app.core.orchestrator import orchestrator
    orchestrator.activate_for_org(org_id)
    await event_bus.publish(
        TOPIC_LICENCE_PROVISIONED,
        {"organisation_id": org_id, "product": product, "licence_id": licence["id"]},
    )
    await event_bus.publish(
        TOPIC_NOTIFICATION,
        {"type": "welcome", "organisation_id": org_id, "product": product},
    )


async def on_notification(payload: dict[str, Any]) -> None:
    """Mock notification dispatch (email/push)."""
    audit_log.record("notification.sent", organisation_id=payload.get("organisation_id"), type=payload.get("type"))


def register_workers() -> None:
    """Wire workers to topics. Called once at application startup."""
    event_bus.subscribe(TOPIC_PAYMENT_CONFIRMED, on_payment_confirmed)
    event_bus.subscribe(TOPIC_NOTIFICATION, on_notification)
