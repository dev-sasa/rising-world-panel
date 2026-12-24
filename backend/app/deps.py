"""FastAPI-Abhängigkeiten: Kontext, Sitzung, CSRF, Rollenprüfung."""
from __future__ import annotations

import hmac
from dataclasses import dataclass
from typing import Callable
from urllib.parse import urlparse

from fastapi import Depends, HTTPException, Request, WebSocket

from . import auth_service
from .auth_service import RANK
from .context import Context

COOKIE = "rwp_session"
SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}


@dataclass
class CurrentUser:
    id: int
    username: str
    role: str
    csrf: str
    ip: str
    totp_enabled: bool


def get_ctx(request: Request) -> Context:
    return request.app.state.ctx


def origin_ok(ctx: Context, origin: str | None, host: str | None) -> bool:
    if not origin:
        return True  # Nicht-Browser-Clients; Cookies mit SameSite=Strict schützen Browser zusätzlich
    if origin.rstrip("/") in ctx.env.allowed_origins:
        return True
    return bool(host) and urlparse(origin).netloc.lower() == (host or "").lower()


def check_origin(request: Request, ctx: Context = Depends(get_ctx)) -> None:
    if request.method not in SAFE_METHODS and not origin_ok(ctx, request.headers.get("origin"), request.headers.get("host")):
        raise HTTPException(403, "Ungültiger Origin.")


def current_user(request: Request, ctx: Context = Depends(get_ctx)) -> CurrentUser:
    row = auth_service.lookup_session(ctx, request.cookies.get(COOKIE))
    if not row:
        raise HTTPException(401, "Nicht angemeldet.")
    if request.method not in SAFE_METHODS:
        if not origin_ok(ctx, request.headers.get("origin"), request.headers.get("host")):
            raise HTTPException(403, "Ungültiger Origin.")
        sent = request.headers.get("x-csrf-token", "")
        if not hmac.compare_digest(sent, row["csrf"]):
            raise HTTPException(403, "CSRF-Prüfung fehlgeschlagen.")
    return CurrentUser(row["uid"], row["username"], row["role"], row["csrf"], auth_service.client_ip(ctx, request), bool(row["totp_enabled"]))


def require(min_role: str) -> Callable[..., CurrentUser]:
    def dep(user: CurrentUser = Depends(current_user)) -> CurrentUser:
        if RANK[user.role] < RANK[min_role]:
            raise HTTPException(403, "Keine Berechtigung für diese Aktion.")
        return user

    return dep


def ws_user(ws: WebSocket, min_role: str = "observer") -> CurrentUser | None:
    """Authentifiziert einen WebSocket über das Sitzungs-Cookie und prüft den Origin."""
    ctx: Context = ws.app.state.ctx
    if not origin_ok(ctx, ws.headers.get("origin"), ws.headers.get("host")):
        return None
    row = auth_service.lookup_session(ctx, ws.cookies.get(COOKIE))
    if not row or RANK[row["role"]] < RANK[min_role]:
        return None
    return CurrentUser(row["uid"], row["username"], row["role"], row["csrf"], ws.client.host if ws.client else "", bool(row["totp_enabled"]))


def log(ctx: Context, user: CurrentUser, action: str, target: str = "", detail: str = "", ok: bool = True) -> None:
    auth_service.audit(ctx, user.username, user.ip, action, target, detail, ok)
