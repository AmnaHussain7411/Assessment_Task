"""Edge — reCAPTCHA Enterprise (doc §5.2, workflow 4).

"Invoked by the client during registration and login to score whether the caller
is human. The score is checked before sensitive flows are allowed to continue."

Mock scorer: any token is scored 0.9 (human) except tokens beginning with
"bot-", which score 0.1 — enough to demonstrate the gate without a live key.
"""
from __future__ import annotations

from app.config import settings


def score_token(token: str) -> float:
    if not token or token.startswith("bot-"):
        return 0.1
    return 0.9


def is_human(token: str) -> bool:
    return score_token(token) >= settings.RECAPTCHA_MIN_SCORE
