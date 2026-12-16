"""Request plumbing shared by the routers: the app's services, API-key and dashboard auth."""

from __future__ import annotations

from fastapi import Depends, HTTPException, Request
from sqlalchemy import select

from ..models import ClientApp
from ..security import hash_key, read_session

SESSION_COOKIE = "fwa_session"


def services(request: Request):
    return request.app.state.services


def current_app(request: Request) -> ClientApp:
    """A client app, by its X-Api-Key header."""
    key = request.headers.get("x-api-key", "")
    if not key:
        raise HTTPException(401, "X-Api-Key header missing")
    svc = request.app.state.services
    with svc.db.session() as s:
        app = s.scalar(select(ClientApp).where(ClientApp.key_hash == hash_key(key)))
    if app is None or not app.active:
        raise HTTPException(401, "unknown or switched-off API key")
    return app


def admin_user(request: Request) -> str:
    svc = request.app.state.services
    user = read_session(svc.settings.SESSION_SECRET, request.cookies.get(SESSION_COOKIE))
    if not user:
        raise HTTPException(401, "sign in first")
    return user


AppDep = Depends(current_app)
AdminDep = Depends(admin_user)
