"""Anmeldung, Benutzerverwaltung, Zwei-Faktor, Audit-Log."""
from __future__ import annotations

import time

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from .. import auth_service
from ..context import Context
from ..deps import COOKIE, CurrentUser, check_origin, current_user, get_ctx, log, require
from ..security import new_totp_secret, totp_uri, verify_password, verify_totp
from ..services import discord
from ..version import __version__

router = APIRouter(prefix="/api")


class LoginBody(BaseModel):
    username: str = Field(max_length=64)
    password: str = Field(max_length=256)
    totp: str | None = Field(default=None, max_length=10)


@router.post("/auth/login", dependencies=[Depends(check_origin)])
def login(body: LoginBody, request: Request, response: Response, ctx: Context = Depends(get_ctx)):
    user = auth_service.authenticate(ctx, request, body.username.strip(), body.password, body.totp)
    token, csrf = auth_service.create_session(ctx, user["id"], auth_service.client_ip(ctx, request), request.headers.get("user-agent", ""))
    response.set_cookie(COOKIE, token, httponly=True, samesite="strict", secure=ctx.env.cookie_secure,
                        max_age=ctx.env.session_hours * 3600, path="/")
    return {"username": user["username"], "role": user["role"], "csrf": csrf, "totp_enabled": bool(user["totp_enabled"]),
            **_discord_profile(ctx, user["id"]), "version": __version__,
            "discord_available": bool(ctx.env.discord_client_id and ctx.env.discord_client_secret)}


@router.post("/auth/logout")
def logout(request: Request, response: Response, user: CurrentUser = Depends(current_user), ctx: Context = Depends(get_ctx)):
    auth_service.destroy_session(ctx, request.cookies.get(COOKIE))
    response.delete_cookie(COOKIE, path="/")
    log(ctx, user, "logout")
    return {"ok": True}


def _discord_profile(ctx: Context, user_id: int) -> dict[str, str | None]:
    row = ctx.db.one("SELECT discord_name, discord_avatar FROM users WHERE id=?", (user_id,)) or {}
    has_file = bool(row.get("discord_avatar")) and discord.avatar_path(ctx, user_id).is_file()
    return {"discord_name": row.get("discord_name"), "avatar": row.get("discord_avatar") if has_file else None}


@router.get("/auth/avatar")
def my_avatar(user: CurrentUser = Depends(current_user), ctx: Context = Depends(get_ctx)):
    path = discord.avatar_path(ctx, user.id)
    if not path.is_file():
        raise HTTPException(404, "Kein Profilbild vorhanden.")
    return FileResponse(path, media_type="image/png", headers={"Cache-Control": "private, max-age=3600"})


@router.get("/auth/me")
def me(user: CurrentUser = Depends(current_user), ctx: Context = Depends(get_ctx)):
    return {"username": user.username, "role": user.role, "csrf": user.csrf, "totp_enabled": user.totp_enabled,
            **_discord_profile(ctx, user.id), "version": __version__, "discord_available": bool(ctx.env.discord_client_id and ctx.env.discord_client_secret)}


class PasswordBody(BaseModel):
    current_password: str = Field(max_length=256)
    new_password: str = Field(max_length=256)


@router.post("/auth/password")
def change_password(body: PasswordBody, response: Response, user: CurrentUser = Depends(current_user), ctx: Context = Depends(get_ctx)):
    row = ctx.db.one("SELECT password_hash FROM users WHERE id=?", (user.id,))
    if not row or not verify_password(row["password_hash"], body.current_password):
        log(ctx, user, "password.change", ok=False)
        raise HTTPException(403, "Aktuelles Passwort falsch.")
    try:
        auth_service.set_password(ctx, user.id, body.new_password)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    response.delete_cookie(COOKIE, path="/")  # alle Sitzungen wurden beendet
    log(ctx, user, "password.change")
    return {"ok": True, "relogin": True}


@router.post("/auth/2fa/setup")
def totp_setup(user: CurrentUser = Depends(current_user), ctx: Context = Depends(get_ctx)):
    secret = new_totp_secret()
    ctx.db.execute("UPDATE users SET totp_secret=?, totp_enabled=0 WHERE id=?", (secret, user.id))
    return {"secret": secret, "uri": totp_uri(secret, user.username)}


class CodeBody(BaseModel):
    code: str = Field(max_length=10)
    password: str | None = Field(default=None, max_length=256)


@router.post("/auth/2fa/enable")
def totp_enable(body: CodeBody, user: CurrentUser = Depends(current_user), ctx: Context = Depends(get_ctx)):
    row = ctx.db.one("SELECT totp_secret FROM users WHERE id=?", (user.id,))
    if not row or not row["totp_secret"] or not verify_totp(row["totp_secret"], body.code):
        raise HTTPException(400, "Code ungültig.")
    ctx.db.execute("UPDATE users SET totp_enabled=1 WHERE id=?", (user.id,))
    log(ctx, user, "2fa.enable")
    return {"ok": True}


@router.post("/auth/2fa/disable")
def totp_disable(body: CodeBody, user: CurrentUser = Depends(current_user), ctx: Context = Depends(get_ctx)):
    row = ctx.db.one("SELECT password_hash, totp_secret FROM users WHERE id=?", (user.id,))
    if not row or not body.password or not verify_password(row["password_hash"], body.password) or not verify_totp(row["totp_secret"] or "A", body.code):
        raise HTTPException(403, "Passwort oder Code falsch.")
    ctx.db.execute("UPDATE users SET totp_enabled=0, totp_secret=NULL WHERE id=?", (user.id,))
    log(ctx, user, "2fa.disable")
    return {"ok": True}


# --- Benutzerverwaltung (nur Besitzer) -------------------------------------------------
class NewUser(BaseModel):
    username: str = Field(max_length=32)
    password: str = Field(max_length=256)
    role: str


class UserPatch(BaseModel):
    role: str | None = None
    disabled: bool | None = None
    password: str | None = Field(default=None, max_length=256)
    reset_2fa: bool = False
    unlink_discord: bool = False


def _public(u: dict) -> dict:
    return {"id": u["id"], "username": u["username"], "role": u["role"], "disabled": bool(u["disabled"]),
            "totp_enabled": bool(u["totp_enabled"]), "discord_name": u.get("discord_name"), "created_at": u["created_at"], "last_login": u["last_login"]}


@router.get("/users")
def users_list(user: CurrentUser = Depends(require("owner")), ctx: Context = Depends(get_ctx)):
    return [_public(u) for u in ctx.db.query("SELECT * FROM users ORDER BY username")]


@router.post("/users")
def users_create(body: NewUser, user: CurrentUser = Depends(require("owner")), ctx: Context = Depends(get_ctx)):
    try:
        uid = auth_service.create_user(ctx, body.username, body.password, body.role)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    log(ctx, user, "user.create", body.username, f"role={body.role}")
    return {"id": uid}


def _owners_left(ctx: Context, excluding: int) -> int:
    return ctx.db.one("SELECT COUNT(*) AS n FROM users WHERE role='owner' AND disabled=0 AND id<>?", (excluding,))["n"]


@router.patch("/users/{uid}")
def users_patch(uid: int, body: UserPatch, user: CurrentUser = Depends(require("owner")), ctx: Context = Depends(get_ctx)):
    target = ctx.db.one("SELECT * FROM users WHERE id=?", (uid,))
    if not target:
        raise HTTPException(404, "Benutzer nicht gefunden.")
    demoting = (body.role and body.role != "owner" and target["role"] == "owner") or body.disabled
    if demoting and target["role"] == "owner" and _owners_left(ctx, uid) == 0:
        raise HTTPException(409, "Der letzte aktive Besitzer kann nicht herabgestuft oder deaktiviert werden.")
    if body.role:
        if body.role not in auth_service.RANK:
            raise HTTPException(400, "Unbekannte Rolle.")
        ctx.db.execute("UPDATE users SET role=? WHERE id=?", (body.role, uid))
    if body.disabled is not None:
        ctx.db.execute("UPDATE users SET disabled=? WHERE id=?", (1 if body.disabled else 0, uid))
        if body.disabled:
            ctx.db.execute("DELETE FROM sessions WHERE user_id=?", (uid,))
    if body.password:
        try:
            auth_service.set_password(ctx, uid, body.password)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
    if body.unlink_discord:
        ctx.db.execute("UPDATE users SET discord_id=NULL, discord_name=NULL, discord_avatar=NULL WHERE id=?", (uid,))
        discord.remove_avatar(ctx, uid)
    if body.reset_2fa:
        ctx.db.execute("UPDATE users SET totp_enabled=0, totp_secret=NULL WHERE id=?", (uid,))
    if body.role:
        ctx.db.execute("DELETE FROM sessions WHERE user_id=?", (uid,))
    log(ctx, user, "user.update", target["username"], body.model_dump_json(exclude={"password"}))
    return {"ok": True}


@router.delete("/users/{uid}")
def users_delete(uid: int, user: CurrentUser = Depends(require("owner")), ctx: Context = Depends(get_ctx)):
    target = ctx.db.one("SELECT * FROM users WHERE id=?", (uid,))
    if not target:
        raise HTTPException(404, "Benutzer nicht gefunden.")
    if uid == user.id:
        raise HTTPException(409, "Du kannst dich nicht selbst löschen.")
    if target["role"] == "owner" and _owners_left(ctx, uid) == 0:
        raise HTTPException(409, "Der letzte Besitzer kann nicht gelöscht werden.")
    ctx.db.execute("DELETE FROM users WHERE id=?", (uid,))
    log(ctx, user, "user.delete", target["username"])
    return {"ok": True}


@router.get("/audit")
def audit_list(limit: int = 200, offset: int = 0, user: CurrentUser = Depends(require("admin")), ctx: Context = Depends(get_ctx)):
    limit = max(1, min(limit, 1000))
    rows = ctx.db.query("SELECT * FROM audit ORDER BY id DESC LIMIT ? OFFSET ?", (limit, max(0, offset)))
    return {"items": rows, "now": time.time()}
