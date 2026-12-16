"""The WhatsApp service end to end, with Meta and the client apps simulated."""

from __future__ import annotations

import hashlib
import hmac
import json

import httpx
import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import Services, create_app
from app.meta import SendResult, WhatsAppError
from app.models import Delivery
from app.security import verify_event
from app.services.delivery import Forwarder, backoff_ms

APP_SECRET = "meta-app-secret"


class FakeMeta:
    def __init__(self):
        self.sent, self.read, self.fail = [], [], None

    async def send_text(self, to, body, preview_url=False, reply_to=""):
        if self.fail:
            raise self.fail
        self.sent.append(("text", to, body))
        return SendResult(f"wamid.out{len(self.sent)}", to, "text")

    async def send_template(self, to, name, language, body=None, button_url=""):
        if self.fail:
            raise self.fail
        self.sent.append(("template", to, name, language, list(body or [])))
        return SendResult(f"wamid.out{len(self.sent)}", to, f"template:{name}")

    async def mark_read(self, message_id, typing=True):
        self.read.append(message_id)

    async def phone_number_info(self):
        return {"display_phone_number": "+968 2117 5201", "verified_name": "FITS", "quality_rating": "GREEN"}

    async def list_templates(self):
        return [{"name": "queue_called", "language": "en", "status": "APPROVED"}]

    async def create_template(self, spec):
        return {"id": "1", "status": "PENDING"}


class AppInbox:
    """A client app's callback URL, recording what it gets."""

    def __init__(self, status=200):
        self.got, self.status = [], status

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.got.append(request)
        return httpx.Response(self.status)


@pytest.fixture
def env(tmp_path):
    settings = Settings(APP_ENV="test", DATABASE_URL=f"sqlite:///{tmp_path}/wa.db", ADMIN_PASSWORD="admin-pass",
                        SESSION_SECRET="s" * 32, WHATSAPP_ACCESS_TOKEN="t", WHATSAPP_PHONE_NUMBER_ID="111",
                        WHATSAPP_BUSINESS_ACCOUNT_ID="222", WHATSAPP_APP_SECRET=APP_SECRET, WHATSAPP_VERIFY_TOKEN="verify",
                        DELIVERY_ATTEMPTS=3, _env_file=None)
    meta, inbox = FakeMeta(), AppInbox()
    http = httpx.AsyncClient(transport=httpx.MockTransport(inbox))
    services = Services(settings, client=meta)
    services.forwarder = Forwarder(services.db, attempts=3, http=http)
    app = create_app(settings, services, run_forwarder=False)
    with TestClient(app) as client:
        client.post("/admin/api/login", json={"username": "admin", "password": "admin-pass"})
        yield client, services, meta, inbox


def _new_app(client, name="qms", keywords="queue, طابور", default=False):
    r = client.post("/admin/api/apps", json={"name": name, "display_name": name.upper(), "keywords": keywords,
                                             "callback_url": f"http://{name}.test/whatsapp", "is_default": default})
    assert r.status_code == 201, r.text
    return r.json()


def _inbound(text, message_id="wamid.in1", sender="96891234567"):
    payload = {"object": "whatsapp_business_account", "entry": [{"changes": [{"field": "messages", "value": {
        "metadata": {"phone_number_id": "111"}, "contacts": [{"profile": {"name": "Aisha"}, "wa_id": sender}],
        "messages": [{"from": sender, "id": message_id, "timestamp": "1", "type": "text", "text": {"body": text}}]}}]}]}
    body = json.dumps(payload).encode()
    sig = "sha256=" + hmac.new(APP_SECRET.encode(), body, hashlib.sha256).hexdigest()
    return body, {"x-hub-signature-256": sig, "content-type": "application/json"}


def _post_inbound(client, text, message_id="wamid.in1"):
    body, headers = _inbound(text, message_id)
    assert client.post("/webhooks/meta", content=body, headers=headers).status_code == 200


def test_an_app_is_registered_once_and_its_key_works(env):
    client, *_ = env
    created = _new_app(client)
    assert created["api_key"].startswith("fwa_") and created["signing_secret"].startswith("whsec_")
    assert "api_key" not in client.get("/admin/api/apps").json()["apps"][0]          # shown once only
    me = client.get("/v1/me", headers={"x-api-key": created["api_key"]}).json()
    assert me["app"] == "qms" and me["keywords"] == ["queue", "طابور"]
    assert client.get("/v1/me", headers={"x-api-key": "fwa_wrong"}).status_code == 401
    rotated = client.post(f"/admin/api/apps/{created['id']}/rotate").json()
    assert client.get("/v1/me", headers={"x-api-key": created["api_key"]}).status_code == 401
    assert client.get("/v1/me", headers={"x-api-key": rotated["api_key"]}).status_code == 200


def test_whatsapps_24_hour_rule(env):
    client, services, meta, _ = env
    key = {"x-api-key": _new_app(client)["api_key"]}
    r = client.post("/v1/messages", json={"to": "91234567", "text": "Your turn"}, headers=key)
    assert r.status_code == 409 and r.json()["detail"]["code"] == "needs_template"
    tpl = {"name": "queue_called", "language": "en", "params": ["A-17", "4"]}
    r = client.post("/v1/messages", json={"to": "91234567", "text": "A-17, counter 4", "template": tpl, "ref": "A-17"}, headers=key)
    assert r.status_code == 201 and r.json()["kind"] == "template:queue_called" and r.json()["ref"] == "A-17"
    _post_inbound(client, "queue")                                                  # the customer writes: window open
    r = client.post("/v1/messages", json={"to": "91234567", "text": "A-17, counter 4", "template": tpl}, headers=key)
    assert r.json()["kind"] == "text" and meta.sent[-1] == ("text", "96891234567", "A-17, counter 4")
    contact = client.get("/v1/contacts/+968 9123 4567", headers=key).json()
    assert contact["window_open"] and contact["owned_by_you"] and contact["name"] == "Aisha"


def test_incoming_messages_reach_the_right_app_signed(env):
    client, services, meta, inbox = env
    qms = _new_app(client, "qms", "queue")
    studio = _new_app(client, "studio", "", default=True)
    _post_inbound(client, "Queue Nizwa please", "wamid.a")
    _post_inbound(client, "Queue Nizwa please", "wamid.a")                         # Meta's repeat: ignored
    _post_inbound(client, "how long is the wait?", "wamid.b")                       # no keyword: the owner (qms)
    _post_inbound(client, "hello", "wamid.c", )
    import asyncio
    asyncio.run(services.forwarder.run_due())
    urls = [str(r.url) for r in inbox.got]
    assert urls == ["http://qms.test/whatsapp"] * 3
    first = inbox.got[0]
    assert verify_event(qms["signing_secret"], first.headers["x-fits-timestamp"], first.content, first.headers["x-fits-signature"])
    assert not verify_event(studio["signing_secret"], first.headers["x-fits-timestamp"], first.content, first.headers["x-fits-signature"])
    data = json.loads(first.content)
    assert data["event"] == "message.received" and data["text"] == "Queue Nizwa please" and data["contact"]["name"] == "Aisha"
    assert meta.read == ["wamid.a", "wamid.b", "wamid.c"]                            # blue ticks while the app answers


def test_the_default_app_gets_what_nobody_owns(env):
    client, services, meta, inbox = env
    _new_app(client, "qms", "queue")
    _new_app(client, "studio", "", default=True)
    _post_inbound(client, "Hi, is the restaurant open?")
    import asyncio
    asyncio.run(services.forwarder.run_due())
    assert [str(r.url) for r in inbox.got] == ["http://studio.test/whatsapp"]


def test_stop_and_start(env):
    client, services, meta, _ = env
    key = {"x-api-key": _new_app(client)["api_key"]}
    _post_inbound(client, "STOP", "wamid.s1")
    assert "no longer receive" in meta.sent[-1][2]
    services.db.engine.dispose()
    # the window is open (they just wrote), so a reply would still go; a day later only templates, refused:
    from app.models import Contact
    with services.db.session() as s:
        s.get(Contact, "96891234567").last_in_ms = 1
    tpl = {"name": "queue_called", "language": "en", "params": ["A-1", "2"]}
    r = client.post("/v1/messages", json={"to": "91234567", "template": tpl}, headers=key)
    assert r.status_code == 409 and r.json()["detail"]["code"] == "opted_out"
    _post_inbound(client, "ابدأ", "wamid.s2")
    assert "أهلًا" in meta.sent[-1][2]
    assert client.post("/v1/messages", json={"to": "91234567", "template": tpl}, headers=key).status_code == 201


def test_delivery_statuses_go_back_to_the_sending_app(env):
    client, services, meta, inbox = env
    key = {"x-api-key": _new_app(client)["api_key"]}
    tpl = {"name": "queue_called", "language": "en", "params": ["A-1", "2"]}
    sent = client.post("/v1/messages", json={"to": "91234567", "template": tpl, "ref": "A-1"}, headers=key).json()
    payload = {"object": "whatsapp_business_account", "entry": [{"changes": [{"field": "messages", "value": {
        "statuses": [{"id": sent["message_id"], "status": "read", "timestamp": "2", "recipient_id": "96891234567"}]}}]}]}
    body = json.dumps(payload).encode()
    sig = "sha256=" + hmac.new(APP_SECRET.encode(), body, hashlib.sha256).hexdigest()
    client.post("/webhooks/meta", content=body, headers={"x-hub-signature-256": sig})
    import asyncio
    asyncio.run(services.forwarder.run_due())
    data = json.loads(inbox.got[-1].content)
    assert (data["event"], data["status"], data["ref"]) == ("message.status", "read", "A-1")
    assert client.get(f"/v1/messages/{sent['id']}", headers=key).json()["status"] == "read"


def test_a_down_app_is_retried_then_marked_failed_and_can_be_retried(env):
    client, services, meta, inbox = env
    _new_app(client, "qms", "queue")
    inbox.status = 500
    _post_inbound(client, "queue")
    import asyncio
    for _ in range(3):
        asyncio.run(services.forwarder.run_due())
        with services.db.session() as s:
            for d in s.query(Delivery):
                d.next_ms = 0                                                         # skip the back-off wait
    with services.db.session() as s:
        d = s.query(Delivery).one()
        assert (d.status, d.attempts, d.last_error) == ("failed", 3, "HTTP 500")
    inbox.status = 200
    assert client.post(f"/admin/api/deliveries/{d.id}/retry").status_code == 200
    asyncio.run(services.forwarder.run_due())
    assert client.get("/admin/api/deliveries").json()["deliveries"][0]["status"] == "delivered"
    assert backoff_ms(1) == 5000 and backoff_ms(2) == 20000 and backoff_ms(10) == 3_600_000


def test_meta_errors_are_kept_and_reported(env):
    client, services, meta, _ = env
    key = {"x-api-key": _new_app(client)["api_key"]}
    meta.fail = WhatsAppError("Recipient not on WhatsApp", code=131026, status=400)
    tpl = {"name": "queue_called", "language": "en", "params": ["A-1", "2"]}
    r = client.post("/v1/messages", json={"to": "91234567", "template": tpl}, headers=key)
    assert r.status_code == 502 and r.json()["detail"]["meta_code"] == 131026
    thread = client.get("/admin/api/conversations/96891234567").json()["messages"]
    assert thread[-1]["status"] == "failed" and "cannot receive" in thread[-1]["error"]


def test_the_dashboard_needs_a_sign_in(env):
    client, *_ = env
    client.post("/admin/api/logout")
    client.cookies.clear()
    for path in ("/admin/api/overview", "/admin/api/apps", "/admin/api/conversations", "/admin/api/deliveries"):
        assert client.get(path).status_code == 401
    for _ in range(5):
        assert client.post("/admin/api/login", json={"username": "admin", "password": "no"}).status_code == 401
    assert client.post("/admin/api/login", json={"username": "admin", "password": "admin-pass"}).status_code == 429


def test_overview_conversations_reply_and_audit(env):
    client, services, meta, _ = env
    _new_app(client, "qms", "queue")
    _post_inbound(client, "queue")
    overview = client.get("/admin/api/overview").json()
    assert overview["counts"]["in_24h"] == 1 and overview["connection"]["number"]["verified_name"] == "FITS"
    conv = client.get("/admin/api/conversations").json()["conversations"][0]
    assert conv["owner"] == "qms" and conv["unread"] == 1 and conv["window_open"]
    assert client.post("/admin/api/conversations/96891234567/reply", json={"text": "Hello from the team"}).status_code == 200
    assert client.get("/admin/api/conversations").json()["conversations"][0]["unread"] == 0
    actions = [a["action"] for a in client.get("/admin/api/audit").json()["entries"]]
    assert "manual_reply" in actions and "app_created" in actions


def test_health_and_webhook_subscription(env):
    client, *_ = env
    assert client.get("/health/ready").json()["database"] == "ok"
    ok = client.get("/webhooks/meta", params={"hub.mode": "subscribe", "hub.verify_token": "verify", "hub.challenge": "7"})
    assert ok.text == "7"
    assert client.post("/webhooks/meta", content=b"{}", headers={"x-hub-signature-256": "sha256=bad"}).status_code == 401
