"""The FITS WhatsApp service: one WhatsApp number, many FITS modules.

    uvicorn app.main:app --port 8095

Routes
    /webhooks/meta     Meta's webhook (subscribe check + signed events)
    /v1/...            the API for client apps (X-Api-Key)        -> docs/api.md
    /admin/api/...     the dashboard's API (signed session cookie)
    /health, /health/ready
    /                  the dashboard (web/dist, built with npm run build)
"""

from __future__ import annotations

import logging
import secrets
import time
import uuid
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from sqlalchemy import text

from . import __version__
from .api import admin, v1
from .config import Settings, get_settings
from .db import Database
from .logging_config import request_id, setup_logging
from .meta import WhatsAppClient, WhatsAppConfig, webhook_router
from .security import LoginLimiter
from .services.delivery import Forwarder
from .services.messenger import Messenger

logger = logging.getLogger("wa.main")
WEB = Path(__file__).resolve().parent.parent / "web" / "dist"
# The dashboard is all our own files: scripts only from here; inline styles for small UI bits.
CSP = ("default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
       "font-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'; object-src 'none'")
API_PREFIXES = ("v1/", "admin/", "webhooks/", "health")
MAX_BODY = 1_000_000                       # bytes; Meta's webhooks and our API calls are far smaller



def _too_big(length: str | None) -> bool:
    try:
        return int(length or 0) > MAX_BODY
    except ValueError:
        return True

class Services:
    """Everything a request needs, built once at start-up."""

    def __init__(self, settings: Settings, client: WhatsAppClient | None = None, forwarder: Forwarder | None = None):
        self.settings = settings
        if not settings.SESSION_SECRET:
            if settings.production:
                raise RuntimeError("SESSION_SECRET must be set in production (32+ random characters)")
            settings.SESSION_SECRET = secrets.token_urlsafe(32)     # dev: sessions end at restart
        if settings.production and len(settings.ADMIN_PASSWORD) < 12:
            raise RuntimeError("ADMIN_PASSWORD must be at least 12 characters in production")
        self.meta_config = WhatsAppConfig(
            access_token=settings.WHATSAPP_ACCESS_TOKEN, phone_number_id=settings.WHATSAPP_PHONE_NUMBER_ID,
            business_account_id=settings.WHATSAPP_BUSINESS_ACCOUNT_ID, app_secret=settings.WHATSAPP_APP_SECRET,
            verify_token=settings.WHATSAPP_VERIFY_TOKEN, graph_version=settings.WHATSAPP_GRAPH_VERSION, api_base=settings.WHATSAPP_API_BASE,
            default_country_code=settings.WHATSAPP_DEFAULT_COUNTRY_CODE)
        self.db = Database(settings.DATABASE_URL)
        self.db.create_all()
        self.client = client or WhatsAppClient(self.meta_config)
        self.messenger = Messenger(self.db, self.client, settings.OWNER_HOURS, settings.WHATSAPP_DEFAULT_COUNTRY_CODE)
        self.login_limiter = LoginLimiter()
        self.forwarder = forwarder or Forwarder(self.db, settings.DELIVERY_ATTEMPTS, settings.DELIVERY_TIMEOUT_SECONDS)


class _Handler:
    """Meta's events go to the messenger; new deliveries wake the forwarder."""

    def __init__(self, services: Services):
        self.s = services

    async def on_message(self, message) -> None:
        await self.s.messenger.on_message(message)
        self.s.forwarder.wake()

    async def on_status(self, status) -> None:
        await self.s.messenger.on_status(status)
        self.s.forwarder.wake()


def create_app(settings: Settings | None = None, services: Services | None = None, run_forwarder: bool = True) -> FastAPI:
    settings = settings or get_settings()
    setup_logging(settings.LOG_LEVEL, settings.LOG_FORMAT)
    svc = services or Services(settings)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        if run_forwarder:
            svc.forwarder.start()
        logger.info("WhatsApp service started", extra={"event": {
            "version": __version__, "env": settings.APP_ENV, "sending": svc.meta_config.can_send,
            "receiving": svc.meta_config.can_receive, "missing": ",".join(svc.meta_config.missing())}})
        yield
        if run_forwarder:
            await svc.forwarder.stop()

    app = FastAPI(title="FITS WhatsApp service", version=__version__, lifespan=lifespan,
                  docs_url=None if settings.production else "/docs", redoc_url=None)
    app.state.services = svc
    if settings.CORS_ORIGINS:
        app.add_middleware(CORSMiddleware, allow_origins=[o.strip() for o in settings.CORS_ORIGINS.split(",")],
                           allow_credentials=True, allow_methods=["*"], allow_headers=["*"])

    @app.middleware("http")
    async def request_context(request: Request, call_next):
        rid = request.headers.get("x-request-id", "")
        rid = rid if rid.replace("-", "").isalnum() and len(rid) <= 64 else uuid.uuid4().hex[:12]
        token = request_id.set(rid)
        started = time.monotonic()
        if _too_big(request.headers.get("content-length")):
            request_id.reset(token)
            return JSONResponse({"detail": "request too large"}, status_code=413)
        try:
            response = await call_next(request)
        except Exception:
            logger.exception("request failed", extra={"event": {"path": request.url.path}})
            response = JSONResponse({"detail": "internal error", "request_id": rid}, status_code=500)
        response.headers["x-request-id"] = rid
        response.headers.setdefault("x-content-type-options", "nosniff")
        response.headers.setdefault("x-frame-options", "DENY")
        response.headers.setdefault("referrer-policy", "no-referrer")
        response.headers.setdefault("permissions-policy", "camera=(), microphone=(), geolocation=()")
        if not request.url.path.startswith(("/docs", "/openapi.json")):
            response.headers.setdefault("content-security-policy", CSP)
        if settings.production:
            response.headers.setdefault("strict-transport-security", "max-age=31536000; includeSubDomains")
        if request.url.path.startswith(("/v1", "/admin/api", "/webhooks")):
            logger.info("request", extra={"event": {"method": request.method, "path": request.url.path,
                                                    "status": response.status_code,
                                                    "ms": int((time.monotonic() - started) * 1000)}})
        request_id.reset(token)
        return response

    app.include_router(webhook_router(svc.meta_config, _Handler(svc), path="/webhooks/meta"))
    app.include_router(v1.router)
    app.include_router(admin.router)

    @app.get("/health", include_in_schema=False)
    def health():
        return {"status": "ok", "version": __version__}

    @app.get("/health/ready", include_in_schema=False)
    def ready():
        try:
            with svc.db.session() as s:
                s.execute(text("SELECT 1"))
            database = "ok"
        except Exception:  # noqa: BLE001
            database = "error"
        body = {"database": database, "sending": svc.meta_config.can_send, "receiving": svc.meta_config.can_receive}
        return JSONResponse(body, status_code=200 if database == "ok" else 503)

    if WEB.is_dir():
        @app.get("/{path:path}", include_in_schema=False)
        def dashboard(path: str):
            if path.startswith(API_PREFIXES):
                return JSONResponse({"detail": "Not Found"}, status_code=404)
            file = (WEB / path).resolve()
            if path and file.is_file() and WEB in file.parents:
                return FileResponse(file)
            return FileResponse(WEB / "index.html")

    return app


app = create_app() if __name__ != "__main__" and not __import__("os").environ.get("WA_NO_AUTO_APP") else None
