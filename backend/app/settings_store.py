"""Panel-Einstellungen (Pfade, Ports, Backup- und Update-Regeln) mit Validierung."""
from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass
from typing import Any
from zoneinfo import ZoneInfo

from .db import Database


@dataclass(frozen=True)
class Spec:
    key: str
    kind: str  # str int bool path pathlist list time tz enum regex
    default: Any
    group: str
    minimum: int | None = None
    maximum: int | None = None
    options: tuple[str, ...] | None = None


# Hinweis: Die Konsolen-Befehlsvorlagen (cmd_*) sowie die Log-Muster sind NICHT offiziell
# dokumentiert und müssen mit dem tatsächlichen Verhalten des Servers abgeglichen werden
# (siehe docs/RISING_WORLD_NOTES.md). Daher sind sie konfigurierbar.
SPECS: list[Spec] = [
    # Pfade
    Spec("server_dir", "path", "/home/risingworld/server", "paths"),
    Spec("steamcmd_path", "path", "/home/risingworld/steamcmd/steamcmd.sh", "paths"),
    Spec("server_binary", "str", "RisingWorldServer.x64", "paths"),
    Spec("start_script", "str", "start.sh", "paths"),
    Spec("config_file", "str", "server.properties", "paths"),
    Spec("worlds_dir", "str", "Worlds", "paths"),
    Spec("logs_dir", "str", "Logs", "paths"),
    Spec("plugins_dir", "str", "plugins", "paths"),
    Spec("plugins_disabled_dir", "str", "plugins_disabled", "paths"),
    Spec("backup_dir", "path", "/home/risingworld/backups", "paths"),
    Spec("file_roots", "pathlist", ["/home/risingworld/server"], "paths"),
    # Netzwerk / Prozess
    Spec("read_game_db", "bool", True, "server"),  # Spielzeit u. a. schreibgeschützt aus Worlds/<Welt>/Player.db lesen
    Spec("steam_avatars", "bool", True, "server"),  # Steam-Profilbilder in der Spielerliste (Panel ruft steamcommunity.com ab)
    Spec("tmux_session", "str", "risingworld", "server"),
    Spec("game_port", "int", 4255, "server", 1, 65535),
    Spec("query_port", "int", 4254, "server", 1, 65535),
    Spec("rcon_port", "int", 4253, "server", 1, 65535),
    Spec("ld_library_path", "str", "/home/risingworld/server/linux64:/home/risingworld/server", "server"),
    Spec("auto_restart_on_crash", "bool", True, "server"),
    Spec("autostart_with_panel", "bool", False, "server"),
    Spec("stop_timeout_seconds", "int", 90, "server", 10, 900),
    Spec("shutdown_command", "str", "shutdown", "commands"),
    Spec("cmd_say", "str", "say {message}", "commands"),
    Spec("cmd_kick", "str", "kick {target} {reason}", "commands"),
    Spec("cmd_pm", "str", "msg {target} {message}", "commands"),
    Spec("moderator_commands", "list", ["say", "kick", "msg", "list", "help"], "commands"),
    # Spieler-Erkennung aus dem Serverlog (Formate aus echten Rising-World-Logs; Beitritt = Auth-Anfrage + "fully authenticated")
    Spec("log_regex_auth", "regex", r"PlayerAuthRequestReceived\s*\((?P<name>.+),\s*(?P<uid>\d{5,}),", "commands"),
    Spec("log_regex_authok", "regex", r"Client\s+(?P<cid>\d+)\s+\((?P<uid>\d{5,})\)\s+fully authenticated", "commands"),
    Spec("log_regex_connect", "regex", r"PLAYER CONNECT:\s*(?P<name>.+?)\s*\(ID:\s*(?P<cid>\d+)\)", "commands"),
    Spec("log_regex_leave", "regex", r"END STEAM AUTH:\s*(?P<uid>\d{5,})", "commands"),
    Spec("ready_marker", "str", "Dedicated server is ready", "commands"),
    # Backups
    Spec("backup_daily_enabled", "bool", False, "backup"),
    Spec("backup_daily_time", "time", "04:00", "backup"),
    Spec("backup_mode", "enum", "stop", "backup", options=("stop", "live", "skip")),
    Spec("backup_include_plugins", "bool", True, "backup"),
    Spec("backup_keep_count", "int", 7, "backup", 0, 1000),
    Spec("backup_keep_days", "int", 30, "backup", 0, 3650),
    # Updates
    Spec("steam_app_id", "int", 339010, "update", 1, 99999999),
    Spec("steam_branch", "str", "", "update"),
    Spec("update_auto_check", "bool", True, "update"),
    Spec("update_auto_install", "bool", False, "update"),
    Spec("update_backup_before", "bool", True, "update"),
    # Sonstiges
    Spec("timezone", "tz", "Europe/Berlin", "misc"),
    Spec("max_upload_mb", "int", 2048, "misc", 1, 102400),
]
SPEC_BY_KEY = {s.key: s for s in SPECS}
_TIME = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")
_NO_CTRL = re.compile(r"[\x00-\x1f\x7f]")


def _is_abs(value: str) -> bool:
    return os.path.isabs(value) or value.startswith("/")


def validate(spec: Spec, value: Any) -> Any:
    k = spec.kind
    if k == "bool":
        if not isinstance(value, bool):
            raise ValueError(f"{spec.key}: Wahrheitswert erwartet")
        return value
    if k == "int":
        if isinstance(value, bool) or not isinstance(value, int):
            raise ValueError(f"{spec.key}: Ganzzahl erwartet")
        if spec.minimum is not None and value < spec.minimum or spec.maximum is not None and value > spec.maximum:
            raise ValueError(f"{spec.key}: Wert muss zwischen {spec.minimum} und {spec.maximum} liegen")
        return value
    if k in {"pathlist", "list"}:
        if not isinstance(value, list) or not all(isinstance(v, str) and v.strip() for v in value):
            raise ValueError(f"{spec.key}: Liste von Texten erwartet")
        value = [v.strip() for v in value]
        for v in value:
            if _NO_CTRL.search(v):
                raise ValueError(f"{spec.key}: Steuerzeichen nicht erlaubt")
            if k == "pathlist" and not _is_abs(v):
                raise ValueError(f"{spec.key}: nur absolute Pfade erlaubt ({v})")
        return value
    if not isinstance(value, str):
        raise ValueError(f"{spec.key}: Text erwartet")
    value = value.strip()
    if _NO_CTRL.search(value):
        raise ValueError(f"{spec.key}: Steuerzeichen nicht erlaubt")
    if k == "path":
        if not value or not _is_abs(value):
            raise ValueError(f"{spec.key}: absoluter Pfad erforderlich")
    elif k == "time":
        if not _TIME.match(value):
            raise ValueError(f"{spec.key}: Uhrzeit im Format HH:MM erforderlich")
    elif k == "tz":
        try:
            ZoneInfo(value)
        except Exception as exc:  # noqa: BLE001
            raise ValueError(f"{spec.key}: unbekannte Zeitzone") from exc
    elif k == "enum":
        if value not in (spec.options or ()):
            raise ValueError(f"{spec.key}: erlaubt sind {', '.join(spec.options or ())}")
    elif k == "regex":
        try:
            re.compile(value)
        except re.error as exc:
            raise ValueError(f"{spec.key}: ungültiger regulärer Ausdruck ({exc})") from exc
    elif k == "str":
        if spec.key in {"tmux_session"} and not re.fullmatch(r"[A-Za-z0-9_-]{1,40}", value):
            raise ValueError("tmux_session: nur Buchstaben, Ziffern, _ und - (max. 40)")
        if spec.key in {"server_binary", "start_script", "config_file"} and (not value or "/" in value or "\\" in value or value.startswith(".")):
            raise ValueError(f"{spec.key}: nur ein Dateiname ohne Pfad erlaubt")
        if spec.key in {"shutdown_command"} and not value:
            raise ValueError("shutdown_command darf nicht leer sein")
    return value


class SettingsStore:
    def __init__(self, db: Database) -> None:
        self._db = db
        self._cache: dict[str, Any] | None = None

    def _load(self) -> dict[str, Any]:
        if self._cache is None:
            data = {s.key: s.default for s in SPECS}
            for row in self._db.query("SELECT key, value FROM settings"):
                if row["key"] in SPEC_BY_KEY:
                    try:
                        data[row["key"]] = json.loads(row["value"])
                    except ValueError:
                        pass
            self._cache = data
        return self._cache

    def all(self) -> dict[str, Any]:
        return dict(self._load())

    def get(self, key: str) -> Any:
        return self._load()[key]

    def update(self, values: dict[str, Any]) -> dict[str, Any]:
        clean: dict[str, Any] = {}
        for key, value in values.items():
            spec = SPEC_BY_KEY.get(key)
            if spec is None:
                raise ValueError(f"Unbekannte Einstellung: {key}")
            clean[key] = validate(spec, value)
        with self._db.transaction():
            for key, value in clean.items():
                self._db.execute(
                    "INSERT INTO settings(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                    (key, json.dumps(value)),
                )
        self._cache = None
        return self.all()

    def get_state(self, key: str, default: Any = None) -> Any:
        row = self._db.one("SELECT value FROM state WHERE key=?", (key,))
        if not row:
            return default
        try:
            return json.loads(row["value"])
        except ValueError:
            return default

    def set_state(self, key: str, value: Any) -> None:
        self._db.execute(
            "INSERT INTO state(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            (key, json.dumps(value)),
        )
