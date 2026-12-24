"""Umgebungskonfiguration (nur Dinge, die vor dem Start feststehen müssen).

Alle Server-Pfade/-Ports werden dagegen zur Laufzeit im Panel (SQLite) gepflegt,
siehe settings_store.py.
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


def _bool(value: str | None, default: bool = False) -> bool:
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class Env:
    data_dir: Path
    host: str
    port: int
    cookie_secure: bool
    trust_proxy: bool
    frontend_dir: Path | None
    allowed_origins: tuple[str, ...]
    disable_background: bool
    session_hours: int
    public_url: str
    discord_client_id: str
    discord_client_secret: str


def load_env() -> Env:
    data_dir = Path(os.environ.get("RWP_DATA_DIR", "./data")).expanduser().resolve()
    frontend = os.environ.get("RWP_FRONTEND_DIR")
    if frontend:
        frontend_dir: Path | None = Path(frontend).expanduser().resolve()
    else:
        guess = Path(__file__).resolve().parents[2] / "frontend" / "dist"
        frontend_dir = guess if guess.is_dir() else None
    origins = tuple(o.strip().rstrip("/") for o in os.environ.get("RWP_ALLOWED_ORIGINS", "").split(",") if o.strip())
    return Env(
        data_dir=data_dir,
        host=os.environ.get("RWP_HOST", "127.0.0.1"),
        port=int(os.environ.get("RWP_PORT", "8080")),
        cookie_secure=_bool(os.environ.get("RWP_COOKIE_SECURE"), False),
        trust_proxy=_bool(os.environ.get("RWP_TRUST_PROXY"), False),
        frontend_dir=frontend_dir,
        allowed_origins=origins,
        disable_background=_bool(os.environ.get("RWP_DISABLE_BACKGROUND"), False),
        session_hours=int(os.environ.get("RWP_SESSION_HOURS", "12")),
        public_url=os.environ.get("RWP_PUBLIC_URL", "").strip().rstrip("/"),
        discord_client_id=os.environ.get("RWP_DISCORD_CLIENT_ID", "").strip(),
        discord_client_secret=os.environ.get("RWP_DISCORD_CLIENT_SECRET", "").strip(),
    )
