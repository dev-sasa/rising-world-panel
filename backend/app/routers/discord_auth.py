"""Anmeldung und Kontoverknüpfung über Discord (OAuth2).

Sicherheitsmodell: Discord ist nur ein weiterer Anmeldeweg für BESTEHENDE Panel-Konten. Es werden nie automatisch
Konten oder Rechte vergeben – ein Discord-Konto muss zuvor in „Konto“ mit einem Panel-Konto verknüpft werden.
"""
from __future__ import annotations

import asyncio
import hmac
import time

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse

from .. import auth_service
from ..context import Context
from ..deps import COOKIE, CurrentUser, current_user, get_ctx, log
from ..security import new_token, sha256_hex
from ..services import discord

router = APIRouter(prefix="/api/auth")
STATE_COOKIE = "rwp_oauth"
STATE_TTL = 600


def enabled(ctx: Context) -> bool:
    return bool(ctx.env.discord_client_id and ctx.env.discord_client_secret)


def _redirect_uri(ctx: Context, request: Request) -> str:
    base = ctx.env.public_url or str(request.base_url).rstrip("/")
    return f"{base}/api/auth/discord/callback"


@router.get("/config")
def public_config(ctx: Context = Depends(get_ctx)):
    return {"discord": enabled(ctx)}


def _start(ctx: Context, request: Request, mode: str, user_id: int | None):
    if not enabled(ctx):
        return JSONResponse({"detail": "Discord-Anmeldung ist nicht konfiguriert."}, status_code=404)
    now = time.time()
    ctx.db.execute("DELETE FROM oauth_states WHERE created_at < ?", (now - STATE_TTL,))
    state = new_token()
    ctx.db.execute("INSERT INTO oauth_states(state_hash,mode,user_id,created_at) VALUES(?,?,?,?)", (sha256_hex(state), mode, user_id, now))
    resp = RedirectResponse(discord.authorize_url(ctx.env.discord_client_id, _redirect_uri(ctx, request), state), status_code=302)
    # SameSite=Lax: Der Rücksprung von discord.com ist eine Cross-Site-Navigation, Strict-Cookies würden nicht mitgesendet.
    resp.set_cookie(STATE_COOKIE, state, httponly=True, samesite="lax", secure=ctx.env.cookie_secure, max_age=STATE_TTL, path="/api/auth/discord")
    return resp


@router.get("/discord/login")
def discord_login(request: Request, ctx: Context = Depends(get_ctx)):
    return _start(ctx, request, "login", None)


@router.get("/discord/link")
def discord_link(request: Request, user: CurrentUser = Depends(current_user), ctx: Context = Depends(get_ctx)):
    return _start(ctx, request, "link", user.id)


def _finish(ctx: Context, code: str, session: tuple[str, str] | None = None, target: str = "/") -> HTMLResponse:
    """Antwort als 200-Seite mit Meta-Refresh statt 302: Nach einem Cross-Site-Redirect würden SameSite=Strict-Cookies
    sonst nicht gesendet, und die Seite würde nach dem Login wieder die Anmeldemaske zeigen."""
    url = f"{target}?discord={code}" + ("#account" if code == "linked" else "")
    html = (f'<!doctype html><html><head><meta charset="utf-8"><meta http-equiv="refresh" content="0;url={url}">'
            f'<title>Weiterleitung …</title></head><body>Weiterleitung … <a href="{url}">weiter</a></body></html>')
    resp = HTMLResponse(html)
    resp.delete_cookie(STATE_COOKIE, path="/api/auth/discord")
    if session:
        resp.set_cookie(COOKIE, session[0], httponly=True, samesite="strict", secure=ctx.env.cookie_secure,
                        max_age=ctx.env.session_hours * 3600, path="/")
    resp.headers["Cache-Control"] = "no-store"
    return resp


@router.get("/discord/callback")
async def discord_callback(request: Request, code: str = "", state: str = "", error: str = "", ctx: Context = Depends(get_ctx)):
    ip = auth_service.client_ip(ctx, request)
    if not enabled(ctx):
        return _finish(ctx, "disabled_feature")
    cookie = request.cookies.get(STATE_COOKIE, "")
    row = ctx.db.one("SELECT * FROM oauth_states WHERE state_hash=?", (sha256_hex(state),)) if state else None
    if row:
        ctx.db.execute("DELETE FROM oauth_states WHERE state_hash=?", (row["state_hash"],))  # Einmalverwendung
    if not row or not cookie or not hmac.compare_digest(cookie, state) or time.time() - row["created_at"] > STATE_TTL:
        auth_service.audit(ctx, None, ip, "login.discord", detail="ungültiger state", ok=False)
        return _finish(ctx, "state")
    if error or not code:
        return _finish(ctx, "cancelled")
    try:
        info = await asyncio.to_thread(discord.fetch_user, ctx.env.discord_client_id, ctx.env.discord_client_secret, code, _redirect_uri(ctx, request))
    except discord.DiscordError as exc:
        auth_service.audit(ctx, None, ip, "login.discord", detail=str(exc), ok=False)
        return _finish(ctx, "failed")

    if row["mode"] == "link":
        user = ctx.db.one("SELECT id, username FROM users WHERE id=?", (row["user_id"],))
        if not user:
            return _finish(ctx, "failed")
        other = ctx.db.one("SELECT id FROM users WHERE discord_id=? AND id<>?", (info["id"], user["id"]))
        if other:
            return _finish(ctx, "conflict", target="/")
        ctx.db.execute("UPDATE users SET discord_id=?, discord_name=? WHERE id=?", (info["id"], info["name"], user["id"]))
        await _store_avatar(ctx, user["id"], info)
        auth_service.audit(ctx, user["username"], ip, "discord.link", info["id"])
        return _finish(ctx, "linked")

    user = ctx.db.one("SELECT * FROM users WHERE discord_id=?", (info["id"],))
    if not user:
        auth_service.audit(ctx, None, ip, "login.discord", info["id"], "nicht verknüpft", ok=False)
        return _finish(ctx, "unlinked")
    if user["disabled"]:
        auth_service.audit(ctx, user["username"], ip, "login.discord", info["id"], "Konto gesperrt", ok=False)
        return _finish(ctx, "disabled")
    ctx.db.execute("UPDATE users SET last_login=?, discord_name=? WHERE id=?", (time.time(), info["name"], user["id"]))
    await _store_avatar(ctx, user["id"], info)
    token, _csrf = auth_service.create_session(ctx, user["id"], ip, request.headers.get("user-agent", ""))
    auth_service.audit(ctx, user["username"], ip, "login.discord", info["id"])
    return _finish(ctx, "ok", session=(token, _csrf))


async def _store_avatar(ctx: Context, user_id: int, info: dict[str, str]) -> None:
    """Profilbild best effort lokal ablegen; ein Fehler darf die Anmeldung nie verhindern."""
    try:
        ok = await asyncio.to_thread(discord.sync_avatar, ctx, user_id, info["id"], info.get("avatar", ""))
    except OSError:
        ok = False
    ctx.db.execute("UPDATE users SET discord_avatar=? WHERE id=?", (info.get("avatar") if ok else None, user_id))


@router.post("/discord/unlink")
def discord_unlink(user: CurrentUser = Depends(current_user), ctx: Context = Depends(get_ctx)):
    ctx.db.execute("UPDATE users SET discord_id=NULL, discord_name=NULL, discord_avatar=NULL WHERE id=?", (user.id,))
    discord.remove_avatar(ctx, user.id)
    log(ctx, user, "discord.unlink")
    return {"ok": True}
