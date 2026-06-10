"""Request/response models shared across routers (Pydantic v2)."""
from __future__ import annotations

from pydantic import BaseModel, EmailStr, Field


# --- Onboarding (saga input) -------------------------------------------------
class SiteInput(BaseModel):
    name: str
    location: str
    responsible_manager: str | None = None


class OrganisationInput(BaseModel):
    name: str
    country: str
    city: str
    address: str
    postcode: str
    telephone: str
    directors: list[str] = Field(default_factory=list)


class RegisterRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8)
    full_name: str
    recaptcha_token: str = "mock-human-token"
    organisation: OrganisationInput
    sites: list[SiteInput] = Field(default_factory=list)


class RegisterResponse(BaseModel):
    saga_id: str
    customer_id: str
    organisation_id: str
    site_ids: list[str]
    status: str
    next_step: str


# --- Verification ------------------------------------------------------------
class OtpVerifyRequest(BaseModel):
    customer_id: str
    channel: str  # "email" | "mobile"
    code: str


class MobileSendRequest(BaseModel):
    customer_id: str
    mobile_number: str


# --- Payments ----------------------------------------------------------------
class CardVerifyRequest(BaseModel):
    customer_id: str
    organisation_id: str
    card_token: str = "tok_visa"  # tokenised by gateway — raw PAN never reaches us
    threed_secure_otp: str = "123456"


class SubscribeRequest(BaseModel):
    organisation_id: str
    product: str


# --- Auth --------------------------------------------------------------------
class LoginRequest(BaseModel):
    email: EmailStr
    password: str
    mfa_code: str | None = None


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int
    entitlements: list[str]


class RefreshRequest(BaseModel):
    refresh_token: str


# --- Domain verification (workflows 10, 11) ----------------------------------
class DomainRecordsRequest(BaseModel):
    organisation_id: str
    domain: str


class DomainVerifyRequest(BaseModel):
    organisation_id: str
    dns_value: str | None = None  # simulates the published DNS TXT value


# --- Departments (workflow 14) -----------------------------------------------
class DepartmentInput(BaseModel):
    organisation_id: str
    name: str
    parent_department_id: str | None = None


# --- Payment preferences (workflow 9) ----------------------------------------
class PaymentMethodRequest(BaseModel):
    organisation_id: str
    card_token: str = "tok_visa"
    threed_secure_otp: str = "123456"


# --- Admin -------------------------------------------------------------------
class AccountStateRequest(BaseModel):
    customer_id: str
    state: str  # "active" | "suspended" | "closed"
