"""Event backbone — event bus (doc §5.5).

"A message broker (Kafka or RabbitMQ) is the spine for everything that is not
instant." This is an in-process async stand-in with the same semantics the
document relies on:

  * publish/subscribe by topic,
  * async workers that retry on failure (doc §5.5, §13 resilience),
  * a dead-letter queue for events that repeatedly fail (doc §5.5),
  * at-least-once delivery — handlers MUST be idempotent (which they are, because
    every write goes through the anti-corruption layer's idempotency keys).
"""
from __future__ import annotations

import asyncio
from typing import Any, Awaitable, Callable

from app.platform.audit import audit_log
from app.platform.clock import now_iso

Handler = Callable[[dict[str, Any]], Awaitable[None]]


class EventBus:
    MAX_ATTEMPTS = 3

    def __init__(self) -> None:
        self._subscribers: dict[str, list[Handler]] = {}
        self.published: list[dict[str, Any]] = []
        self.dead_letter: list[dict[str, Any]] = []

    def subscribe(self, topic: str, handler: Handler) -> None:
        self._subscribers.setdefault(topic, []).append(handler)

    async def publish(self, topic: str, payload: dict[str, Any]) -> None:
        event = {"topic": topic, "payload": payload, "at": now_iso()}
        self.published.append(event)
        audit_log.record("event.published", topic=topic, key=payload.get("idem_key"))
        # Fan out to every subscribed worker; each is retried independently.
        await asyncio.gather(
            *(self._deliver(handler, event) for handler in self._subscribers.get(topic, [])),
            return_exceptions=True,
        )

    async def _deliver(self, handler: Handler, event: dict[str, Any]) -> None:
        for attempt in range(1, self.MAX_ATTEMPTS + 1):
            try:
                await handler(event["payload"])
                return
            except Exception as exc:  # noqa: BLE001 — broker isolates handler failures
                if attempt == self.MAX_ATTEMPTS:
                    self.dead_letter.append({**event, "error": str(exc), "attempts": attempt})
                    audit_log.record("event.dead_lettered", topic=event["topic"], error=str(exc))
                else:
                    await asyncio.sleep(0)  # back-off placeholder

    def reset(self) -> None:
        self.published.clear()
        self.dead_letter.clear()
        # subscriptions are wired once at import time and kept across test resets


event_bus = EventBus()

# Topic names used across the platform (doc §5.5, §8).
TOPIC_PAYMENT_CONFIRMED = "payment.confirmed"
TOPIC_LICENCE_PROVISIONED = "licence.provisioned"
TOPIC_NOTIFICATION = "notification.requested"
