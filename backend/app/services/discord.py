"""Discord-OAuth2 (Scope „identify“). Ohne zusätzliche Abhängigkeit (urllib)."""
from __future__ import annotations

import json
import re
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from ..context import Context

API = "https://discord.com/api/v10"
AUTHORIZE = "https://discord.com/oauth2/authorize"
UA = "RisingWorldPanel (self-hosted, OAuth2 login)"
AVATAR_URL = "https://cdn.discordapp.com/avatars/{uid}/{hash}.png?size=64"
AVATAR_HASH_RE = re.compile(r"(?:a_)?[0-9a-f]{32}")
AVATAR_MAX_BYTES = 256 * 1024


class DiscordError(RuntimeError):
    pass


def authorize_url(client_id: str, redirect_uri: str, state: str) -> str:
    q = urllib.parse.urlencode({"client_id": client_id, "redirect_uri": redirect_uri, "response_type": "code",
                                "scope": "identify", "state": state, "prompt": "none"})
    return f"{AUTHORIZE}?{q}"


def _request(req: urllib.request.Request) -> dict:
    req.add_header("User-Agent", UA)
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:  # noqa: S310 - feste https-URLs
            return json.loads(resp.read().decode())
    except urllib.error.HTTPError as exc:
        raise DiscordError(f"Discord antwortete mit HTTP {exc.code}") from exc
    except (urllib.error.URLError, TimeoutError, ValueError) as exc:
        raise DiscordError("Discord ist nicht erreichbar.") from exc


def fetch_user(client_id: str, client_secret: str, code: str, redirect_uri: str) -> dict[str, str]:
    """Tauscht den Code gegen ein Token und liest die Discord-ID und den Namen. Das Token wird nicht gespeichert."""
    data = urllib.parse.urlencode({"client_id": client_id, "client_secret": client_secret, "grant_type": "authorization_code",
                                   "code": code, "redirect_uri": redirect_uri}).encode()
    token = _request(urllib.request.Request(f"{API}/oauth2/token", data=data, headers={"Content-Type": "application/x-www-form-urlencoded"}))
    access = token.get("access_token")
    if not access:
        raise DiscordError("Kein Zugriffstoken von Discord erhalten.")
    me = _request(urllib.request.Request(f"{API}/users/@me", headers={"Authorization": f"Bearer {access}"}))
    uid = str(me.get("id", ""))
    if not uid.isdigit():
        raise DiscordError("Ungültige Antwort von Discord.")
    avatar = str(me.get("avatar") or "")
    return {"id": uid, "name": str(me.get("global_name") or me.get("username") or uid)[:64],
            "avatar": avatar if AVATAR_HASH_RE.fullmatch(avatar) else ""}


def avatar_path(ctx: "Context", user_id: int) -> Path:
    d = ctx.env.data_dir / "avatars"
    d.mkdir(parents=True, exist_ok=True)
    return d / f"discord-{int(user_id)}.png"


def remove_avatar(ctx: "Context", user_id: int) -> None:
    avatar_path(ctx, user_id).unlink(missing_ok=True)


def download_avatar(uid: str, avatar_hash: str) -> bytes | None:
    """Lädt das Profilbild (statisch, 64 px) vom Discord-CDN. Nur feste URL, nur PNG, begrenzte Größe."""
    if not uid.isdigit() or not AVATAR_HASH_RE.fullmatch(avatar_hash):
        return None
    req = urllib.request.Request(AVATAR_URL.format(uid=uid, hash=avatar_hash), headers={"User-Agent": UA})
    try:
        with urllib.request.urlopen(req, timeout=8) as resp:  # noqa: S310 - feste https-URL
            if urllib.parse.urlparse(resp.geturl()).hostname != "cdn.discordapp.com":
                return None
            data = resp.read(AVATAR_MAX_BYTES + 1)
    except (urllib.error.URLError, TimeoutError, OSError):
        return None
    if len(data) > AVATAR_MAX_BYTES or not data.startswith(b"\x89PNG\r\n\x1a\n"):
        return None
    return data


def sync_avatar(ctx: "Context", user_id: int, uid: str, avatar_hash: str) -> bool:
    """Speichert das Bild lokal (der Browser lädt es nur vom Panel). True, wenn ein Bild vorhanden ist."""
    data = download_avatar(uid, avatar_hash) if avatar_hash else None
    target = avatar_path(ctx, user_id)
    if not data:
        target.unlink(missing_ok=True)
        return False
    tmp = target.with_suffix(".tmp")
    tmp.write_bytes(data)
    tmp.replace(target)
    return True
