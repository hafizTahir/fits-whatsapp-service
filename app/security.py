"""API keys for client apps, signed sessions for the dashboard, signatures for forwarded events."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
import time

KEY_PREFIX = "fwa_"


def new_api_key() -> str:
    return KEY_PREFIX + secrets.token_urlsafe(32)


def hash_key(key: str) -> str:
    return hashlib.sha256(key.encode()).hexdigest()


def new_signing_secret() -> str:
    return "whsec_" + secrets.token_urlsafe(32)


def sign_event(secret: str, timestamp: int, body: bytes) -> str:
    """What client apps check: X-Fits-Signature = sha256=HMAC(secret, "<timestamp>.<body>")."""
    mac = hmac.new(secret.encode(), f"{timestamp}.".encode() + body, hashlib.sha256).hexdigest()
    return f"sha256={mac}"


def verify_event(secret: str, timestamp: str, body: bytes, signature: str, max_age_s: int = 300) -> bool:
    """For client apps (copy this function): checks the signature and refuses old replays."""
    try:
        ts = int(timestamp)
    except (TypeError, ValueError):
        return False
    if abs(time.time() - ts) > max_age_s:
        return False
    return hmac.compare_digest(sign_event(secret, ts, body), signature or "")


# --- dashboard sessions ----------------------------------------------------------------

def make_session(secret: str, user: str, hours: int) -> str:
    body = base64.urlsafe_b64encode(json.dumps({"u": user, "exp": int(time.time()) + hours * 3600}).encode()).decode()
    mac = hmac.new(secret.encode(), body.encode(), hashlib.sha256).hexdigest()
    return f"{body}.{mac}"


def read_session(secret: str, token: str | None) -> str | None:
    if not token or "." not in token or not secret:
        return None
    body, mac = token.rsplit(".", 1)
    if not hmac.compare_digest(hmac.new(secret.encode(), body.encode(), hashlib.sha256).hexdigest(), mac):
        return None
    try:
        data = json.loads(base64.urlsafe_b64decode(body.encode()))
    except ValueError:
        return None
    return data.get("u") if data.get("exp", 0) > time.time() else None


def password_ok(given: str, expected: str) -> bool:
    return bool(expected) and hmac.compare_digest(given.encode(), expected.encode())


class LoginLimiter:
    """5 failed sign-ins per address per 15 minutes."""

    def __init__(self, limit: int = 5, window_s: int = 900):
        self.limit, self.window = limit, window_s
        self._fails: dict[str, list[float]] = {}

    def blocked(self, address: str) -> bool:
        now = time.time()
        recent = [t for t in self._fails.get(address, []) if now - t < self.window]
        self._fails[address] = recent
        return len(recent) >= self.limit

    def failed(self, address: str) -> None:
        self._fails.setdefault(address, []).append(time.time())
        if len(self._fails) > 10_000:
            self._fails.clear()
