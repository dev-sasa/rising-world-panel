"""Steam-Profilbilder der Spieler (optional, abschaltbar über die Einstellung `steam_avatars`).

Quelle: öffentliche Steam-Community-Profilseite (`?xml=1`, kein API-Schlüssel nötig). Das Bild wird vom Panel geholt und lokal
zwischengespeichert; der Browser lädt es nur vom Panel (keine Verbindung des Browsers zu Steam, CSP bleibt `img-src 'self'`).
Privatprofile haben kein öffentliches Bild – dann zeigt die Oberfläche einen Platzhalter.
"""
from __future__ import annotations

import re
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from ..context import Context

UID_RE = re.compile(r"\d{17}")
PROFILE_URL = "https://steamcommunity.com/profiles/{uid}/?xml=1"
AVATAR_RE = re.compile(r"<avatarMedium>\s*<!\[CDATA\[(https://[^\]\s]+)\]\]>\s*</avatarMedium>")
ALLOWED_HOST_SUFFIXES = ("steamstatic.com", "akamaihd.net", "steamcommunity.com")
POSITIVE_TTL = 7 * 86400
NEGATIVE_TTL = 3600
MAX_BYTES = 256 * 1024
UA = "RisingWorldPanel (self-hosted)"


def avatar_dir(ctx: "Context") -> Path:
    d = ctx.env.data_dir / "avatars"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _host_ok(url: str) -> bool:
    p = urllib.parse.urlparse(url)
    h = (p.hostname or "").lower()
    return p.scheme == "https" and any(h == s or h.endswith("." + s) for s in ALLOWED_HOST_SUFFIXES)


def _get(url: str, limit: int) -> tuple[bytes, str]:
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=8) as resp:  # noqa: S310 - nur feste https-Hosts (siehe _host_ok)
        if not _host_ok(resp.geturl()):
            raise ValueError("Weiterleitung auf fremden Host")
        data = resp.read(limit + 1)
        if len(data) > limit:
            raise ValueError("Antwort zu groß")
        return data, resp.headers.get("Content-Type", "")


def download(uid: str) -> tuple[bytes, str] | None:
    """Holt (Bytes, Endung) oder None, wenn kein öffentliches Bild existiert."""
    page, _ = _get(PROFILE_URL.format(uid=uid), 512 * 1024)
    m = AVATAR_RE.search(page.decode("utf-8", "replace"))
    if not m or not _host_ok(m.group(1)):
        return None
    data, _ = _get(m.group(1), MAX_BYTES)
    if data.startswith(b"\xff\xd8"):
        return data, "jpg"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return data, "png"
    return None


def lookup(ctx: "Context", uid: str) -> tuple[Path, str] | None:
    """Gibt (Datei, MIME-Typ) aus dem Cache zurück oder holt das Bild neu. None = kein Bild verfügbar."""
    if not ctx.s("steam_avatars") or not UID_RE.fullmatch(uid):
        return None
    d = avatar_dir(ctx)
    now = time.time()
    for ext, mime in (("jpg", "image/jpeg"), ("png", "image/png")):
        f = d / f"{uid}.{ext}"
        if f.is_file() and now - f.stat().st_mtime < POSITIVE_TTL:
            return f, mime
    none = d / f"{uid}.none"
    if none.is_file() and now - none.stat().st_mtime < NEGATIVE_TTL:
        return None
    try:
        res = download(uid)
    except (urllib.error.URLError, OSError, ValueError):
        res = None
    if not res:
        none.write_bytes(b"")
        return None
    data, ext = res
    target = d / f"{uid}.{ext}"
    tmp = d / f"{uid}.tmp"
    tmp.write_bytes(data)
    tmp.replace(target)
    none.unlink(missing_ok=True)
    return target, "image/jpeg" if ext == "jpg" else "image/png"
