"""Central configuration for the ViXa CIAM platform.

Values here mirror the architecture document (Appendix A — technology stack).
In production these come from the secrets vault / environment; for the MVP they
have safe defaults so the service runs with zero external setup.
"""
from __future__ import annotations

import os


class Settings:
    # --- Auth / token strategy (doc §12: short-lived access, rotating refresh) ---
    ACCESS_TOKEN_TTL_SECONDS: int = int(os.getenv("ACCESS_TOKEN_TTL_SECONDS", "900"))        # 15 min
    REFRESH_TOKEN_TTL_SECONDS: int = int(os.getenv("REFRESH_TOKEN_TTL_SECONDS", "1209600"))  # 14 days
    JWT_ALGORITHM: str = "HS256"
    JWT_ISSUER: str = "vixa-ciam"

    # --- MFA / OTP ---
    OTP_TTL_SECONDS: int = int(os.getenv("OTP_TTL_SECONDS", "300"))  # 5 min
    OTP_LENGTH: int = 6

    # --- Edge: rate limiting (doc §5.2, §12) ---
    RATE_LIMIT_WINDOW_SECONDS: int = 60
    RATE_LIMIT_MAX_REQUESTS: int = int(os.getenv("RATE_LIMIT_MAX_REQUESTS", "100"))

    # --- reCAPTCHA Enterprise (doc §5.2) ---
    RECAPTCHA_MIN_SCORE: float = float(os.getenv("RECAPTCHA_MIN_SCORE", "0.5"))

    # --- Payments (doc workflow 7: one-euro hold for three days, 3-D Secure) ---
    CARD_HOLD_AMOUNT_CENTS: int = 100  # one euro
    CARD_HOLD_DAYS: int = 3

    # --- Product catalogue (doc §6: identity-first product model) ---
    BASE_PRODUCT: str = "vixa_platform"  # every onboarded customer receives this
    PRODUCTS: tuple = (
        "vixa_platform",
        "vixa_xdr_xsiam",
        "vixa_ai",
        "vixa_autoark",
        "vixa_vault",
    )


settings = Settings()
