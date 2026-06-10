"""Platform tier — secrets vault (doc §5.7).

"Stores signing keys, API keys and tokens so that no secret is hard-coded."
A real deployment uses HashiCorp Vault / AWS Secrets Manager; the MVP keeps the
same lookup interface so callers never embed secrets directly.
"""
from __future__ import annotations

import os
import secrets


class SecretsVault:
    def __init__(self) -> None:
        self._secrets: dict[str, str] = {
            # JWT signing key — generated once per process if not supplied.
            "jwt_signing_key": os.getenv("JWT_SIGNING_KEY", secrets.token_urlsafe(48)),
            # Stand-ins for external provider keys.
            "stripe_api_key": os.getenv("STRIPE_API_KEY", "sk_test_mock"),
            "sms_provider_key": os.getenv("SMS_PROVIDER_KEY", "sms_mock"),
            "recaptcha_secret": os.getenv("RECAPTCHA_SECRET", "recaptcha_mock"),
        }

    def get(self, name: str) -> str:
        if name not in self._secrets:
            raise KeyError(f"secret '{name}' not found in vault")
        return self._secrets[name]


vault = SecretsVault()
