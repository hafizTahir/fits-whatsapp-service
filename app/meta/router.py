"""The webhook endpoint for FastAPI: Meta's subscribe check (GET) and events (POST).

Meta expects a quick 200; the handler runs in the background. Meta retries
deliveries it thinks failed, so the same message id can arrive twice: repeats
are dropped here (recent ids kept in memory).
"""

from __future__ import annotations

import asyncio
import hmac
import json
import logging
from collections import OrderedDict
from typing import Protocol

from fastapi import APIRouter, Request, Response

from .config import WhatsAppConfig
from .models import InboundMessage, StatusUpdate
from .phones import mask
from .webhook import parse_payload, signature_ok

logger = logging.getLogger("whatsapp.webhook")

MAX_BODY = 1_000_000


class WhatsAppHandler(Protocol):
    async def on_message(self, message: InboundMessage) -> None: ...

    async def on_status(self, status: StatusUpdate) -> None: ...


class _Seen:
    def __init__(self, size: int = 5000):
        self._ids: OrderedDict[str, None] = OrderedDict()
        self._size = size

    def first_time(self, key: str) -> bool:
        if not key:
            return True
        if key in self._ids:
            return False
        self._ids[key] = None
        while len(self._ids) > self._size:
            self._ids.popitem(last=False)
        return True


def webhook_router(config: WhatsAppConfig | callable, handler: WhatsAppHandler | callable,
                   path: str = "/webhooks/whatsapp") -> APIRouter:
    """`config` and `handler` may be objects or functions returning them (read on each request,
    so settings or the handler can change while the app runs)."""
    router = APIRouter()
    seen = _Seen()
    tasks: set[asyncio.Task] = set()
    get_config = config if callable(config) and not isinstance(config, WhatsAppConfig) else (lambda: config)
    get_handler = handler if callable(handler) and not hasattr(handler, "on_message") else (lambda: handler)

    @router.get(path, include_in_schema=False)
    async def subscribe(request: Request) -> Response:
        cfg = get_config()
        q = request.query_params
        token = q.get("hub.verify_token") or ""
        if q.get("hub.mode") == "subscribe" and cfg.verify_token and hmac.compare_digest(token, cfg.verify_token):
            logger.info("whatsapp webhook subscribed")
            return Response(q.get("hub.challenge") or "", media_type="text/plain")
        logger.warning("whatsapp webhook subscribe refused (verify token does not match)")
        return Response("forbidden", status_code=403, media_type="text/plain")

    @router.post(path, include_in_schema=False)
    async def receive(request: Request) -> Response:
        cfg = get_config()
        if not cfg.can_receive:
            return Response("whatsapp not set up", status_code=503, media_type="text/plain")
        raw = await request.body()
        if len(raw) > MAX_BODY:
            return Response("too large", status_code=413, media_type="text/plain")
        if not signature_ok(raw, request.headers.get("x-hub-signature-256"), cfg.app_secret):
            logger.warning("whatsapp webhook with a bad signature refused")
            return Response("bad signature", status_code=401, media_type="text/plain")
        try:
            messages, statuses = parse_payload(json.loads(raw))
        except (ValueError, TypeError, AttributeError):
            logger.warning("whatsapp webhook body could not be read")
            return Response("ok", media_type="text/plain")      # never make Meta retry junk
        target = get_handler()
        for message in messages:
            if cfg.phone_number_id and message.phone_number_id and message.phone_number_id != cfg.phone_number_id:
                continue                                           # another number on the same app
            if seen.first_time("m:" + message.message_id):
                logger.info("whatsapp message in", extra={"event": {
                    "from": mask(message.contact.id), "type": message.type, "message_id": message.message_id}})
                _spawn(tasks, target.on_message(message), "message")
        for status in statuses:
            if seen.first_time(f"s:{status.message_id}:{status.status}"):
                _spawn(tasks, target.on_status(status), "status")
        return Response("ok", media_type="text/plain")

    return router


def _spawn(tasks: set, coroutine, what: str) -> None:
    async def run():
        try:
            await coroutine
        except Exception:  # noqa: BLE001 -- one bad message must not stop the others
            logger.exception("whatsapp %s handler failed", what)
    task = asyncio.create_task(run())
    tasks.add(task)
    task.add_done_callback(tasks.discard)
