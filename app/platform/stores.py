"""Platform tier — data stores (doc §5.7).

The architecture specifies PostgreSQL for identity/credential data and Redis for
sessions and cache. For the MVP these are in-memory dictionaries behind small
repository classes, so the persistence engine can be swapped without touching
callers. Each store models one of the document's data homes.
"""
from __future__ import annotations

import threading
from typing import Any, Optional


class _Store:
    """Thread-safe key/value store (stand-in for a real DB table)."""

    def __init__(self) -> None:
        self._data: dict[str, dict[str, Any]] = {}
        self._lock = threading.RLock()

    def put(self, key: str, value: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            self._data[key] = value
            return value

    def get(self, key: str) -> Optional[dict[str, Any]]:
        with self._lock:
            return self._data.get(key)

    def find(self, **match: Any) -> Optional[dict[str, Any]]:
        with self._lock:
            for value in self._data.values():
                if all(value.get(k) == v for k, v in match.items()):
                    return value
            return None

    def all(self) -> list[dict[str, Any]]:
        with self._lock:
            return list(self._data.values())

    def delete(self, key: str) -> None:
        with self._lock:
            self._data.pop(key, None)


class Platform:
    """Aggregates every data home used by the platform."""

    def __init__(self) -> None:
        # PostgreSQL — identity & credentials (owned by CIAM / Auth service)
        self.identities = _Store()
        # Redis — sessions & cache (MFA/session service)
        self.sessions = _Store()
        self.otps = _Store()
        self.refresh_tokens = _Store()
        # Saga progress (onboarding orchestrator)
        self.sagas = _Store()
        # reCAPTCHA scores observed at the edge
        self.recaptcha_scores = _Store()

    def reset(self) -> None:
        """Used by tests to start from a clean slate."""
        self.__init__()


# Single process-wide instance (the MVP runs as one service).
platform = Platform()
