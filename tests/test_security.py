"""Attacks on the WhatsApp service: sign-in, webhooks, app keys and isolation, headers, paths, size."""

from __future__ import annotations

from fastapi.testclient import TestClient

from app.security import make_session
from tests.test_service import _inbound, _new_app, _post_inbound, env  # noqa: F401  (fixture)


def test_dashboard_needs_sign_in(env):
    client, services, *_ = env
    anon = TestClient(client.app)
    for path in ("/admin/api/me", "/admin/api/overview", "/admin/api/conversations", "/admin/api/apps",
                 "/admin/api/deliveries", "/admin/api/audit"):
        assert anon.get(path).status_code == 401, path
    assert anon.post("/admin/api/apps", json={"name": "evil"}).status_code == 401
    forged = make_session("wrong-secret" * 4, "admin", 1)
    assert anon.get("/admin/api/apps", cookies={"fwa_session": forged}).status_code == 401


def test_sign_in_is_limited(env):
    client, *_ = env
    anon = TestClient(client.app)
    for _ in range(5):
        assert anon.post("/admin/api/login", json={"username": "admin", "password": "guess"}).status_code == 401
    assert anon.post("/admin/api/login", json={"username": "admin", "password": "admin-pass"}).status_code == 429


def test_webhook_needs_metas_signature(env):
    client, services, meta, inbox = env
    body, headers = _inbound("queue")
    assert client.post("/webhooks/meta", content=body).status_code in (401, 403)
    assert client.post("/webhooks/meta", content=body, headers={**headers, "x-hub-signature-256": "sha256=" + "0" * 64}).status_code in (401, 403)
    assert client.post("/webhooks/meta", content=body + b" ", headers=headers).status_code in (401, 403)   # body changed
    assert client.get("/webhooks/meta", params={"hub.mode": "subscribe", "hub.verify_token": "nope", "hub.challenge": "x"}).status_code == 403


def test_app_keys_and_isolation(env):
    client, services, meta, inbox = env
    a, b = _new_app(client, "qms", "queue"), _new_app(client, "crm", "complaint")
    anon = TestClient(client.app)
    assert anon.get("/v1/me").status_code == 401
    assert anon.get("/v1/me", headers={"x-api-key": "wrong"}).status_code == 401
    _post_inbound(client, "queue")                                     # the customer now has an open window
    r = anon.post("/v1/messages", json={"to": "96891234567", "text": "hi"}, headers={"x-api-key": a["api_key"]})
    assert r.status_code == 201, r.text
    mid = r.json()["id"]
    assert anon.get(f"/v1/messages/{mid}", headers={"x-api-key": a["api_key"]}).status_code == 200
    assert anon.get(f"/v1/messages/{mid}", headers={"x-api-key": b["api_key"]}).status_code == 404   # not crm's message
    # A rotated key stops working; a switched-off app is refused.
    old = a["api_key"]
    app_id = next(x["id"] for x in client.get("/admin/api/apps").json()["apps"] if x["name"] == "qms")
    assert client.post(f"/admin/api/apps/{app_id}/rotate", json={}).status_code == 200
    assert anon.get("/v1/me", headers={"x-api-key": old}).status_code == 401


def test_bad_input_is_refused(env):
    client, *_ = env
    assert client.post("/admin/api/apps", json={"name": "Evil App!"}).status_code == 400
    assert client.post("/admin/api/apps", json={"name": "evil", "callback_url": "javascript:alert(1)"}).status_code == 400
    assert client.post("/admin/api/apps", json={"name": "evil2", "callback_url": "file:///etc/passwd"}).status_code == 400
    assert client.get("/admin/api/conversations", params={"q": "' OR 1=1 --"}).status_code == 200


def test_headers_paths_and_size(env):
    client, *_ = env
    r = client.get("/health")
    assert r.headers["x-frame-options"] == "DENY" and r.headers["x-content-type-options"] == "nosniff"
    assert "frame-ancestors 'none'" in r.headers["content-security-policy"]
    for path in ("/../app/config.py", "/..%2f..%2fapp%2fconfig.py", "/%2e%2e/app/config.py", "/.env"):
        assert "ADMIN_PASSWORD" not in client.get(path).text, path
    r = client.get("/v1/nothing")
    assert r.status_code == 404 and "<html" not in r.text.lower()
    big = b"{" + b" " * 1_100_000 + b"}"
    assert client.post("/webhooks/meta", content=big, headers={"content-type": "application/json"}).status_code == 413
    assert client.post("/webhooks/meta", content=b"{}", headers={"content-length": "abc"}).status_code in (400, 413)
