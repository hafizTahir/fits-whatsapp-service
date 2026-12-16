"""Sending through the WhatsApp Cloud API (Graph API, `/{phone-number-id}/messages`)."""

from __future__ import annotations

import asyncio
import logging
import re
import time

import httpx

from .config import WhatsAppConfig
from .errors import WhatsAppError
from .models import SendResult, TemplateSpec
from .phones import is_bsuid, mask, normalize

logger = logging.getLogger("whatsapp")

#: Meta's limits for one template parameter: no new lines or tabs, at most 4 spaces in a row.
_SPACES = re.compile(r" {4,}")
MAX_PARAM = 1000
MAX_TEXT = 4096


def clean_param(value: object) -> str:
    """A template parameter Meta accepts: one line, trimmed, never empty."""
    text = " ".join(str(value if value is not None else "").replace("\t", " ").splitlines())
    text = _SPACES.sub("   ", text).strip()
    return (text[:MAX_PARAM - 1] + "…") if len(text) > MAX_PARAM else (text or "-")


class WhatsAppClient:
    #: Attempts for a send that failed for a passing reason (rate limit, Meta's server error).
    ATTEMPTS = 3

    def __init__(self, config: WhatsAppConfig, http: httpx.AsyncClient | None = None):
        self.config = config
        self._http = http or httpx.AsyncClient(
            base_url=f"{config.api_base.rstrip('/')}/{config.graph_version}",
            headers={"Authorization": f"Bearer {config.access_token}"}, timeout=config.timeout_seconds)

    async def close(self) -> None:
        await self._http.aclose()

    # --- messages --------------------------------------------------------------------

    def recipient(self, to: str) -> tuple[str, dict]:
        """(normalized id, the JSON field that addresses it): BSUIDs go in `recipient`, numbers in `to`."""
        target = normalize(to, self.config.default_country_code)
        if not target:
            raise WhatsAppError(f"not a phone number or WhatsApp user ID: {mask(to)}")
        return target, ({"recipient": target} if is_bsuid(target) else {"to": target})

    async def send_text(self, to: str, body: str, preview_url: bool = False, reply_to: str = "") -> SendResult:
        """A free-form message. Only allowed within 24 hours of the user's last message."""
        target, address = self.recipient(to)
        text = (body or "").strip()[:MAX_TEXT]
        if not text:
            raise WhatsAppError("nothing to send")
        payload = {"messaging_product": "whatsapp", "recipient_type": "individual", **address,
                   "type": "text", "text": {"body": text, "preview_url": preview_url}}
        if reply_to:
            payload["context"] = {"message_id": reply_to}
        return await self._send(payload, target, "text")

    async def send_template(self, to: str, name: str, language: str, body: list[object] | None = None,
                            button_url: str = "") -> SendResult:
        """An approved template: `body` fills {{1}}, {{2}}... in order; `button_url` fills a
        dynamic URL button's {{1}}, if the template has one."""
        target, address = self.recipient(to)
        components: list[dict] = []
        if body:
            components.append({"type": "body", "parameters": [{"type": "text", "text": clean_param(v)} for v in body]})
        if button_url:
            components.append({"type": "button", "sub_type": "url", "index": "0",
                               "parameters": [{"type": "text", "text": clean_param(button_url)}]})
        payload = {"messaging_product": "whatsapp", "recipient_type": "individual", **address, "type": "template",
                   "template": {"name": name, "language": {"code": language},
                                **({"components": components} if components else {})}}
        return await self._send(payload, target, f"template:{name}")

    async def mark_read(self, message_id: str, typing: bool = True) -> None:
        """Blue ticks on their message, and "typing..." while the reply is written (up to 25 s
        or until we reply). Best effort: a failure here never stops the reply."""
        payload = {"messaging_product": "whatsapp", "status": "read", "message_id": message_id}
        if typing:
            payload["typing_indicator"] = {"type": "text"}
        try:
            await self._request("POST", f"/{self.config.phone_number_id}/messages", payload, attempts=1)
        except WhatsAppError as exc:
            logger.info("could not mark a message as read", extra={"event": {"error": str(exc)[:200]}})

    # --- account ---------------------------------------------------------------------

    async def phone_number_info(self) -> dict:
        """The number as Meta sees it: display number, approved name, quality rating."""
        return await self._request("GET", f"/{self.config.phone_number_id}", params={
            "fields": "display_phone_number,verified_name,quality_rating,name_status"})

    async def list_templates(self) -> list[dict]:
        if not self.config.business_account_id:
            raise WhatsAppError("WHATSAPP_BUSINESS_ACCOUNT_ID is not set")
        data = await self._request("GET", f"/{self.config.business_account_id}/message_templates",
                                   params={"fields": "name,language,status,category,rejected_reason", "limit": "200"})
        return list(data.get("data") or [])

    async def create_template(self, spec: TemplateSpec) -> dict:
        if not self.config.business_account_id:
            raise WhatsAppError("WHATSAPP_BUSINESS_ACCOUNT_ID is not set")
        return await self._request("POST", f"/{self.config.business_account_id}/message_templates",
                                   spec.payload(), attempts=1)

    # --- plumbing ---------------------------------------------------------------------

    async def _send(self, payload: dict, target: str, kind: str) -> SendResult:
        if not self.config.can_send:
            raise WhatsAppError("WhatsApp is not set up (WHATSAPP_ACCESS_TOKEN, WHATSAPP_PHONE_NUMBER_ID)")
        started = time.monotonic()
        try:
            data = await self._request("POST", f"/{self.config.phone_number_id}/messages", payload)
        except WhatsAppError as exc:
            logger.warning("whatsapp send failed", extra={"event": {
                "to": mask(target), "kind": kind, "code": exc.code, "error": str(exc)[:300]}})
            raise
        message_id = str(((data.get("messages") or [{}])[0]).get("id") or "")
        logger.info("whatsapp sent", extra={"event": {
            "to": mask(target), "kind": kind, "message_id": message_id, "ms": int((time.monotonic() - started) * 1000)}})
        return SendResult(message_id, target, kind)

    async def _request(self, method: str, path: str, payload: dict | None = None,
                       params: dict | None = None, attempts: int | None = None) -> dict:
        tries = attempts or self.ATTEMPTS
        for attempt in range(1, tries + 1):
            try:
                response = await self._http.request(method, path, json=payload, params=params)
            except httpx.HTTPError as exc:
                error = WhatsAppError(f"could not reach Meta: {type(exc).__name__}", status=503)
            else:
                if response.status_code < 400:
                    try:
                        return response.json()
                    except ValueError:
                        return {}
                error = _error_from(response)
            if attempt == tries or not error.retryable:
                raise error
            wait = _retry_after(error, attempt)
            logger.info("whatsapp: retrying", extra={"event": {"attempt": attempt, "code": error.code, "wait_s": wait}})
            await asyncio.sleep(wait)
        raise AssertionError("unreachable")


def _error_from(response: httpx.Response) -> WhatsAppError:
    try:
        body = response.json().get("error") or {}
    except ValueError:
        body = {}
    details = str((body.get("error_data") or {}).get("details") or "")
    message = str(body.get("message") or f"HTTP {response.status_code}")
    error = WhatsAppError(message, code=body.get("code"), status=response.status_code, details=details)
    error.retry_after = response.headers.get("retry-after")  # type: ignore[attr-defined]
    return error


def _retry_after(error: WhatsAppError, attempt: int) -> float:
    header = getattr(error, "retry_after", None)
    try:
        return min(10.0, float(header)) if header else 0.5 * 3 ** (attempt - 1)
    except ValueError:
        return 0.5 * 3 ** (attempt - 1)
