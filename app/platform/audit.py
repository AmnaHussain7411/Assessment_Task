"""Platform tier — immutable audit log (doc §5.7, §12).

"An immutable, append-only audit log records every security-relevant event for
compliance and forensic investigation." Entries are hash-chained so any tampering
with an earlier record is detectable, modelling the immutability guarantee.
"""
from __future__ import annotations

import hashlib
import json
import threading
from typing import Any

from app.platform.clock import now_iso


class AuditLog:
    def __init__(self) -> None:
        self._entries: list[dict[str, Any]] = []
        self._lock = threading.Lock()

    def record(self, action: str, *, actor: str | None = None, **details: Any) -> dict[str, Any]:
        with self._lock:
            prev_hash = self._entries[-1]["hash"] if self._entries else "genesis"
            entry = {
                "seq": len(self._entries),
                "action": action,
                "actor": actor,
                "details": details,
                "at": now_iso(),
                "prev_hash": prev_hash,
            }
            entry["hash"] = self._hash(entry)
            self._entries.append(entry)
            return entry

    @staticmethod
    def _hash(entry: dict[str, Any]) -> str:
        payload = json.dumps(
            {k: entry[k] for k in ("seq", "action", "actor", "details", "at", "prev_hash")},
            sort_keys=True,
            default=str,
        )
        return hashlib.sha256(payload.encode()).hexdigest()

    def entries(self) -> list[dict[str, Any]]:
        with self._lock:
            return list(self._entries)

    def verify_chain(self) -> bool:
        """Re-derive the hash chain to prove no entry was altered."""
        prev = "genesis"
        for e in self._entries:
            if e["prev_hash"] != prev or e["hash"] != self._hash(e):
                return False
            prev = e["hash"]
        return True

    def reset(self) -> None:
        with self._lock:
            self._entries.clear()


audit_log = AuditLog()
