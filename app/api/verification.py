"""Verification routes (doc §5.4, workflows 5, 6, 10).

Email and mobile OTP issue/verify. In the MVP the issued code is returned in the
response so the flow is demonstrable; in production it is only sent over the
channel. When both email and mobile are verified, the saga advances to the
payment phase.
"""
from __future__ import annotations

from fastapi import APIRouter, HTTPException, status

from app.core.orchestrator import orchestrator
from app.domain.verification import verification_service
from app.models.schemas import (
    DomainRecordsRequest,
    DomainVerifyRequest,
    MobileSendRequest,
    OtpVerifyRequest,
)

router = APIRouter(prefix="/verification", tags=["verification"])


@router.post("/email/send")
def send_email(customer_id: str) -> dict:
    code = verification_service.send_email_otp(customer_id)
    return {"channel": "email", "sent": True, "dev_code": code}


@router.post("/mobile/send")
def send_mobile(req: MobileSendRequest) -> dict:
    code = verification_service.send_mobile_otp(req.customer_id, req.mobile_number)
    return {"channel": "mobile", "sent": True, "dev_code": code}


@router.post("/verify")
def verify(req: OtpVerifyRequest) -> dict:
    if req.channel not in ("email", "mobile"):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="channel must be email or mobile")
    ok = verification_service.verify_otp(req.customer_id, req.channel, req.code)
    if not ok:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="invalid or expired code")
    orchestrator.advance_if_contact_verified(req.customer_id)
    return {"channel": req.channel, "verified": True}


@router.post("/domain/records")
def domain_records(req: DomainRecordsRequest) -> dict:
    """Workflow 10 — auto-generate TXT/CNAME records for the org to publish."""
    return verification_service.generate_domain_records(req.organisation_id, req.domain)


@router.post("/domain/verify")
def domain_verify(req: DomainVerifyRequest) -> dict:
    """Workflow 11 — DNS check; on success the org is marked domain-verified."""
    ok = verification_service.verify_domain(req.organisation_id, req.dns_value)
    if not ok:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="domain verification failed")
    return {"organisation_id": req.organisation_id, "domain_verified": True}
