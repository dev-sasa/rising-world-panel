"""Spielerverwaltung auf Basis von Log-Auswertung, Konsolenbefehlen und den Dateien whitelist/blacklist.

Wichtig: Rising World bietet (laut verfügbarer Dokumentation) keine verifizierte Schnittstelle für Spielerlisten.
Die Online-Liste wird deshalb aus den Server-Logzeilen (konfigurierbare Regex) abgeleitet. Inventar-,
Positions- und Charakterverwaltung werden NICHT angeboten (siehe docs/RISING_WORLD_NOTES.md).
"""
from __future__ import annotations

import datetime
import re
import time
from typing import TYPE_CHECKING, Any

from fastapi import HTTPException

from .properties import Props, backup_config, read_props, write_atomic
from .server_control import clean_arg

if TYPE_CHECKING:
    from ..context import Context

_TIME_RE = re.compile(r"^\s*\[?(?:\d{2}/\d{2} )?(\d{2}):(\d{2}):(\d{2})")
LIST_FILES = {"whitelist": "whitelist", "blacklist": "blacklist"}


def _rx(ctx: "Context", key: str):
    try:
        return re.compile(ctx.s(key))
    except re.error:
        return None


def _state(ctx: "Context") -> dict[str, Any]:
    st = getattr(ctx, "_player_state", None)
    if st is None:
        st = ctx._player_state = {"names": {}, "cids": {}, "synced": False}  # uid→Name aus Auth-Anfrage, Client-ID→uid
    return st


def _set_online(ctx: "Context", uid: str, name: str, now: float) -> None:
    ctx.db.execute(
        "INSERT INTO players(uid,name,first_seen,last_seen,last_login,online,session_start) VALUES(?,?,?,?,?,1,?) "
        "ON CONFLICT(uid) DO UPDATE SET name=excluded.name,last_seen=excluded.last_seen,"
        "last_login=CASE WHEN players.online=1 THEN players.last_login ELSE excluded.last_login END,"
        "session_start=CASE WHEN players.online=1 THEN players.session_start ELSE excluded.session_start END,online=1",
        (uid, name, now, now, now, now),
    )


def process_line(ctx: "Context", text: str, now: float | None = None) -> None:
    """Leitet Beitritt/Austritt aus den Logzeilen ab. Rising World schreibt beim Beitritt (in dieser Reihenfolge):
    `PlayerAuthRequestReceived (Name, UID, IP)` → `Client N (UID) fully authenticated!` → `PLAYER CONNECT: Name (ID: N)`;
    beim Austritt `END STEAM AUTH: UID`."""
    now = time.time() if now is None else now
    st = _state(ctx)
    rx = {k: _rx(ctx, k) for k in ("log_regex_auth", "log_regex_authok", "log_regex_connect", "log_regex_leave")}
    if rx["log_regex_auth"] and (m := rx["log_regex_auth"].search(text)):
        st["names"][m.group("uid")] = m.group("name").strip()
    elif rx["log_regex_authok"] and (m := rx["log_regex_authok"].search(text)):
        uid, cid = m.group("uid"), m.group("cid")
        st["cids"][cid] = uid
        row = ctx.db.one("SELECT name FROM players WHERE uid=?", (uid,))
        name = st["names"].get(uid) or (row["name"] if row else uid)
        if row and "".join(name.split()) == "".join(row["name"].split()):
            name = row["name"]  # gleicher Name, nur Leerzeichen aus der Auth-Zeile: den exakten Namen behalten
        _set_online(ctx, uid, name, now)
    elif rx["log_regex_connect"] and (m := rx["log_regex_connect"].search(text)):
        uid = st["cids"].get(m.group("cid"))
        if uid:  # exakter Name (die Auth-Zeile kann Leerzeichen in Sonderzeichen-Namen einfügen)
            ctx.db.execute("UPDATE players SET name=? WHERE uid=?", (m.group("name").strip(), uid))
    elif rx["log_regex_leave"] and (m := rx["log_regex_leave"].search(text)):
        uid = m.group("uid")
        row = ctx.db.one("SELECT session_start, online FROM players WHERE uid=?", (uid,))
        if row and row["online"]:
            dur = int(now - row["session_start"]) if row["session_start"] else 0
            ctx.db.execute(
                "UPDATE players SET online=0,last_seen=?,session_start=NULL,total_seconds=total_seconds+? WHERE uid=?",
                (now, max(0, dur), uid),
            )


def _timed_lines(path):
    """Liefert (epoch, Zeile) einer Spiellog-Datei. Die Uhrzeit steht in den Zeilen, das Datum im Dateinamen
    (Startzeit des Servers); ein Wechsel über Mitternacht wird erkannt."""
    m = re.search(r"(\d{4})-(\d{2})-(\d{2})-(\d{2})-(\d{2})-(\d{2})", path.name)
    if m:
        day = datetime.date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        start = (int(m.group(4)), int(m.group(5)), int(m.group(6)))
    else:
        day, start = datetime.date.fromtimestamp(path.stat().st_mtime), (0, 0, 0)

    def epoch(d, hms):
        return time.mktime(datetime.datetime(d.year, d.month, d.day, *hms).timetuple())

    ts = epoch(day, start)
    with open(path, "rb") as fh:
        size = fh.seek(0, 2)
        fh.seek(max(0, size - 16 * 1024 * 1024))
        data = fh.read().decode("utf-8", "replace")
    for line in data.splitlines():
        if tm := _TIME_RE.match(line):
            hms = (int(tm.group(1)), int(tm.group(2)), int(tm.group(3)))
            cand = epoch(day, hms)
            if cand < ts - 60:  # Mitternacht überschritten
                day += datetime.timedelta(days=1)
                cand = epoch(day, hms)
            ts = max(ts, cand)
        yield min(ts, time.time()), line


def sync_from_game_log(ctx: "Context") -> None:
    """Berechnet Online-Liste und Spielzeiten aus ALLEN vorhandenen Spiellogs neu (Beitritt bis Austritt; bei Dateiende ohne
    Austritt, z. B. Serverneustart, endet die Sitzung beim letzten Zeitstempel). Nach einem Panel-Neustart bleibt so nichts verloren."""
    st = _state(ctx)
    st["synced"] = True
    try:
        logs = sorted((p for p in ctx.logs_dir().glob("*.log") if p.is_file()), key=lambda p: p.name)[-300:]
    except OSError:
        return
    if not logs:
        return
    rx = {k: _rx(ctx, k) for k in ("log_regex_auth", "log_regex_authok", "log_regex_connect", "log_regex_leave")}
    if not all(rx.values()):
        return
    info: dict[str, dict[str, Any]] = {}
    for idx, path in enumerate(logs):
        current = idx == len(logs) - 1
        names: dict[str, str] = {}
        cids: dict[str, str] = {}
        open_s: dict[str, float] = {}
        last_ts = 0.0
        try:
            for ts, line in _timed_lines(path):
                last_ts = ts
                if m := rx["log_regex_auth"].search(line):
                    names[m.group("uid")] = m.group("name").strip()
                elif m := rx["log_regex_authok"].search(line):
                    uid = m.group("uid")
                    cids[m.group("cid")] = uid
                    d = info.setdefault(uid, {"name": uid, "total": 0, "first": ts, "last_login": ts, "last_seen": ts, "open": None})
                    d["name"] = names.get(uid) or d["name"]
                    if uid not in open_s:
                        open_s[uid] = ts
                        d["last_login"] = max(d["last_login"], ts)
                elif m := rx["log_regex_connect"].search(line):
                    uid = cids.get(m.group("cid"))
                    if uid and uid in info:
                        info[uid]["name"] = m.group("name").strip()
                elif m := rx["log_regex_leave"].search(line):
                    uid = m.group("uid")
                    if uid in open_s and uid in info:
                        info[uid]["total"] += max(0, int(ts - open_s.pop(uid)))
                        info[uid]["last_seen"] = ts
        except OSError:
            continue
        for uid, started in open_s.items():  # Datei endet ohne Austritt
            if current:
                info[uid]["open"] = started
            else:
                info[uid]["total"] += max(0, int(last_ts - started))
                info[uid]["last_seen"] = last_ts
    now = time.time()
    ctx.db.execute("UPDATE players SET online=0, session_start=NULL WHERE online=1")
    for uid, d in info.items():
        ctx.db.execute(
            "INSERT INTO players(uid,name,first_seen,last_seen,last_login,online,session_start,total_seconds) VALUES(?,?,?,?,?,?,?,?) "
            "ON CONFLICT(uid) DO UPDATE SET name=excluded.name,last_seen=excluded.last_seen,last_login=excluded.last_login,"
            "online=excluded.online,session_start=excluded.session_start,"
            "first_seen=MIN(players.first_seen,excluded.first_seen),total_seconds=MAX(players.total_seconds,excluded.total_seconds)",
            (uid, d["name"], d["first"], now if d["open"] else d["last_seen"], d["last_login"], 1 if d["open"] else 0, d["open"], d["total"]),
        )


def reset_online_if_offline(ctx: "Context") -> None:
    ctx.db.execute("UPDATE players SET online=0, session_start=NULL WHERE online=1")


def admin_uids(ctx: "Context") -> list[str]:
    try:
        raw = read_props(ctx.props_path()).get("Server_Admins", "") or ""
    except FileNotFoundError:
        return []
    return [u.strip() for u in raw.split(";") if u.strip()]


def list_players(ctx: "Context") -> list[dict[str, Any]]:
    from . import gamedb

    admins = set(admin_uids(ctx))
    running = ctx.server.is_running()
    ensure_synced(ctx)
    now = time.time()
    game = gamedb.cached(ctx)  # (uid -> Daten aus Player.db, Lesezeitpunkt) oder None
    gdata, gts = game if game else ({}, now)
    rows = ctx.db.query("SELECT * FROM players ORDER BY online DESC, last_seen DESC")
    out, seen = [], set()
    for r in rows:
        online = bool(r["online"]) and running
        session = int(now - r["session_start"]) if online and r["session_start"] else 0
        g = gdata.get(r["uid"])
        # Spielzeit: bevorzugt der Wert des Spiels (+ Zeit seit dem Lesen für Online-Spieler), sonst die Summe aus den Logs
        total = g["playtime"] + (int(now - gts) if online else 0) if g else r["total_seconds"] + max(0, session)
        seen.add(r["uid"])
        out.append({
            "uid": r["uid"], "name": r["name"], "online": online, "is_admin": r["uid"] in admins,
            "connected_seconds": int(now - r["session_start"]) if online and r["session_start"] else None,
            "last_login": r["last_login"], "last_seen": r["last_seen"], "total_seconds": total,
            "playtime_source": "game" if g else "log",
        })
    for uid, g in gdata.items():  # dem Spiel bekannte Spieler, die das Panel (noch) nicht aus den Logs kennt
        if uid in seen:
            continue
        out.append({
            "uid": uid, "name": g["name"], "online": False, "is_admin": uid in admins, "connected_seconds": None,
            "last_login": g["lastseen"], "last_seen": g["lastseen"], "total_seconds": g["playtime"], "playtime_source": "game",
        })
    return out


def ensure_synced(ctx: "Context") -> None:
    if not _state(ctx)["synced"] and ctx.server.is_running():
        sync_from_game_log(ctx)


def online_count(ctx: "Context") -> int:
    if not ctx.server.is_running():
        _state(ctx)["synced"] = False  # nach einem Neustart des Servers neu einlesen
        return 0
    ensure_synced(ctx)
    return int(ctx.db.one("SELECT COUNT(*) AS n FROM players WHERE online=1")["n"])


# --- Befehle ---------------------------------------------------------------------
def render(ctx: "Context", key: str, **kw: str) -> str:
    tpl = ctx.s(key)
    vals = {k: clean_arg(v) for k, v in kw.items()}
    try:
        return tpl.format(**vals).strip()
    except (KeyError, IndexError) as exc:
        raise HTTPException(500, f"Befehlsvorlage {key} ist ungültig: {exc}") from exc


# --- whitelist / blacklist -----------------------------------------------------------
def _list_path(ctx: "Context", which: str):
    if which not in LIST_FILES:
        raise HTTPException(404, "Unbekannte Liste")
    return ctx.server_dir() / LIST_FILES[which]


def read_list(ctx: "Context", which: str) -> dict[str, Any]:
    path = _list_path(ctx, which)
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines() if path.is_file() else []
    entries = [ln.strip() for ln in lines if ln.strip() and not ln.strip().startswith("#")]
    enabled = (read_props(ctx.props_path()).get("Server_UseWhitelist" if which == "whitelist" else "Server_UseBlacklist", "False") or "False").lower() == "true" \
        if ctx.props_path().is_file() else False
    return {"entries": entries, "exists": path.is_file(), "enabled": enabled, "path": str(path)}


def _check_entry(entry: str) -> str:
    entry = entry.strip()
    if not entry or len(entry) > 100 or re.search(r"[\x00-\x1f\x7f#]", entry):
        raise HTTPException(400, "Ungültiger Eintrag (leer, zu lang oder Sonderzeichen).")
    return entry


def list_add(ctx: "Context", which: str, entry: str) -> bool:
    entry = _check_entry(entry)
    path = _list_path(ctx, which)
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines() if path.is_file() else []
    if entry in [ln.strip() for ln in lines]:
        return False
    lines.append(entry)
    write_atomic(path, "\n".join(lines) + "\n")
    return True


def list_remove(ctx: "Context", which: str, entry: str) -> bool:
    entry = _check_entry(entry)
    path = _list_path(ctx, which)
    if not path.is_file():
        return False
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    kept = [ln for ln in lines if ln.strip() != entry]
    if len(kept) == len(lines):
        return False
    write_atomic(path, "\n".join(kept) + ("\n" if kept else ""))
    return True


# --- Admins (Server_Admins in server.properties) ------------------------------------
def set_admin(ctx: "Context", uid: str, grant: bool) -> bool:
    if not re.fullmatch(r"\d{5,25}", uid):
        raise HTTPException(400, "UID muss numerisch sein (SteamID64).")
    path = ctx.props_path()
    props = read_props(path)
    current = [u.strip() for u in (props.get("Server_Admins", "") or "").split(";") if u.strip()]
    if grant and uid not in current:
        current.append(uid)
    elif not grant and uid in current:
        current.remove(uid)
    else:
        return False
    backup_config(path, ctx.env.data_dir / "config-backups")
    props.set("Server_Admins", ";".join(current))
    write_atomic(path, props.text())
    return True
