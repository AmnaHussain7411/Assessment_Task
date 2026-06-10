"""Onboarding routes (doc §9, workflows 1, 2, 3).

POST /onboarding/register starts the saga (phase 1: identity & organisation
setup). reCAPTCHA is scored at the edge before the saga runs (doc §5.2).
"""
from __future__ import annotations

from fastapi import APIRouter, HTTPException, status

from app.core.orchestrator import OnboardingError, orchestrator
from app.edge import recaptcha
from app.models.schemas import RegisterRequest, RegisterResponse

router = APIRouter(prefix="/onboarding", tags=["onboarding"])


@router.post("/register", response_model=RegisterResponse, status_code=status.HTTP_201_CREATED)
def register(req: RegisterRequest) -> RegisterResponse:
    # Edge: reCAPTCHA Enterprise human/bot gate (workflow 4).
    if not recaptcha.is_human(req.recaptcha_token):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="reCAPTCHA verification failed")
    try:
        saga = orchestrator.start_registration(req.model_dump())
    except OnboardingError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc))
    orchestrator.record_recaptcha(saga["id"], True)
    return RegisterResponse(
        saga_id=saga["id"],
        customer_id=saga["customer_id"],
        organisation_id=saga["organisation_id"],
        site_ids=saga["site_ids"],
        status=saga["status"],
        next_step="verify email and mobile (POST /verification/...)",
    )


@router.get("/{saga_id}")
def saga_status(saga_id: str) -> dict:
    try:
        return orchestrator.get_saga(saga_id)
    except OnboardingError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))
