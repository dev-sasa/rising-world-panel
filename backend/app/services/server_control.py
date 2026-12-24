"""Start/Stop/Neustart des Rising-World-Servers über tmux, Prozessüberwachung, Crash-Wiederanlauf."""
from __future__ import annotations

import asyncio
import os
import re
import shlex
import signal
import time
from typing import TYPE_CHECKING, Any

import psutil
from fastapi import HTTPException

from .tmux import TmuxError

if TYPE_CHECKING:
    from ..context import Context

_CTRL = re.compile(r"[\x00-\x1f\x7f]")
MAX_CMD_LEN = 500


def clean_arg(value: str, maxlen: int = 200) -> str:
    """Bereinigt einen Wert, der in eine Befehlsvorlage eingesetzt wird (einzeilig, ohne Steuerzeichen)."""
    return _CTRL.sub(" ", str(value)).strip()[:maxlen]


def validate_command(cmd: str) -> str:
    if not isinstance(cmd, str):
        raise HTTPException(400, "Befehl muss Text sein.")
    cmd = cmd.strip()
    if not cmd:
        raise HTTPException(400, "Leerer Befehl.")
    if len(cmd) > MAX_CMD_LEN:
        raise HTTPException(400, f"Befehl zu lang (max. {MAX_CMD_LEN} Zeichen).")
    if _CTRL.search(cmd):
        raise HTTPException(400, "Steuerzeichen und Zeilenumbrüche sind nicht erlaubt.")
    return cmd


class ServerControl:
    WATCH_TICKS = 16  # Beobachtung nach dem Start in 0,5-s-Schritten (Tests verkürzen das)
    def __init__(self, ctx: "Context") -> None:
        self.ctx = ctx
        self.phase: str | None = None  # starting | stopping | updating | restarting
        self.ready_for: float | None = None  # create_time des Prozesses, für den "ready" gesehen wurde
        self.crash_times: list[float] = []

    # --- Statusermittlung --------------------------------------------------------
    def find_process(self) -> psutil.Process | None:
        binary = self.ctx.s("server_binary")
        sdir = os.path.normcase(os.path.realpath(self.ctx.server_dir()))
        for proc in psutil.process_iter(["pid", "name", "cmdline", "cwd"]):
            try:
                cmd = proc.info.get("cmdline") or []
                if not cmd or os.path.basename(cmd[0]) != binary:
                    continue
                cwd = proc.info.get("cwd")
                exe_dir = os.path.dirname(os.path.realpath(cmd[0])) if os.path.isabs(cmd[0]) else None
                where = cwd or exe_dir
                if where and not os.path.normcase(os.path.realpath(where)).startswith(sdir):
                    continue  # gleichnamiger Prozess in anderem Verzeichnis
                return proc
            except (psutil.NoSuchProcess, psutil.AccessDenied, OSError):
                continue
        return None

    def process_tree(self, proc: psutil.Process) -> list[psutil.Process]:
        try:
            return [proc, *proc.children(recursive=True)]
        except psutil.Error:
            return [proc]

    def status(self) -> dict[str, Any]:
        proc = self.find_process()
        session = self.ctx.tmux.has_session(self.ctx.s("tmux_session"))
        info: dict[str, Any] = {"pid": None, "started_at": None, "uptime": None, "tmux_session": session, "phase": self.phase}
        if proc:
            try:
                created = proc.create_time()
            except psutil.Error:
                created = time.time()
            info.update(pid=proc.pid, started_at=created, uptime=max(0, time.time() - created))
            if self.phase in {"stopping", "updating", "restarting"}:
                state = {"updating": "updating"}.get(self.phase, "stopping")
            elif self.ready_for == created or time.time() - created > 180:
                state = "online"
            else:
                state = "starting"
        else:
            state = {"starting": "starting", "updating": "updating", "restarting": "starting"}.get(self.phase or "", "offline")
        info["state"] = state
        return info

    def is_running(self) -> bool:
        return self.find_process() is not None

    def mark_ready(self) -> None:
        proc = self.find_process()
        if proc:
            try:
                self.ready_for = proc.create_time()
            except psutil.Error:
                pass

    # --- Aktionen (blockierend; werden per to_thread ausgeführt) -------------------
    def _start_blocking(self) -> None:
        ctx = self.ctx
        if self.find_process():
            raise HTTPException(409, "Der Server läuft bereits (Mehrfachstart verhindert).")
        sdir = ctx.server_dir()
        if not sdir.is_dir():
            raise HTTPException(400, f"Serververzeichnis nicht gefunden: {sdir}")
        script = sdir / ctx.s("start_script")
        binary = sdir / ctx.s("server_binary")
        if script.is_file():
            launch = f"bash {shlex.quote(str(script))}"
        elif binary.is_file():
            launch = shlex.quote(str(binary))
        else:
            raise HTTPException(400, f"Weder {script.name} noch {binary.name} in {sdir} gefunden.")
        name = ctx.s("tmux_session")
        console = ctx.console_log()
        console.parent.mkdir(parents=True, exist_ok=True)
        if console.exists() and console.stat().st_size > 50 * 1024 * 1024:
            console.write_bytes(b"")
        try:
            if not ctx.tmux.has_session(name):
                ctx.tmux.new_session(name, str(sdir))
            ctx.tmux.pipe_to_file(name, str(console))
            ld = ctx.s("ld_library_path")
            cmd = f"cd {shlex.quote(str(sdir))} && LD_LIBRARY_PATH={shlex.quote(ld)} {launch}"
            ctx.tmux.send_line(name, cmd)
        except TmuxError as exc:
            raise HTTPException(500, f"tmux-Fehler: {exc}") from exc
        ctx.settings.set_state("desired_running", True)

    def _stop_blocking(self, log=lambda m: None) -> None:
        ctx = self.ctx
        ctx.settings.set_state("desired_running", False)  # absichtlicher Stopp ≠ Absturz
        proc = self.find_process()
        if not proc:
            return
        timeout = int(ctx.s("stop_timeout_seconds"))
        name = ctx.s("tmux_session")
        try:
            log(f"Sende Konsolenbefehl '{ctx.s('shutdown_command')}' ...")
            ctx.tmux.send_line(name, validate_command(ctx.s("shutdown_command")))
        except (TmuxError, HTTPException) as exc:
            log(f"Konsolenbefehl nicht möglich ({exc}); verwende SIGTERM.")
        try:
            proc.wait(timeout=timeout)
            log("Server wurde sauber beendet.")
            return
        except psutil.TimeoutExpired:
            log(f"Server reagiert nach {timeout}s nicht – sende SIGTERM.")
        except psutil.NoSuchProcess:
            return
        try:
            proc.send_signal(signal.SIGTERM)
            proc.wait(timeout=30)
            return
        except psutil.TimeoutExpired:
            log("SIGTERM wirkungslos – erzwinge Beendigung (SIGKILL).")
            proc.kill()
            proc.wait(timeout=15)
        except psutil.NoSuchProcess:
            return

    def _kill_blocking(self) -> None:
        self.ctx.settings.set_state("desired_running", False)
        proc = self.find_process()
        if proc:
            for child in proc.children(recursive=True):
                try:
                    child.kill()
                except psutil.Error:
                    pass
            proc.kill()
            proc.wait(timeout=15)

    def _ports_busy(self) -> bool:
        """True, wenn auf den Server-Ports noch Sockets (auch TIME_WAIT nach dem Stopp) hängen."""
        ports = {int(self.ctx.s(k)) for k in ("game_port", "query_port", "rcon_port")}
        try:
            return any(c.laddr and c.laddr.port in ports and c.status in ("LISTEN", "TIME_WAIT", "CLOSE_WAIT", "FIN_WAIT1", "FIN_WAIT2")
                       for c in psutil.net_connections(kind="tcp"))
        except (psutil.Error, OSError):
            return False  # nicht prüfbar → nicht blockieren

    def _console_size(self) -> int:
        try:
            return self.ctx.console_log().stat().st_size
        except OSError:
            return 0

    def _console_since(self, offset: int) -> str:
        """Konsolenausgabe seit `offset` (nur der eigene Startversuch, keine alten Fehler)."""
        try:
            path = self.ctx.console_log()
            size = path.stat().st_size
            if size < offset:  # Datei wurde gekürzt
                offset = 0
            with open(path, "rb") as fh:
                fh.seek(max(offset, size - 65536))
                return fh.read().decode("utf-8", "replace")
        except OSError:
            return ""

    @staticmethod
    def _error_summary(text: str) -> str:
        lines = [ln.strip() for ln in text.splitlines() if "[ERROR]" in ln or "Exception" in ln or "Exit (" in ln]
        return " | ".join(lines[-3:])[:400]

    async def start(self, log=lambda m: None) -> None:
        self.phase = "starting"
        try:
            await self._start_watched(log)
        finally:
            self.phase = None

    async def _start_watched(self, log) -> None:
        """Startet den Server und überwacht die ersten Sekunden. Bricht er sofort ab (z. B. weil ein Port nach dem
        vorherigen Stopp noch belegt ist), wird der Grund gemeldet; bei 'Address already in use' wird bis zu 3x versucht."""
        if True:
            attempts = 3
            for attempt in range(1, attempts + 1):
                log("Starte Server ..." if attempt == 1 else f"Starte Server erneut (Versuch {attempt}/{attempts}) ...")
                offset = self._console_size()
                await asyncio.to_thread(self._start_blocking)
                for _ in range(20):  # warten, bis der Prozess erscheint
                    await asyncio.sleep(0.5)
                    if self.find_process():
                        break
                else:
                    raise HTTPException(500, "Der Serverprozess ist nach dem Start nicht erschienen. Prüfe die tmux-Sitzung/Logs.")
                died = False
                for _ in range(self.WATCH_TICKS):  # ca. 8 s beobachten: Startfehler passieren meist in den ersten Sekunden
                    await asyncio.sleep(0.5)
                    if not self.find_process():
                        died = True
                        break
                if not died:
                    log("Prozess läuft; warte auf Bereitschaftsmeldung des Servers (Status: Startet).")
                    return
                text = self._console_since(offset)
                summary = self._error_summary(text)
                if "Address already in use" in text and attempt < attempts:
                    log("Ein Port ist noch belegt (Address already in use) – warte, bis er frei ist (max. 90 s) ...")
                    waited = 0
                    while waited < 90 and await asyncio.to_thread(self._ports_busy):
                        await asyncio.sleep(3)
                        waited += 3
                    log(f"Ports frei nach {waited} s." if waited < 90 else "Ports weiterhin belegt – versuche es trotzdem.")
                    continue
                self.ctx.settings.set_state("desired_running", False)  # kein Endlos-Wiederanlauf bei Startfehler
                raise HTTPException(500, "Der Server hat sich direkt nach dem Start beendet." + (f" Letzte Fehler: {summary}" if summary else " Siehe Konsole/Logs."))

    async def stop(self, log=lambda m: None) -> None:
        self.phase = "stopping"
        try:
            await asyncio.to_thread(self._stop_blocking, log)
        finally:
            self.phase = None
            self.ready_for = None

    async def restart(self, log=lambda m: None) -> None:
        self.phase = "restarting"
        try:
            await asyncio.to_thread(self._stop_blocking, log)
            self.ready_for = None
            await self._start_watched(log)
            log("Neustart ausgelöst.")
        finally:
            self.phase = None

    async def kill(self) -> None:
        self.phase = "stopping"
        try:
            await asyncio.to_thread(self._kill_blocking)
        finally:
            self.phase = None
            self.ready_for = None

    async def console_shutdown(self) -> None:
        """Nur der kontrollierte Konsolenbefehl (kein SIGTERM-Fallback)."""
        if not self.find_process():
            raise HTTPException(409, "Der Server läuft nicht.")
        self.ctx.settings.set_state("desired_running", False)
        await self.send_command(self.ctx.s("shutdown_command"))

    async def send_command(self, cmd: str) -> None:
        cmd = validate_command(cmd)
        if not self.find_process():
            raise HTTPException(409, "Der Server läuft nicht – Befehl nicht gesendet.")
        try:
            await asyncio.to_thread(self.ctx.tmux.send_line, self.ctx.s("tmux_session"), cmd)
        except TmuxError as exc:
            raise HTTPException(502, f"Befehl konnte nicht an tmux gesendet werden: {exc}") from exc

    # --- Watchdog -------------------------------------------------------------------
    async def watchdog_tick(self) -> str | None:
        ctx = self.ctx
        if not ctx.s("auto_restart_on_crash") or self.phase or ctx.ops.current:
            return None
        if not ctx.settings.get_state("desired_running", False) or self.find_process():
            return None
        now = time.time()
        self.crash_times = [t for t in self.crash_times if now - t < 600]
        if len(self.crash_times) >= 3:
            ctx.settings.set_state("desired_running", False)
            return "Wiederanlauf aufgegeben: 3 Abstürze innerhalb von 10 Minuten."
        self.crash_times.append(now)
        try:
            await self.start()
            return "Absturz erkannt – Server automatisch neu gestartet."
        except HTTPException as exc:
            return f"Automatischer Wiederanlauf fehlgeschlagen: {exc.detail}"
