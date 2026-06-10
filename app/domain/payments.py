"""Domain service — Payments (doc §5.4, workflows 7, 9, 15).

"Integrates with the payment gateway (Stripe, Adyen) to run the card
verification, the one-euro authorisation hold and subscription billing. It does
not block on the bank; it reacts to gateway webhooks and emits events."

Key behaviours from the document:
  * Card data is tokenised by the gateway and never stored (doc §12 PCI-DSS).
  * One-euro hold for three days, then refunded (workflow 7, 3-D Secure).
  * Subscribe does NOT provision the licence synchronously; on the gateway's
    confirmation webhook it publishes `payment.confirmed`, and an async worker
    provisions the licence (doc §8 asynchronous loop, §5.5).
  * Webhook handling is idempotent (doc §12: a repeated callback cannot
    double-provision or double-charge).
"""
from __future__ import annotations

import threading
import uuid
from typing import Any

from app.config import settings
from app.events.bus import TOPIC_PAYMENT_CONFIRMED, event_bus
from app.platform.audit import audit_log
from app.platform.clock import now_iso


class PaymentsService:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.holds: dict[str, dict[str, Any]] = {}
        self.intents: dict[str, dict[str, Any]] = {}
        self._processed_webhooks: set[str] = set()

    # --- workflow 7: card verification + one-euro hold (3-D Secure) ---
    def verify_card(self, customer_id: str, org_id: str, card_token: str, threed_secure_otp: str) -> dict[str, Any]:
        if not card_token.startswith("tok_"):
            # We only ever see a gateway token, never a raw PAN (PCI-DSS).
            raise ValueError("card must be tokenised by the gateway")
        if not threed_secure_otp:
            raise PermissionError("3-D Secure authentication failed")
        hold_id = "hold_" + uuid.uuid4().hex[:12]
        hold = {
            "id": hold_id,
            "customer_id": customer_id,
            "organisation_id": org_id,
            "amount_cents": settings.CARD_HOLD_AMOUNT_CENTS,
            "currency": "EUR",
            "status": "held",  # held -> refunded
            "hold_days": settings.CARD_HOLD_DAYS,
            "card_token": card_token,
            "created_at": now_iso(),
        }
        with self._lock:
            self.holds[hold_id] = hold
        audit_log.record("payment.card_verified", actor=customer_id, hold_id=hold_id)
        return hold

    def refund_hold(self, hold_id: str) -> None:
        """Compensating action / scheduled release of the one-euro hold."""
        with self._lock:
            if hold_id in self.holds:
                self.holds[hold_id]["status"] = "refunded"
        audit_log.record("payment.hold_refunded", hold_id=hold_id)

    # --- workflow 9: update payment preferences ---
    def update_payment_preferences(self, org_id: str, card_token: str, threed_secure_otp: str) -> dict[str, Any]:
        """Attach/update the payment method, verified via bank redirect + OTP.

        Only a gateway token is ever stored — never a raw PAN (PCI-DSS, doc §12).
        """
        from app.sor.acl import acl
        if not card_token.startswith("tok_"):
            raise ValueError("card must be tokenised by the gateway")
        if not threed_secure_otp:
            raise PermissionError("3-D Secure authentication failed")
        method = {"card_token": card_token, "brand": "visa", "last4": card_token[-4:], "status": "active"}
        rec = acl.upsert_payment_method(org_id, method)
        audit_log.record("payment.method_updated", organisation_id=org_id)
        return rec

    # --- workflow 15: subscribe -> take payment -> (async) provision ---
    def create_subscription_payment(self, org_id: str, product: str) -> dict[str, Any]:
        intent_id = "pi_" + uuid.uuid4().hex[:12]
        intent = {
            "id": intent_id,
            "organisation_id": org_id,
            "product": product,
            "status": "requires_confirmation",
            "created_at": now_iso(),
        }
        with self._lock:
            self.intents[intent_id] = intent
        audit_log.record("payment.intent_created", organisation_id=org_id, product=product, intent_id=intent_id)
        return intent

    async def handle_webhook(self, event_type: str, intent_id: str, signature: str = "mock-sig") -> dict[str, Any]:
        """Idempotent gateway webhook handler (doc §12)."""
        dedupe_key = f"{event_type}:{intent_id}"
        with self._lock:
            if dedupe_key in self._processed_webhooks:
                return {"status": "duplicate_ignored", "intent_id": intent_id}
            intent = self.intents.get(intent_id)
            if not intent:
                raise KeyError("unknown payment intent")
            self._processed_webhooks.add(dedupe_key)

        if event_type == "payment_intent.succeeded":
            intent["status"] = "succeeded"
            audit_log.record("payment.confirmed", organisation_id=intent["organisation_id"], intent_id=intent_id)
            # Publish to the event backbone — a worker provisions the licence.
            await event_bus.publish(
                TOPIC_PAYMENT_CONFIRMED,
                {
                    "organisation_id": intent["organisation_id"],
                    "product": intent["product"],
                    "intent_id": intent_id,
                    "idem_key": f"licence:{intent_id}",
                },
            )
            return {"status": "confirmed", "intent_id": intent_id}

        if event_type == "payment_intent.payment_failed":
            intent["status"] = "failed"
            audit_log.record("payment.failed", intent_id=intent_id)
            return {"status": "failed", "intent_id": intent_id}

        return {"status": "ignored", "event_type": event_type}

    def reset(self) -> None:
        with self._lock:
            self.holds.clear()
            self.intents.clear()
            self._processed_webhooks.clear()


payments_service = PaymentsService()
