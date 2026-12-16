"""Reading Meta's webhooks: is it really from Meta, and what does it say."""

from __future__ import annotations

import hashlib
import hmac

from .models import Contact, InboundMessage, StatusUpdate


def signature_ok(raw_body: bytes, header: str | None, app_secret: str) -> bool:
    """Meta signs every webhook: X-Hub-Signature-256 = "sha256=" + HMAC-SHA256(body, app secret)."""
    if not app_secret or not header or not header.startswith("sha256="):
        return False
    expected = hmac.new(app_secret.encode(), raw_body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, header.removeprefix("sha256=").strip().lower())


def _text_of(message: dict) -> str:
    kind = message.get("type", "")
    part = message.get(kind) if isinstance(message.get(kind), dict) else {}
    if kind == "text":
        return str(part.get("body") or "")
    if kind == "button":                       # a quick-reply button on a template
        return str(part.get("text") or part.get("payload") or "")
    if kind == "interactive":
        reply = part.get("button_reply") or part.get("list_reply") or {}
        return " - ".join(x for x in (str(reply.get("title") or ""), str(reply.get("description") or "")) if x)
    if kind in ("image", "video", "document"):
        return str(part.get("caption") or "")
    if kind == "location":
        place = ", ".join(str(part[k]) for k in ("name", "address") if part.get(k))
        return f"My location: {place} ({part.get('latitude')}, {part.get('longitude')})".replace(":  (", ": (")
    return ""


def _contacts(value: dict) -> dict[str, Contact]:
    """Each sender by every id Meta may use for them (phone number or BSUID)."""
    out: dict[str, Contact] = {}
    for c in value.get("contacts") or []:
        wa_id, user_id = str(c.get("wa_id") or ""), str(c.get("user_id") or "")
        profile = c.get("profile") or {}
        phone = wa_id if wa_id.isdigit() else ""
        contact = Contact(id=phone or user_id or wa_id, phone=phone, user_id=user_id,
                          name=str(profile.get("name") or ""), username=str(profile.get("username") or c.get("username") or ""))
        for key in {wa_id, user_id} - {""}:
            out[key] = contact
    return out


def parse_payload(payload: dict) -> tuple[list[InboundMessage], list[StatusUpdate]]:
    """All messages and status updates in one webhook (Meta may batch several)."""
    messages: list[InboundMessage] = []
    statuses: list[StatusUpdate] = []
    if payload.get("object") != "whatsapp_business_account":
        return messages, statuses
    for entry in payload.get("entry") or []:
        for change in entry.get("changes") or []:
            if change.get("field") != "messages":
                continue
            value = change.get("value") or {}
            number_id = str((value.get("metadata") or {}).get("phone_number_id") or "")
            contacts = _contacts(value)
            for m in value.get("messages") or []:
                sender = str(m.get("from") or m.get("user_id") or "")
                user_id = str(m.get("user_id") or "")
                contact = contacts.get(sender) or contacts.get(user_id) or Contact(
                    id=sender if sender.isdigit() else (user_id or sender), phone=sender if sender.isdigit() else "",
                    user_id=user_id)
                kind = str(m.get("type") or "unsupported")
                messages.append(InboundMessage(
                    message_id=str(m.get("id") or ""), contact=contact, type=kind, text=_text_of(m).strip(),
                    timestamp=int(m.get("timestamp") or 0), phone_number_id=number_id,
                    reply_to=str((m.get("context") or {}).get("id") or ""), raw=m))
            for s in value.get("statuses") or []:
                errors = s.get("errors") or []
                first = errors[0] if errors else {}
                detail = str((first.get("error_data") or {}).get("details") or first.get("message") or first.get("title") or "")
                statuses.append(StatusUpdate(
                    message_id=str(s.get("id") or ""), status=str(s.get("status") or ""),
                    recipient=str(s.get("recipient_id") or s.get("recipient_user_id") or ""),
                    timestamp=int(s.get("timestamp") or 0), error_code=first.get("code"), error=detail[:300],
                    pricing_category=str((s.get("pricing") or {}).get("category") or "")))
    return messages, statuses
