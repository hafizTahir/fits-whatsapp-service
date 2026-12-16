"""The API other FITS modules call (header X-Api-Key). Documented in docs/api.md."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from ..db import now_ms
from ..meta import TemplateSpec, WhatsAppError, normalize
from ..models import ClientApp, Contact, Message
from ..services.messenger import WINDOW_MS, SendRefused, Template
from .deps import AppDep

router = APIRouter(prefix="/v1", tags=["client apps"])


class TemplateIn(BaseModel):
    name: str = Field(min_length=1, max_length=512)
    language: str = Field(default="en", max_length=15)
    params: list[str] = Field(default_factory=list, max_length=20)


class SendIn(BaseModel):
    to: str = Field(min_length=3, max_length=160)
    text: str = Field(default="", max_length=4096)
    template: TemplateIn | None = None
    purpose: str = Field(default="", max_length=40)
    ref: str = Field(default="", max_length=80)


def _message_out(m: Message) -> dict:
    return {"id": m.id, "message_id": m.wa_id, "to": m.contact_id, "kind": m.kind, "status": m.status,
            "error": m.error, "error_code": m.error_code, "purpose": m.purpose, "ref": m.ref, "created_ms": m.created_ms}


@router.get("/me")
def whoami(app: ClientApp = AppDep):
    return {"app": app.name, "display_name": app.display_name, "keywords": app.keyword_list(), "is_default": app.is_default}


@router.post("/messages", status_code=201)
async def send_message(body: SendIn, request: Request, app: ClientApp = AppDep):
    """Text while the customer's 24-hour window is open, else the template (give both to let us choose)."""
    svc = request.app.state.services
    if not svc.settings.WHATSAPP_ACCESS_TOKEN:
        raise HTTPException(503, "WhatsApp is not connected yet (WHATSAPP_ACCESS_TOKEN)")
    template = Template(body.template.name, body.template.language, body.template.params) if body.template else None
    try:
        message = await svc.messenger.send(body.to, app=app, text=body.text, template=template,
                                           purpose=body.purpose, ref=body.ref)
    except SendRefused as exc:
        raise HTTPException(409, {"code": exc.code, "message": str(exc)}) from None
    if message.status == "failed":
        raise HTTPException(502, {"code": "meta_error", "message": message.error, "meta_code": message.error_code,
                                  "id": message.id})
    return _message_out(message)


@router.get("/messages/{message_id}")
def get_message(message_id: int, request: Request, app: ClientApp = AppDep):
    with request.app.state.services.db.session() as s:
        m = s.get(Message, message_id)
        if m is None or m.app_id != app.id:
            raise HTTPException(404, "no such message")
        return _message_out(m)


@router.get("/contacts/{contact}")
def get_contact(contact: str, request: Request, app: ClientApp = AppDep):
    """Can we write freely (window open)? Did they say STOP?"""
    svc = request.app.state.services
    cid = normalize(contact, svc.settings.WHATSAPP_DEFAULT_COUNTRY_CODE)
    with svc.db.session() as s:
        c = s.get(Contact, cid) if cid else None
        if c is None:
            return {"id": cid, "known": False, "window_open": False, "opted_out": False}
        return {"id": c.id, "known": True, "name": c.name, "opted_out": c.opted_out,
                "window_open": bool(c.last_in_ms and now_ms() - c.last_in_ms < WINDOW_MS),
                "owned_by_you": c.owner_app_id == app.id and (c.owner_until_ms or 0) > now_ms()}


@router.post("/contacts/{contact}/claim")
def claim_contact(contact: str, request: Request, app: ClientApp = AppDep):
    """Route this customer's next replies to the calling app (for OWNER_HOURS)."""
    svc = request.app.state.services
    cid = normalize(contact, svc.settings.WHATSAPP_DEFAULT_COUNTRY_CODE)
    if not cid:
        raise HTTPException(400, "not a phone number or WhatsApp user ID")
    with svc.db.session() as s:
        c = s.get(Contact, cid) or Contact(id=cid, phone=cid if cid.isdigit() else "")
        c.owner_app_id, c.owner_until_ms = app.id, now_ms() + svc.messenger.owner_ms
        s.add(c)
    return {"ok": True, "contact": cid}


@router.get("/templates")
async def list_templates(request: Request, app: ClientApp = AppDep):
    try:
        return {"templates": await request.app.state.services.client.list_templates()}
    except WhatsAppError as exc:
        raise HTTPException(502, str(exc)) from None


class TemplateSpecIn(BaseModel):
    name: str = Field(pattern=r"^[a-z0-9_]{1,512}$")
    language: str = Field(default="en", max_length=15)
    body: str = Field(min_length=1, max_length=1024)
    example: list[str] = Field(default_factory=list)
    category: str = Field(default="UTILITY", pattern="^(UTILITY|MARKETING|AUTHENTICATION)$")
    footer: str = Field(default="", max_length=60)


@router.post("/templates", status_code=201)
async def submit_template(body: TemplateSpecIn, request: Request, app: ClientApp = AppDep):
    """Submit an app's template to Meta for approval (utility: usually minutes to hours)."""
    if body.body.count("{{") != len(body.example):
        raise HTTPException(400, "give one example value per {{n}} placeholder")
    spec = TemplateSpec(body.name, body.language, body.body, tuple(body.example), body.category, body.footer)
    try:
        return await request.app.state.services.client.create_template(spec)
    except WhatsAppError as exc:
        raise HTTPException(502, str(exc)) from None
