"""Schreibgeschütztes Auslesen der Spielerdaten aus der Weltdatenbank des Spiels (`Worlds/<Welt>/Player.db`).

Tabelle `player` (am echten Server geprüft): uid, name, playtime (Sekunden), firstseen/lastseen (Unix-Sekunden), permissiongroup.
Die Datei wird nie zum Schreiben geöffnet (`mode=ro`); bei einem Fehler (gesperrt, anderes Schema) wird einfach nichts geliefert.
"""
from __future__ import annotations

import sqlite3
import time
from typing import TYPE_CHECKING, Any

from . import worlds

if TYPE_CHECKING:
    from ..context import Context

REFRESH_SECONDS = 300  # höchstens alle 5 Minuten neu lesen; dazwischen zählt das Panel die laufende Zeit selbst hoch


def read_players(ctx: "Context") -> dict[str, dict[str, Any]] | None:
    """uid -> {name, playtime, firstseen, lastseen, group}; None, wenn nicht lesbar."""
    world = worlds.active_world(ctx)
    if not world:
        return None
    try:
        path = worlds.world_path(ctx, world) / "Player.db"
        if not path.is_file():
            return None
        con = sqlite3.connect(f"{path.as_uri()}?mode=ro", uri=True, timeout=2)
        try:
            con.execute("PRAGMA query_only=ON")
            rows = con.execute("SELECT uid, name, playtime, firstseen, lastseen, permissiongroup FROM player").fetchall()
        finally:
            con.close()
    except (sqlite3.Error, OSError, ValueError, Exception):  # noqa: BLE001 - Anzeige darf nie am Spiel-DB-Zugriff scheitern
        return None
    out: dict[str, dict[str, Any]] = {}
    for uid, name, playtime, first, last, group in rows:
        if not uid:
            continue
        out[str(uid)] = {"name": name or str(uid), "playtime": max(0, int(playtime or 0)), "firstseen": first, "lastseen": last, "group": group or ""}
    return out


def cached(ctx: "Context") -> tuple[dict[str, dict[str, Any]], float] | None:
    """(Daten, Lesezeitpunkt) – liest höchstens alle REFRESH_SECONDS neu. None = Funktion aus oder nicht lesbar."""
    if not ctx.s("read_game_db"):
        return None
    now = time.time()
    c = getattr(ctx, "_gamedb_cache", None)
    if c is None or now - c["ts"] > REFRESH_SECONDS or c["world"] != worlds.active_world(ctx):
        data = read_players(ctx)
        c = ctx._gamedb_cache = {"ts": now, "data": data, "world": worlds.active_world(ctx)}
    return (c["data"], c["ts"]) if c["data"] is not None else None
