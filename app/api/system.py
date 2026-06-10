"""System routes — health, audit log, event/DLQ inspection (doc §5.7, §13).

Supports the "observability" principle: dashboards and the immutable audit log.
"""
from __future__ import annotations

from fastapi import APIRouter
from fastapi.responses import RedirectResponse

from app.events.bus import event_bus
from app.platform.audit import audit_log

router = APIRouter(tags=["system"])


@router.get("/", include_in_schema=False)
def root() -> RedirectResponse:
    """Root redirects to the interactive API docs."""
    return RedirectResponse(url="/docs")


@router.get("/health")
def health() -> dict:
    return {"status": "ok", "service": "vixa-ciam"}


@router.get("/audit")
def audit() -> dict:
    """Immutable, append-only audit log with hash-chain integrity (doc §12)."""
    return {"chain_valid": audit_log.verify_chain(), "entries": audit_log.entries()}


@router.get("/events")
def events() -> dict:
    """Inspect the event backbone, including the dead-letter queue (doc §5.5)."""
    return {"published": event_bus.published, "dead_letter": event_bus.dead_letter}
