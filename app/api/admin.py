"""The dashboard's API (signed session cookie). Every change is written to the audit log."""

from __future__ import annotations

import re

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import case, func, select

from ..db import now_ms
from ..meta import WhatsAppError
from ..models import AuditLog, ClientApp, Contact, Delivery, Message
from ..security import hash_key, make_session, new_api_key, new_signing_secret, password_ok
from ..services.messenger import WINDOW_MS, SendRefused
from .deps import SESSION_COOKIE, AdminDep

router = APIRouter(prefix="/admin/api", tags=["dashboard"])
_NAME = re.compile(r"^[a-z][a-z0-9-]{1,39}$")


def _audit(svc, actor: str, action: str, detail: str = "") -> None:
    with svc.db.session() as s:
        s.add(AuditLog(actor=actor, action=action, detail=detail[:500]))


class LoginIn(BaseModel):
    username: str
    password: str


@router.post("/login")
def login(body: LoginIn, request: Request, response: Response):
    svc = request.app.state.services
    address = request.client.host if request.client else "?"
    if svc.login_limiter.blocked(address):
        raise HTTPException(429, "too many attempts: try again in 15 minutes")
    if body.username != svc.settings.ADMIN_USER or not password_ok(body.password, svc.settings.ADMIN_PASSWORD):
        svc.login_limiter.failed(address)
        raise HTTPException(401, "wrong user name or password")
    response.set_cookie(SESSION_COOKIE, make_session(svc.settings.SESSION_SECRET, body.username, svc.settings.SESSION_HOURS),
                        httponly=True, samesite="strict", secure=svc.settings.production, max_age=svc.settings.SESSION_HOURS * 3600)
    _audit(svc, body.username, "login")
    return {"ok": True, "user": body.username}


@router.post("/logout")
def logout(response: Response):
    response.delete_cookie(SESSION_COOKIE)
    return {"ok": True}


@router.get("/me")
def me(user: str = AdminDep):
    return {"user": user}


@router.get("/overview")
async def overview(request: Request, user: str = AdminDep):
    svc = request.app.state.services
    since = now_ms() - 24 * 3600 * 1000
    with svc.db.session() as s:
        counts = {
            "contacts": s.scalar(select(func.count(Contact.id))),
            "unread": s.scalar(select(func.coalesce(func.sum(Contact.unread), 0))),
            "open_windows": s.scalar(select(func.count(Contact.id)).where(Contact.last_in_ms > now_ms() - WINDOW_MS)),
            "in_24h": s.scalar(select(func.count(Message.id)).where(Message.direction == "in", Message.created_ms > since)),
            "out_24h": s.scalar(select(func.count(Message.id)).where(Message.direction == "out", Message.created_ms > since)),
            "failed_24h": s.scalar(select(func.count(Message.id)).where(Message.status == "failed", Message.created_ms > since)),
            "deliveries_pending": s.scalar(select(func.count(Delivery.id)).where(Delivery.status == "pending")),
            "deliveries_failed": s.scalar(select(func.count(Delivery.id)).where(Delivery.status == "failed")),
        }
        per_app = [{"app": name, "in_24h": i or 0, "out_24h": o or 0} for name, i, o in s.execute(
            select(ClientApp.name,
                   func.sum(case((Message.direction == "in", 1), else_=0)),
                   func.sum(case((Message.direction == "out", 1), else_=0)))
            .join(Message, Message.app_id == ClientApp.id, isouter=True)
            .where((Message.created_ms > since) | (Message.id.is_(None))).group_by(ClientApp.name))]
    connection = {"sending": bool(svc.settings.WHATSAPP_ACCESS_TOKEN and svc.settings.WHATSAPP_PHONE_NUMBER_ID),
                  "receiving": bool(svc.settings.WHATSAPP_APP_SECRET and svc.settings.WHATSAPP_VERIFY_TOKEN),
                  "missing": svc.meta_config.missing(), "graph_version": svc.settings.WHATSAPP_GRAPH_VERSION,
                  "webhook_path": "/webhooks/meta"}
    if connection["sending"]:
        try:
            connection["number"] = await svc.client.phone_number_info()
        except WhatsAppError as exc:
            connection["number_error"] = str(exc)
    return {"counts": counts, "per_app": per_app, "connection": connection}


@router.get("/conversations")
def conversations(request: Request, q: str = "", user: str = AdminDep):
    svc = request.app.state.services
    with svc.db.session() as s:
        stmt = select(Contact).order_by(Contact.last_ms.desc()).limit(300)
        if q:
            stmt = stmt.where(Contact.id.contains(q) | Contact.name.contains(q))
        rows = list(s.scalars(stmt))
        apps = {a.id: a.name for a in s.scalars(select(ClientApp))}
        out = []
        for c in rows:
            last = s.scalar(select(Message).where(Message.contact_id == c.id).order_by(Message.id.desc()).limit(1))
            out.append({"id": c.id, "phone": c.phone, "name": c.name, "unread": c.unread, "opted_out": c.opted_out,
                        "last_ms": c.last_ms, "window_open": bool(c.last_in_ms and now_ms() - c.last_in_ms < WINDOW_MS),
                        "owner": apps.get(c.owner_app_id) if (c.owner_until_ms or 0) > now_ms() else None,
                        "last_body": last.body[:120] if last else "", "last_direction": last.direction if last else ""})
    return {"conversations": out}


@router.get("/conversations/{contact}")
def thread(contact: str, request: Request, user: str = AdminDep):
    svc = request.app.state.services
    with svc.db.session() as s:
        c = s.get(Contact, contact)
        if c is None:
            raise HTTPException(404, "no such conversation")
        c.unread = 0
        apps = {a.id: a.name for a in s.scalars(select(ClientApp))}
        messages = [{"id": m.id, "direction": m.direction, "kind": m.kind, "body": m.body, "status": m.status,
                     "error": m.error, "app": apps.get(m.app_id) or "", "purpose": m.purpose, "ref": m.ref,
                     "created_ms": m.created_ms}
                    for m in s.scalars(select(Message).where(Message.contact_id == contact).order_by(Message.id.desc()).limit(300))]
        return {"contact": {"id": c.id, "phone": c.phone, "name": c.name, "opted_out": c.opted_out,
                            "window_open": bool(c.last_in_ms and now_ms() - c.last_in_ms < WINDOW_MS),
                            "owner": apps.get(c.owner_app_id) if (c.owner_until_ms or 0) > now_ms() else None},
                "messages": list(reversed(messages))}


class ReplyIn(BaseModel):
    text: str = Field(min_length=1, max_length=4096)


@router.post("/conversations/{contact}/reply")
async def reply(contact: str, body: ReplyIn, request: Request, user: str = AdminDep):
    svc = request.app.state.services
    try:
        message = await svc.messenger.send(contact, app=None, text=body.text, purpose="manual", actor=user)
    except SendRefused as exc:
        raise HTTPException(409, str(exc)) from None
    with svc.db.session() as s:
        c = s.get(Contact, contact)
        if c is not None:
            c.unread = 0                                    # answered = read
    _audit(svc, user, "manual_reply", f"to ***{contact[-3:]}")
    if message.status == "failed":
        raise HTTPException(502, message.error)
    return {"ok": True, "id": message.id}


# --- client apps --------------------------------------------------------------------------

class AppIn(BaseModel):
    name: str
    display_name: str = ""
    callback_url: str = ""
    keywords: str = ""
    is_default: bool = False
    active: bool = True


def _app_out(a: ClientApp) -> dict:
    return {"id": a.id, "name": a.name, "display_name": a.display_name, "callback_url": a.callback_url,
            "keywords": a.keywords, "is_default": a.is_default, "active": a.active, "key_prefix": a.key_prefix,
            "created_ms": a.created_ms}


def _check_app(body: AppIn) -> None:
    if not _NAME.match(body.name):
        raise HTTPException(400, "name: lowercase letters, digits and -, e.g. qms")
    if body.callback_url and not re.match(r"^https?://[^\s]+$", body.callback_url):
        raise HTTPException(400, "callback URL must start with http:// or https://")


@router.get("/apps")
def list_apps(request: Request, user: str = AdminDep):
    with request.app.state.services.db.session() as s:
        return {"apps": [_app_out(a) for a in s.scalars(select(ClientApp).order_by(ClientApp.name))]}


@router.post("/apps", status_code=201)
def create_app(body: AppIn, request: Request, user: str = AdminDep):
    """Returns the API key and signing secret ONCE: copy them into the app's settings."""
    _check_app(body)
    svc = request.app.state.services
    key, secret = new_api_key(), new_signing_secret()
    with svc.db.session() as s:
        if s.scalar(select(ClientApp.id).where(ClientApp.name == body.name)):
            raise HTTPException(409, "an app with that name exists")
        if body.is_default:
            for other in s.scalars(select(ClientApp).where(ClientApp.is_default.is_(True))):
                other.is_default = False
        app = ClientApp(name=body.name, display_name=body.display_name, callback_url=body.callback_url,
                        keywords=body.keywords, is_default=body.is_default, active=body.active,
                        key_hash=hash_key(key), key_prefix=key[:10], signing_secret=secret)
        s.add(app)
        s.flush()
        out = _app_out(app)
    _audit(svc, user, "app_created", body.name)
    return {**out, "api_key": key, "signing_secret": secret}


@router.put("/apps/{app_id}")
def update_app(app_id: int, body: AppIn, request: Request, user: str = AdminDep):
    _check_app(body)
    svc = request.app.state.services
    with svc.db.session() as s:
        app = s.get(ClientApp, app_id)
        if app is None:
            raise HTTPException(404, "no such app")
        if body.is_default:
            for other in s.scalars(select(ClientApp).where(ClientApp.is_default.is_(True), ClientApp.id != app_id)):
                other.is_default = False
        app.display_name, app.callback_url, app.keywords = body.display_name, body.callback_url, body.keywords
        app.is_default, app.active = body.is_default, body.active
        out = _app_out(app)
    _audit(svc, user, "app_updated", body.name)
    return out


@router.post("/apps/{app_id}/rotate")
def rotate_keys(app_id: int, request: Request, user: str = AdminDep):
    """New API key and signing secret; the old ones stop working at once."""
    svc = request.app.state.services
    key, secret = new_api_key(), new_signing_secret()
    with svc.db.session() as s:
        app = s.get(ClientApp, app_id)
        if app is None:
            raise HTTPException(404, "no such app")
        app.key_hash, app.key_prefix, app.signing_secret = hash_key(key), key[:10], secret
        name = app.name
    _audit(svc, user, "app_keys_rotated", name)
    return {"api_key": key, "signing_secret": secret}


# --- deliveries, templates, test, audit --------------------------------------------------------

@router.get("/deliveries")
def deliveries(request: Request, status: str = "", user: str = AdminDep):
    with request.app.state.services.db.session() as s:
        stmt = select(Delivery, ClientApp.name).join(ClientApp, ClientApp.id == Delivery.app_id).order_by(Delivery.id.desc()).limit(200)
        if status:
            stmt = stmt.where(Delivery.status == status)
        return {"deliveries": [{"id": d.id, "app": name, "event": d.event, "status": d.status, "attempts": d.attempts,
                                "last_error": d.last_error, "created_ms": d.created_ms, "done_ms": d.done_ms}
                               for d, name in s.execute(stmt)]}


@router.post("/deliveries/{delivery_id}/retry")
def retry_delivery(delivery_id: int, request: Request, user: str = AdminDep):
    svc = request.app.state.services
    with svc.db.session() as s:
        d = s.get(Delivery, delivery_id)
        if d is None:
            raise HTTPException(404, "no such delivery")
        d.status, d.attempts, d.next_ms = "pending", 0, now_ms()
    svc.forwarder.wake()
    _audit(svc, user, "delivery_retried", str(delivery_id))
    return {"ok": True}


@router.get("/templates")
async def templates(request: Request, user: str = AdminDep):
    try:
        return {"templates": await request.app.state.services.client.list_templates()}
    except WhatsAppError as exc:
        raise HTTPException(502, str(exc)) from None


class TestIn(BaseModel):
    to: str


@router.post("/test")
async def send_test(body: TestIn, request: Request, user: str = AdminDep):
    """Meta's own approved hello_world template: proves the whole set-up."""
    svc = request.app.state.services
    from ..services.messenger import Template
    try:
        message = await svc.messenger.send(body.to, app=None, template=Template("hello_world", "en_US", []),
                                           purpose="test", actor=user)
    except SendRefused as exc:
        raise HTTPException(409, str(exc)) from None
    if message.status == "failed":
        raise HTTPException(502, message.error)
    return {"ok": True, "id": message.id}


@router.get("/audit")
def audit(request: Request, user: str = AdminDep):
    with request.app.state.services.db.session() as s:
        return {"entries": [{"actor": a.actor, "action": a.action, "detail": a.detail, "at_ms": a.at_ms}
                            for a in s.scalars(select(AuditLog).order_by(AuditLog.id.desc()).limit(200))]}
