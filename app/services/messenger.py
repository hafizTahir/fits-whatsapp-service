"""Sending and receiving, the WhatsApp rules, and which app a conversation belongs to.

Meta's rules, applied here once for every app:
- Free text only within 24 hours of the customer's last message (the window).
  Outside it, only an approved template. An app may give both: the text is used
  while the window is open (cheaper and friendlier), the template otherwise.
- "STOP" (or إيقاف) turns off messages that apps start; replies to a customer
  who writes again still work. "START" (or ابدأ) turns them back on.

Routing an incoming message to an app, first match wins:
1. it starts with one of an app's keywords ("queue ...") -> that app;
2. the app that owns the conversation (it wrote to or got a message from this
   customer within OWNER_HOURS) -> that app;
3. the default app -> that app; otherwise it waits in the dashboard.
"""

from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass

from sqlalchemy import select

from ..db import Database, now_ms
from ..meta import InboundMessage, StatusUpdate, WhatsAppClient, WhatsAppError, mask, normalize
from ..models import ClientApp, Contact, Delivery, Message

logger = logging.getLogger("wa.messenger")

WINDOW_MS = 24 * 3600 * 1000
STOP_WORDS = {"stop", "unsubscribe", "إيقاف", "ايقاف", "الغاء الاشتراك", "إلغاء الاشتراك"}
START_WORDS = {"start", "subscribe", "ابدأ", "ابدا"}
_STATUS_RANK = {"": 0, "queued": 0, "sent": 1, "delivered": 2, "read": 3, "failed": 4}
_TEXT = {
    "stopped": {"en": "You will no longer receive messages from us. Write START to receive them again.",
                "ar": "لن تصلك رسائل منا بعد الآن. اكتب ابدأ لاستقبالها مرة أخرى."},
    "started": {"en": "Welcome back! You will receive our messages again.", "ar": "أهلًا بعودتك! ستصلك رسائلنا مرة أخرى."},
}


def language_of(text: str) -> str:
    arabic = sum(1 for ch in text or "" if "؀" <= ch <= "ۿ")
    latin = sum(1 for ch in text or "" if ch.isascii() and ch.isalpha())
    return "ar" if arabic > latin else "en"


class SendRefused(Exception):
    """The message cannot be sent under WhatsApp's rules (code says why)."""

    def __init__(self, code: str, message: str):
        self.code = code
        super().__init__(message)


@dataclass
class Template:
    name: str
    language: str
    params: list[str]


class Messenger:
    def __init__(self, db: Database, client: WhatsAppClient, owner_hours: int = 24, country_code: str = "968"):
        self.db = db
        self.client = client
        self.owner_ms = owner_hours * 3600 * 1000
        self.country_code = country_code

    # --- sending ------------------------------------------------------------------------

    async def send(self, to: str, *, app: ClientApp | None, text: str = "", template: Template | None = None,
                   purpose: str = "", ref: str = "", actor: str = "") -> Message:
        """Send as `app` (None = a person in the dashboard). Raises SendRefused; a Meta
        failure is recorded on the message (status failed) and returned."""
        contact_id = normalize(to, self.country_code)
        if not contact_id:
            raise SendRefused("bad_number", "not a phone number or WhatsApp user ID")
        if not text and template is None:
            raise SendRefused("empty", "give a text, a template, or both")
        with self.db.session() as s:
            contact = s.get(Contact, contact_id)
            window = bool(contact and contact.last_in_ms and now_ms() - contact.last_in_ms < WINDOW_MS)
            if contact and contact.opted_out and not window:
                raise SendRefused("opted_out", "the customer wrote STOP: only replies after they write again")
        use_text = bool(text) and (window or template is None)
        if use_text and not window:
            raise SendRefused("needs_template", "more than 24 hours since the customer last wrote: send a template")
        try:
            if use_text:
                result = await self.client.send_text(contact_id, text)
                kind, body = "text", text
            else:
                result = await self.client.send_template(contact_id, template.name, template.language, template.params)
                kind, body = f"template:{template.name}", text or " | ".join(template.params)
            status, error, code, wa_id = "sent", "", None, result.message_id
        except WhatsAppError as exc:
            kind = "text" if use_text else f"template:{template.name}"
            body = text or " | ".join(template.params if template else [])
            status, error, code, wa_id = "failed", str(exc)[:300], exc.code, ""
        with self.db.session() as s:
            contact = s.get(Contact, contact_id) or Contact(id=contact_id, phone=contact_id if contact_id.isdigit() else "")
            contact.last_ms = now_ms()
            if app is not None:
                contact.owner_app_id, contact.owner_until_ms = app.id, now_ms() + self.owner_ms
            s.add(contact)
            message = Message(wa_id=wa_id, contact_id=contact_id, direction="out", kind=kind, body=body[:4096],
                              status=status, error=error, error_code=code, app_id=app.id if app else None,
                              purpose=purpose[:40], ref=ref[:80])
            s.add(message)
            s.flush()
            s.refresh(message)
        logger.info("message out", extra={"event": {"to": mask(contact_id), "app": app.name if app else actor or "dashboard",
                                                    "kind": kind, "status": status, "code": code}})
        return message

    # --- receiving (Meta webhook handler) ----------------------------------------------

    async def on_message(self, message: InboundMessage) -> None:
        key = message.contact.id
        if not key:
            return
        text = message.text.strip()
        with self.db.session() as s:
            if message.message_id and s.scalar(select(Message.id).where(Message.wa_id == message.message_id,
                                                                         Message.direction == "in")):
                return                                                  # Meta delivered it twice
            contact = s.get(Contact, key) or Contact(id=key)
            contact.phone = message.contact.phone or contact.phone or ""
            contact.user_id = message.contact.user_id or contact.user_id or ""
            contact.name = message.contact.name or contact.name or ""
            contact.last_in_ms = contact.last_ms = now_ms()
            contact.unread = (contact.unread or 0) + 1
            s.add(contact)
            word = text.lower().strip(" .!")
            command = "stop" if word in STOP_WORDS else "start" if word in START_WORDS else ""
            if command:
                contact.opted_out = command == "stop"
            app = None if command else self._route(s, contact, text)
            row = Message(wa_id=message.message_id, contact_id=key, direction="in", kind=message.type,
                          body=text or f"[{message.type}]", status="received", app_id=app.id if app else None)
            s.add(row)
            if app is not None:
                contact.owner_app_id, contact.owner_until_ms = app.id, now_ms() + self.owner_ms
                s.add(Delivery(app_id=app.id, event="message.received", payload=json.dumps({
                    "event": "message.received", "message_id": message.message_id,
                    "contact": {"id": key, "phone": contact.phone, "name": contact.name},
                    "type": message.type, "text": text, "timestamp": message.timestamp,
                    "reply_to": message.reply_to, "language": language_of(text)}, ensure_ascii=False)))
            app_name = app.name if app else ""
        logger.info("message in", extra={"event": {"from": mask(key), "type": message.type, "app": app_name or command or "unrouted"}})
        if command:
            await self.client.send_text(key, _TEXT["stopped" if command == "stop" else "started"][language_of(text)])
        elif app_name:
            await self.client.mark_read(message.message_id)        # blue ticks + "typing..." while the app answers

    def _route(self, s, contact: Contact, text: str) -> ClientApp | None:
        apps = list(s.scalars(select(ClientApp).where(ClientApp.active.is_(True))))
        low = text.lower()
        for app in apps:
            for keyword in app.keyword_list():
                if re.match(rf"{re.escape(keyword)}(\b|$|\s)", low):
                    return app
        if contact.owner_app_id and (contact.owner_until_ms or 0) > now_ms():
            owner = next((a for a in apps if a.id == contact.owner_app_id), None)
            if owner is not None:
                return owner
        return next((a for a in apps if a.is_default), None)

    async def on_status(self, status: StatusUpdate) -> None:
        with self.db.session() as s:
            row = s.scalar(select(Message).where(Message.wa_id == status.message_id, Message.direction == "out"))
            if row is None or _STATUS_RANK.get(status.status, 0) < _STATUS_RANK.get(row.status, 0):
                return
            row.status, row.updated_ms = status.status, now_ms()
            if status.error:
                row.error, row.error_code = status.error[:300], status.error_code
            if row.app_id:
                s.add(Delivery(app_id=row.app_id, event="message.status", payload=json.dumps({
                    "event": "message.status", "id": row.id, "message_id": row.wa_id, "status": status.status,
                    "contact": row.contact_id, "ref": row.ref, "purpose": row.purpose,
                    "error_code": status.error_code, "error": status.error}, ensure_ascii=False)))
        if status.status == "failed":
            logger.warning("message failed at Meta", extra={"event": {"message_id": status.message_id, "code": status.error_code}})
