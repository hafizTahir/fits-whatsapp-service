"""The stand-alone WhatsApp package: phone numbers, Meta's webhook (signature, parsing,
usernames/BSUIDs, repeats), and the Cloud API client (payloads, errors, retries)."""

from __future__ import annotations

import hashlib
import hmac
import json

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.meta import (TemplateSpec, WhatsAppClient, WhatsAppConfig, WhatsAppError, is_bsuid, mask,
                                    normalize, parse_payload, signature_ok, webhook_router)
from app.meta.client import clean_param
from app.meta.phones import is_mobile

CONFIG = WhatsAppConfig(access_token="token", phone_number_id="111", business_account_id="222",
                        app_secret="app-secret", verify_token="verify-me")


# --- numbers ----------------------------------------------------------------------------

def test_numbers_are_written_the_way_whatsapp_wants():
    assert normalize("+968 9123 4567") == normalize("0096891234567") == normalize("91234567") == "96891234567"
    assert normalize("OM.1A2B3C4D5E6F") == "OM.1A2B3C4D5E6F"          # a username's user ID stays as it is
    assert normalize("12") == "" and normalize("") == ""
    assert is_bsuid("BR.1A2B3C4D5E") and not is_bsuid("96891234567")
    assert is_mobile("91234567") and is_mobile("72345678") and not is_mobile("21175203")   # Oman landlines: no WhatsApp
    assert mask("96891234567") == "***567"


def test_template_parameters_meta_accepts():
    assert clean_param("line one\nline two\tend") == "line one line two end"
    assert clean_param("a      b") == "a   b" and clean_param("") == "-" and len(clean_param("x" * 5000)) == 1000


def test_template_spec_payload():
    spec = TemplateSpec("call_link", "en", "Hello from {{1}}: {{2}}. Thanks.", ("Shop", "https://x.om"))
    body = spec.payload()
    assert body["category"] == "UTILITY" and body["parameter_format"] == "POSITIONAL"
    assert body["components"][0] == {"type": "BODY", "text": spec.body, "example": {"body_text": [["Shop", "https://x.om"]]}}


def test_config_from_environment_names_only_what_is_missing(monkeypatch):
    monkeypatch.setenv("WHATSAPP_ACCESS_TOKEN", "t")
    monkeypatch.setenv("WHATSAPP_PHONE_NUMBER_ID", "1")
    for name in ("BUSINESS_ACCOUNT_ID", "APP_SECRET", "VERIFY_TOKEN", "GRAPH_VERSION"):
        monkeypatch.delenv("WHATSAPP_" + name, raising=False)
    config = WhatsAppConfig.from_env()
    assert config.can_send and not config.can_receive and config.graph_version == "v26.0"
    assert config.missing() == ["WHATSAPP_BUSINESS_ACCOUNT_ID", "WHATSAPP_APP_SECRET", "WHATSAPP_VERIFY_TOKEN"]


# --- webhook ------------------------------------------------------------------------------

def _sign(body: bytes, secret: str = "app-secret") -> str:
    return "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()


def _inbound(text="Hello", sender="96891234567", user_id="OM.AAAABBBBCCCC", wa_id=None, message_id="wamid.1"):
    return {"object": "whatsapp_business_account", "entry": [{"id": "222", "changes": [{"field": "messages", "value": {
        "messaging_product": "whatsapp", "metadata": {"phone_number_id": "111", "display_phone_number": "96821175201"},
        "contacts": [{"profile": {"name": "Tahir"}, "wa_id": wa_id or sender, "user_id": user_id}],
        "messages": [{"from": sender, "id": message_id, "timestamp": "1797000000", "type": "text",
                      "text": {"body": text}, "user_id": user_id}]}}]}]}


def test_only_meta_signed_webhooks_are_trusted():
    body = json.dumps(_inbound()).encode()
    assert signature_ok(body, _sign(body), "app-secret")
    assert not signature_ok(body, _sign(body, "other"), "app-secret")
    assert not signature_ok(body, None, "app-secret") and not signature_ok(body, _sign(body), "")
    assert not signature_ok(body + b" ", _sign(body), "app-secret")


def test_a_message_from_a_number_and_from_a_username():
    messages, statuses = parse_payload(_inbound())
    m = messages[0]
    assert (m.text, m.type, m.contact.id, m.contact.phone, m.contact.user_id, m.contact.name) == (
        "Hello", "text", "96891234567", "96891234567", "OM.AAAABBBBCCCC", "Tahir")
    hidden = parse_payload(_inbound(sender="OM.AAAABBBBCCCC"))[0][0]   # a username: no phone number at all
    assert hidden.contact.id == "OM.AAAABBBBCCCC" and hidden.contact.phone == "" and not statuses


def test_buttons_lists_locations_and_media_become_text():
    base = _inbound()
    msg = base["entry"][0]["changes"][0]["value"]["messages"][0]
    for kind, part, expected in [
        ("button", {"text": "Confirm"}, "Confirm"),
        ("interactive", {"type": "list_reply", "list_reply": {"id": "1", "title": "Seafood", "description": "Fresh"}}, "Seafood - Fresh"),
        ("location", {"latitude": 23.6, "longitude": 58.5, "name": "Home"}, "My location: Home (23.6, 58.5)"),
        ("image", {"id": "m1", "caption": "this one"}, "this one"),
        ("audio", {"id": "a1"}, ""),
    ]:
        msg.pop("text", None)
        msg["type"], msg[kind] = kind, part
        assert parse_payload(base)[0][0].text == expected, kind


def test_statuses_with_errors_and_pricing():
    payload = {"object": "whatsapp_business_account", "entry": [{"changes": [{"field": "messages", "value": {
        "statuses": [{"id": "wamid.9", "status": "failed", "timestamp": "1", "recipient_id": "96891234567",
                      "pricing": {"category": "utility"},
                      "errors": [{"code": 131047, "title": "Re-engagement message", "error_data": {"details": "window closed"}}]}]}}]}]}
    status = parse_payload(payload)[1][0]
    assert (status.status, status.error_code, status.error, status.pricing_category) == ("failed", 131047, "window closed", "utility")
    assert parse_payload({"object": "page"}) == ([], [])


class _Handler:
    def __init__(self):
        self.messages, self.statuses = [], []

    async def on_message(self, message):
        self.messages.append(message)

    async def on_status(self, status):
        self.statuses.append(status)


def _app(config=CONFIG, handler=None):
    app = FastAPI()
    handler = handler or _Handler()
    app.include_router(webhook_router(config, handler))
    return app, handler


def test_meta_subscribes_only_with_our_verify_token():
    app, _ = _app()
    with TestClient(app) as client:
        ok = client.get("/webhooks/whatsapp", params={"hub.mode": "subscribe", "hub.verify_token": "verify-me", "hub.challenge": "42"})
        assert ok.status_code == 200 and ok.text == "42"
        assert client.get("/webhooks/whatsapp", params={"hub.mode": "subscribe", "hub.verify_token": "nope",
                                                        "hub.challenge": "42"}).status_code == 403


def test_webhook_events_reach_the_handler_once():
    app, handler = _app()
    body = json.dumps(_inbound()).encode()
    with TestClient(app) as client:
        headers = {"x-hub-signature-256": _sign(body), "content-type": "application/json"}
        assert client.post("/webhooks/whatsapp", content=body, headers=headers).status_code == 200
        assert client.post("/webhooks/whatsapp", content=body, headers=headers).status_code == 200   # Meta's retry
        assert client.post("/webhooks/whatsapp", content=body, headers={"x-hub-signature-256": _sign(body, "x")}).status_code == 401
        other = json.dumps(_inbound(message_id="wamid.2")).encode().replace(b'"111"', b'"999"')   # another number
        client.post("/webhooks/whatsapp", content=other, headers={"x-hub-signature-256": _sign(other)})
    assert [m.message_id for m in handler.messages] == ["wamid.1"]


def test_without_secrets_webhooks_are_refused():
    app, _ = _app(WhatsAppConfig(access_token="t", phone_number_id="1"))
    with TestClient(app) as client:
        assert client.post("/webhooks/whatsapp", content=b"{}").status_code == 503


# --- client --------------------------------------------------------------------------------

def _client(responder):
    seen = []

    def handler(request: httpx.Request):
        seen.append(request)
        return responder(request, len(seen))
    http = httpx.AsyncClient(base_url="https://graph.test/v26.0", transport=httpx.MockTransport(handler),
                             headers={"Authorization": "Bearer token"})
    return WhatsAppClient(CONFIG, http=http), seen


def _sent(message_id="wamid.out"):
    return httpx.Response(200, json={"messaging_product": "whatsapp", "messages": [{"id": message_id}]})


async def test_a_text_and_a_template_as_meta_expects_them():
    client, seen = _client(lambda r, n: _sent())
    result = await client.send_text("91234567", "Hi there", reply_to="wamid.in")
    sent = json.loads(seen[0].content)
    assert seen[0].url.path == "/v26.0/111/messages" and seen[0].headers["authorization"] == "Bearer token"
    assert sent == {"messaging_product": "whatsapp", "recipient_type": "individual", "to": "96891234567", "type": "text",
                    "text": {"body": "Hi there", "preview_url": False}, "context": {"message_id": "wamid.in"}}
    assert result.message_id == "wamid.out" and result.to == "96891234567"
    await client.send_template("OM.AAAABBBBCCCC", "call_link", "ar", ["Shop", "line\nbreak"])
    sent = json.loads(seen[1].content)
    assert sent["recipient"] == "OM.AAAABBBBCCCC" and "to" not in sent             # usernames: by user ID
    assert sent["template"] == {"name": "call_link", "language": {"code": "ar"}, "components": [
        {"type": "body", "parameters": [{"type": "text", "text": "Shop"}, {"type": "text", "text": "line break"}]}]}


async def test_read_receipt_with_typing_never_raises():
    client, seen = _client(lambda r, n: httpx.Response(400, json={"error": {"message": "bad", "code": 100}}))
    await client.mark_read("wamid.in")
    assert json.loads(seen[0].content) == {"messaging_product": "whatsapp", "status": "read", "message_id": "wamid.in",
                                           "typing_indicator": {"type": "text"}}


async def test_meta_errors_are_named_and_rate_limits_retried(monkeypatch):
    monkeypatch.setattr(WhatsAppClient, "ATTEMPTS", 3)
    monkeypatch.setattr("app.meta.client._retry_after", lambda error, attempt: 0)
    client, seen = _client(lambda r, n: httpx.Response(429, json={"error": {"message": "slow down", "code": 130429}})
                           if n < 3 else _sent("wamid.ok"))
    assert (await client.send_text("91234567", "x")).message_id == "wamid.ok" and len(seen) == 3

    client, seen = _client(lambda r, n: httpx.Response(400, json={"error": {
        "message": "Re-engagement message", "code": 131047, "error_data": {"details": "more than 24 hours"}}}))
    with pytest.raises(WhatsAppError) as caught:
        await client.send_text("91234567", "x")
    assert caught.value.needs_template and not caught.value.retryable and len(seen) == 1
    assert "24 hours" in str(caught.value) and "131047" in str(caught.value)
    with pytest.raises(WhatsAppError):
        await client.send_text("12", "x")                                        # not a number: never sent


async def test_templates_are_listed_and_submitted_to_the_business_account():
    def respond(request, n):
        if request.method == "GET":
            return httpx.Response(200, json={"data": [{"name": "call_link", "language": "en", "status": "APPROVED"}]})
        return httpx.Response(200, json={"id": "9", "status": "PENDING", "category": "UTILITY"})
    client, seen = _client(respond)
    assert (await client.list_templates())[0]["status"] == "APPROVED"
    assert seen[0].url.path == "/v26.0/222/message_templates"
    created = await client.create_template(TemplateSpec("x", "en", "Hi {{1}} there.", ("A",)))
    assert created["status"] == "PENDING" and json.loads(seen[1].content)["name"] == "x"


async def test_without_credentials_nothing_is_sent():
    client = WhatsAppClient(WhatsAppConfig())
    with pytest.raises(WhatsAppError, match="not set up"):
        await client.send_text("91234567", "x")
