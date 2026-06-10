"""Payment routes (doc §5.4, §8, workflows 7, 15).

Card verification (one-euro hold, 3-D Secure), subscribe (creates a payment
intent), and the gateway webhook. The webhook is the asynchronous edge: it
publishes `payment.confirmed`, and a worker provisions the licence in the
background (doc §8). Subscribe therefore returns immediately with a pending
intent — it does not block on the bank.
"""
from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status

from app.core.orchestrator import orchestrator
from app.domain.payments import payments_service
from app.edge.gateway import Principal, require_permission
from app.models.schemas import CardVerifyRequest, PaymentMethodRequest, SubscribeRequest

router = APIRouter(prefix="/payments", tags=["payments"])


@router.post("/card/verify")
def verify_card(req: CardVerifyRequest) -> dict:
    try:
        hold = payments_service.verify_card(
            req.customer_id, req.organisation_id, req.card_token, req.threed_secure_otp,
        )
    except PermissionError as exc:
        raise HTTPException(status_code=status.HTTP_402_PAYMENT_REQUIRED, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    orchestrator.mark_payment_verified(req.customer_id)
    return {"hold_id": hold["id"], "amount_cents": hold["amount_cents"], "status": hold["status"]}


@router.post("/subscribe", status_code=status.HTTP_202_ACCEPTED)
def subscribe(req: SubscribeRequest) -> dict:
    """Workflow 15 — eligibility checked, payment taken, intent returned pending.

    Licence provisioning happens asynchronously once the gateway confirms.
    """
    intent = payments_service.create_subscription_payment(req.organisation_id, req.product)
    return {
        "intent_id": intent["id"],
        "status": intent["status"],
        "note": "licence is provisioned asynchronously on payment confirmation",
    }


@router.post("/method")
def update_payment_method(
    req: PaymentMethodRequest,
    principal: Annotated[Principal, Depends(require_permission("billing:manage"))],
) -> dict:
    """Workflow 9 — attach/update the org payment method (admin, bank redirect + OTP)."""
    if principal.org_id != req.organisation_id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="cross-organisation access denied")
    try:
        method = payments_service.update_payment_preferences(
            req.organisation_id, req.card_token, req.threed_secure_otp)
    except PermissionError as exc:
        raise HTTPException(status_code=status.HTTP_402_PAYMENT_REQUIRED, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    return {"organisation_id": req.organisation_id, "brand": method["brand"], "last4": method["last4"]}


@router.post("/webhook")
async def gateway_webhook(event_type: str, intent_id: str, signature: str = "mock-sig") -> dict:
    """Idempotent payment-gateway webhook (doc §12).

    payment_intent.succeeded -> publishes payment.confirmed -> worker provisions
    the licence and the product unlocks without a code change.
    """
    try:
        result = await payments_service.handle_webhook(event_type, intent_id, signature)
    except KeyError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))
    return result
