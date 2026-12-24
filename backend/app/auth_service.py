"""Benutzer, Sitzungen, Brute-Force-Schutz, Audit-Log."""
from __future__ import annotations

import time
from typing import Any

from fastapi import HTTPException, Request

from .context import Context
from .security import (
    DUMMY_HASH, check_password_policy, hash_password, new_token, sha256_hex, verify_password, verify_totp,
)

ROLES = ("observer", "moderator", "admin", "owner")
RANK = {r: i for i, r in enumerate(ROLES)}
MAX_FAILS = 5
LOCK_SECONDS = 15 * 60
SESSION_MAX_DAYS = 7


def client_ip(ctx: Context, request: Request) -> str:
    if ctx.env.trust_proxy:
        fwd = request.headers.get("x-forwarded-for")
        if fwd:
            return fwd.split(",")[0].strip()[:64]
    return request.client.host if request.client else "unknown"


def audit(ctx: Context, user: str | None, ip: str | None, action: str, target: str = "", detail: str = "", ok: bool = True) -> None:
    ctx.db.insert(
        "INSERT INTO audit(ts,user,ip,action,target,detail,ok) VALUES(?,?,?,?,?,?,?)",
        (time.time(), user, ip, action, target[:300], detail[:1000], 1 if ok else 0),
    )


# --- Benutzer ------------------------------------------------------------------
def create_user(ctx: Context, username: str, password: str, role: str) -> int:
    username = username.strip()
    if not (3 <= len(username) <= 32) or not username.replace("_", "").replace("-", "").replace(".", "").isalnum():
        raise ValueError("Benutzername: 3-32 Zeichen (Buchstaben, Ziffern, _ - .)")
    if role not in RANK:
        raise ValueError("Unbekannte Rolle")
    check_password_policy(password, username)
    if ctx.db.one("SELECT id FROM users WHERE username=?", (username,)):
        raise ValueError("Benutzername bereits vergeben")
    return ctx.db.insert(
        "INSERT INTO users(username,password_hash,role,created_at) VALUES(?,?,?,?)",
        (username, hash_password(password), role, time.time()),
    )


def set_password(ctx: Context, user_id: int, password: str) -> None:
    user = ctx.db.one("SELECT username FROM users WHERE id=?", (user_id,))
    if not user:
        raise ValueError("Benutzer nicht gefunden")
    check_password_policy(password, user["username"])
    ctx.db.execute("UPDATE users SET password_hash=? WHERE id=?", (hash_password(password), user_id))
    ctx.db.execute("DELETE FROM sessions WHERE user_id=?", (user_id,))  # alle Sitzungen beenden


# --- Brute-Force-Schutz ----------------------------------------------------------
def lock_remaining(ctx: Context, keys: list[str]) -> int:
    now = time.time()
    rem = 0
    for key in keys:
        row = ctx.db.one("SELECT locked_until FROM login_attempts WHERE key=?", (key,))
        if row and row["locked_until"] > now:
            rem = max(rem, int(row["locked_until"] - now) + 1)
    return rem


def register_failure(ctx: Context, keys: list[str]) -> None:
    now = time.time()
    for key in keys:
        row = ctx.db.one("SELECT fails, first_ts FROM login_attempts WHERE key=?", (key,))
        if not row or now - row["first_ts"] > LOCK_SECONDS:
            fails, first = 1, now
        else:
            fails, first = row["fails"] + 1, row["first_ts"]
        locked = now + LOCK_SECONDS if fails >= MAX_FAILS else 0
        ctx.db.execute(
            "INSERT INTO login_attempts(key,fails,first_ts,locked_until) VALUES(?,?,?,?) "
            "ON CONFLICT(key) DO UPDATE SET fails=excluded.fails, first_ts=excluded.first_ts, locked_until=excluded.locked_until",
            (key, fails, first, locked),
        )


def clear_failures(ctx: Context, keys: list[str]) -> None:
    for key in keys:
        ctx.db.execute("DELETE FROM login_attempts WHERE key=?", (key,))


def authenticate(ctx: Context, request: Request, username: str, password: str, totp: str | None) -> dict[str, Any]:
    """Prüft Zugangsdaten inkl. Sperre. Wirft HTTPException bei Fehlern (einheitliche Meldung)."""
    ip = client_ip(ctx, request)
    keys = [f"ip:{ip}", f"user:{username.lower()[:64]}"]
    remaining = lock_remaining(ctx, keys)
    if remaining:
        audit(ctx, username, ip, "login.locked", ok=False)
        raise HTTPException(429, f"Zu viele Fehlversuche. Bitte in {remaining // 60 + 1} Minuten erneut versuchen.",
                            headers={"Retry-After": str(remaining)})
    user = ctx.db.one("SELECT * FROM users WHERE username=?", (username,))
    stored = user["password_hash"] if user else DUMMY_HASH
    pw_ok = verify_password(stored, password)  # läuft immer, damit die Antwortzeit gleich bleibt
    ok = bool(user) and pw_ok and not user["disabled"]
    if ok and user["totp_enabled"]:
        if not totp:
            raise HTTPException(401, "Zwei-Faktor-Code erforderlich.", headers={"X-2FA-Required": "1"})
        ok = verify_totp(user["totp_secret"], totp)
    if not ok:
        register_failure(ctx, keys)
        audit(ctx, username, ip, "login.failed", ok=False)
        raise HTTPException(401, "Benutzername, Passwort oder Code falsch.")
    clear_failures(ctx, keys)
    ctx.db.execute("UPDATE users SET last_login=? WHERE id=?", (time.time(), user["id"]))
    audit(ctx, username, ip, "login.success")
    return user


# --- Sitzungen -------------------------------------------------------------------
def create_session(ctx: Context, user_id: int, ip: str, ua: str) -> tuple[str, str]:
    token, csrf = new_token(), new_token()
    now = time.time()
    ctx.db.execute("DELETE FROM sessions WHERE expires_at < ?", (now,))
    ctx.db.execute(
        "INSERT INTO sessions(token_hash,user_id,csrf,created_at,expires_at,last_seen,ip,ua) VALUES(?,?,?,?,?,?,?,?)",
        (sha256_hex(token), user_id, csrf, now, now + ctx.env.session_hours * 3600, now, ip, ua[:200]),
    )
    return token, csrf


def lookup_session(ctx: Context, token: str | None) -> dict[str, Any] | None:
    if not token:
        return None
    now = time.time()
    row = ctx.db.one(
        "SELECT s.token_hash, s.csrf, s.created_at, s.expires_at, u.id AS uid, u.username, u.role, u.disabled, u.totp_enabled "
        "FROM sessions s JOIN users u ON u.id=s.user_id WHERE s.token_hash=?",
        (sha256_hex(token),),
    )
    if not row or row["disabled"] or row["expires_at"] < now or now - row["created_at"] > SESSION_MAX_DAYS * 86400:
        if row:
            ctx.db.execute("DELETE FROM sessions WHERE token_hash=?", (row["token_hash"],))
        return None
    ctx.db.execute(
        "UPDATE sessions SET last_seen=?, expires_at=? WHERE token_hash=?",
        (now, now + ctx.env.session_hours * 3600, row["token_hash"]),
    )
    return row


def destroy_session(ctx: Context, token: str | None) -> None:
    if token:
        ctx.db.execute("DELETE FROM sessions WHERE token_hash=?", (sha256_hex(token),))
