"""Forwarding events to client apps: signed, retried with back-off, never lost.

Each event is a row in `deliveries` first (written in the same transaction as the
message), so a restart or an app that is down only delays it. Headers sent:
    X-Fits-Event      message.received | message.status
    X-Fits-Delivery   the delivery id (apps can use it to ignore repeats)
    X-Fits-Timestamp  seconds since 1970
    X-Fits-Signature  sha256=HMAC(app signing secret, "<timestamp>.<body>")
"""

from __future__ import annotations

import asyncio
import logging
import time

import httpx
from sqlalchemy import select

from ..db import Database, now_ms
from ..models import ClientApp, Delivery
from ..security import sign_event

logger = logging.getLogger("wa.delivery")


def backoff_ms(attempt: int) -> int:
    """5 s, 20 s, 80 s, 5 min, 20 min ... capped at 1 hour."""
    return min(3_600_000, 5000 * 4 ** (attempt - 1))


class Forwarder:
    def __init__(self, db: Database, attempts: int = 6, timeout: float = 10.0, http: httpx.AsyncClient | None = None):
        self.db = db
        self.attempts = attempts
        self._http = http or httpx.AsyncClient(timeout=timeout)
        self._task: asyncio.Task | None = None
        self._wake = asyncio.Event()

    def start(self) -> None:
        self._task = asyncio.create_task(self._loop(), name="forwarder")

    async def stop(self) -> None:
        if self._task:
            self._task.cancel()
        await self._http.aclose()

    def wake(self) -> None:
        self._wake.set()

    async def _loop(self) -> None:
        while True:
            try:
                await self.run_due()
            except Exception:  # noqa: BLE001 -- the loop must survive anything
                logger.exception("forwarder pass failed")
            try:
                await asyncio.wait_for(self._wake.wait(), timeout=2.0)
            except asyncio.TimeoutError:
                pass
            self._wake.clear()

    async def run_due(self, limit: int = 50) -> int:
        """Send every delivery that is due. Returns how many were attempted."""
        with self.db.session() as s:
            due = list(s.execute(select(Delivery, ClientApp).join(ClientApp, ClientApp.id == Delivery.app_id)
                                 .where(Delivery.status == "pending", Delivery.next_ms <= now_ms())
                                 .order_by(Delivery.id).limit(limit)))
            jobs = [(d.id, d.event, d.payload, d.attempts, a.callback_url, a.signing_secret, a.name, a.active) for d, a in due]
        for job in jobs:
            await self._send(*job)
        return len(jobs)

    async def _send(self, delivery_id, event, payload, attempts, url, secret, app_name, active) -> None:
        error = ""
        if not active:
            error = "app is switched off"
        elif not url:
            error = "app has no callback URL"
        else:
            body = payload.encode()
            ts = int(time.time())
            try:
                response = await self._http.post(url, content=body, headers={
                    "content-type": "application/json", "x-fits-event": event, "x-fits-delivery": str(delivery_id),
                    "x-fits-timestamp": str(ts), "x-fits-signature": sign_event(secret, ts, body)})
                if response.status_code < 300:
                    with self.db.session() as s:
                        row = s.get(Delivery, delivery_id)
                        row.status, row.attempts, row.done_ms, row.last_error = "delivered", attempts + 1, now_ms(), ""
                    logger.info("event delivered", extra={"event": {"app": app_name, "type": event, "delivery": delivery_id}})
                    return
                error = f"HTTP {response.status_code}"
            except httpx.HTTPError as exc:
                error = type(exc).__name__
        with self.db.session() as s:
            row = s.get(Delivery, delivery_id)
            row.attempts = attempts + 1
            row.last_error = error[:300]
            if row.attempts >= self.attempts:
                row.status = "failed"
                logger.warning("event delivery failed for good", extra={"event": {"app": app_name, "type": event,
                                                                                    "delivery": delivery_id, "error": error}})
            else:
                row.next_ms = now_ms() + backoff_ms(row.attempts)
                logger.info("event delivery will be retried", extra={"event": {"app": app_name, "delivery": delivery_id,
                                                                                 "attempt": row.attempts, "error": error}})
