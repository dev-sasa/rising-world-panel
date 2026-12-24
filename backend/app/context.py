"""Zentraler Anwendungskontext (Datenbank, Einstellungen, Dienste)."""
from __future__ import annotations

import asyncio
import os
from pathlib import Path
from typing import Any, Awaitable, Callable
from zoneinfo import ZoneInfo

from .config import Env
from .db import Database
from .services.jobs import Job, JobManager, OpGuard
from .services.tmux import Tmux
from .settings_store import SettingsStore


class Context:
    def __init__(self, env: Env, tmux: Tmux | None = None) -> None:
        from .services.logwatch import LogWatcher
        from .services.server_control import ServerControl

        self.env = env
        env.data_dir.mkdir(parents=True, exist_ok=True)
        try:
            env.data_dir.chmod(0o700)
        except OSError:
            pass
        self.db = Database(env.data_dir / "panel.db")
        self.settings = SettingsStore(self.db)
        self.tmux = tmux or Tmux()
        self.jobs = JobManager()
        self.ops = OpGuard()
        self.server = ServerControl(self)
        self.logwatch = LogWatcher(self)
        self.update_cache: dict[str, Any] = self.settings.get_state("update_info", {}) or {}

    # --- Pfade ---------------------------------------------------------------
    def s(self, key: str) -> Any:
        return self.settings.get(key)

    def server_dir(self) -> Path:
        return Path(self.s("server_dir"))

    def _rel(self, key: str) -> Path:
        value = str(self.s(key))
        if os.path.isabs(value) or value.startswith("/"):
            return Path(value)
        return self.server_dir() / value

    def worlds_dir(self) -> Path:
        return self._rel("worlds_dir")

    def logs_dir(self) -> Path:
        return self._rel("logs_dir")

    def plugins_dir(self) -> Path:
        return self._rel("plugins_dir")

    def plugins_disabled_dir(self) -> Path:
        return self._rel("plugins_disabled_dir")

    def props_path(self) -> Path:
        return self._rel("config_file")

    def backup_dir(self) -> Path:
        return Path(self.s("backup_dir"))

    def console_log(self) -> Path:
        return self.env.data_dir / "console" / "console.log"

    def tz(self) -> ZoneInfo:
        return ZoneInfo(self.s("timezone"))

    # --- Jobs ----------------------------------------------------------------
    def run_job(self, kind: str, title: str, user: str, fn: Callable[[Job], Awaitable[Any]], exclusive: bool = True) -> Job:
        """Startet `fn` als Hintergrundjob. Muss in der Event-Loop aufgerufen werden."""
        if exclusive:
            self.ops.acquire(title)
        job = self.jobs.create(kind, title, user)

        async def runner() -> None:
            try:
                await self.jobs.execute(job, fn)
            finally:
                if exclusive:
                    self.ops.release()

        self.jobs.keep(asyncio.get_running_loop().create_task(runner()))
        return job
