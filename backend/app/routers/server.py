"""Dashboard, Serversteuerung, Konsole (REST + WebSocket), Jobs und Panel-Einstellungen."""
from __future__ import annotations

import asyncio
import re
import time
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, PlainTextResponse
from pydantic import BaseModel, Field

from ..auth_service import RANK
from ..context import Context
from ..deps import CurrentUser, get_ctx, log, require, ws_user
from ..paths import PathError, check_name
from ..services import metrics, players, updates, worlds
from ..services.logwatch import clean_line, level_of
from ..services.properties import read_props
from ..services.server_control import validate_command
from ..settings_store import SPECS

router = APIRouter(prefix="/api")


def _props(ctx: Context) -> dict[str, str]:
    try:
        return read_props(ctx.props_path()).as_dict()
    except FileNotFoundError:
        return {}


def _version(ctx: Context) -> str | None:
    """Spielversion aus der Konsolenaufzeichnung/den Logs (Best-Effort); sonst None."""
    rx = re.compile(r"(?i)(?:rising world|server).{0,40}?v?(\d+\.\d+\.\d+(?:\.\d+)?(?:\s*\(\d+\))?)")
    texts = [e["text"] for e in ctx.logwatch.snapshot(3000)[:400]]
    for t in texts:
        if m := rx.search(t):
            return m.group(1)
    return None


@router.get("/dashboard")
async def dashboard(user: CurrentUser = Depends(require("observer")), ctx: Context = Depends(get_ctx)):
    st = ctx.server.status()
    if st["state"] == "offline":
        players.reset_online_if_offline(ctx)
    props = _props(ctx)
    m = await asyncio.to_thread(metrics.sample, ctx)
    inst = await asyncio.to_thread(updates.installed_info, ctx)
    ports = {"game": int(props.get("Server_Port") or ctx.s("game_port")), "query": ctx.s("query_port"), "rcon": int(props.get("RCON_Port") or ctx.s("rcon_port")),
             "rcon_enabled": (props.get("RCON_Enabled", "False").lower() == "true")}
    ip = props.get("Server_IP") or await asyncio.to_thread(metrics.local_ip)
    cache = ctx.update_cache or {}
    return {
        "status": st, "operation": ctx.ops.current,
        "server": {"name": props.get("Server_Name"), "world": props.get("World_Name"), "max_players": int(props.get("Settings_MaxPlayers") or 0) or None,
                   "ip": ip, "ports": ports, "version": _version(ctx), "buildid": inst.get("buildid"), "branch": inst.get("branch"),
                   "config_found": bool(props)},
        "players_online": players.online_count(ctx),
        "ports_reachable": {"query": await asyncio.to_thread(metrics.port_open, int(ctx.s("query_port")))},
        "system": m["system"], "process": m["process"],
        "last_backup": ctx.settings.get_state("last_backup"),
        "update": {"available": cache.get("available"), "installed": cache.get("installed") or inst.get("buildid"),
                   "remote": cache.get("remote"), "checked_at": cache.get("checked_at")},
        "tmux_available": ctx.tmux.available(),
    }


@router.get("/metrics/history")
def metrics_history(minutes: int = 60, user: CurrentUser = Depends(require("observer")), ctx: Context = Depends(get_ctx)):
    return metrics.history(ctx, minutes)


# --- Serversteuerung ------------------------------------------------------------------
@router.get("/server/status")
def server_status(user: CurrentUser = Depends(require("observer")), ctx: Context = Depends(get_ctx)):
    return {**ctx.server.status(), "operation": ctx.ops.current}


@router.post("/server/{action}")
async def server_action(action: str, user: CurrentUser = Depends(require("admin")), ctx: Context = Depends(get_ctx)):
    if action not in {"start", "stop", "restart", "shutdown", "kill"}:
        raise HTTPException(404, "Unbekannte Aktion.")
    if action == "start" and ctx.server.is_running():
        raise HTTPException(409, "Der Server läuft bereits.")
    if action in {"stop", "restart", "shutdown"} and not ctx.server.is_running() and action != "restart":
        raise HTTPException(409, "Der Server läuft nicht.")
    log(ctx, user, f"server.{action}")

    async def work(job):
        if action == "start":
            await ctx.server.start(job.add)
        elif action == "stop":
            await ctx.server.stop(job.add)
        elif action == "restart":
            await ctx.server.restart(job.add)
            ctx.settings.set_state("desired_running", True)
        elif action == "shutdown":
            job.add(f"Sende '{ctx.s('shutdown_command')}' an die Konsole ...")
            await ctx.server.console_shutdown()
        elif action == "kill":
            await ctx.server.kill()

    return ctx.run_job("server", f"Server: {action}", user.username, work).to_dict()


# --- Jobs -----------------------------------------------------------------------------
@router.get("/jobs")
def jobs_list(user: CurrentUser = Depends(require("observer")), ctx: Context = Depends(get_ctx)):
    return [j.to_dict(tail=5) for j in ctx.jobs.list()]


@router.get("/jobs/{job_id}")
def jobs_get(job_id: str, user: CurrentUser = Depends(require("observer")), ctx: Context = Depends(get_ctx)):
    job = ctx.jobs.get(job_id)
    if not job:
        raise HTTPException(404, "Job nicht gefunden.")
    return job.to_dict(tail=500)


# --- Konsole --------------------------------------------------------------------------
class CommandBody(BaseModel):
    command: str = Field(max_length=600)


@router.post("/console/command")
async def console_command(body: CommandBody, user: CurrentUser = Depends(require("moderator")), ctx: Context = Depends(get_ctx)):
    cmd = validate_command(body.command)
    if RANK[user.role] < RANK["admin"]:
        allowed = {c.lower() for c in ctx.s("moderator_commands")}
        if cmd.split()[0].lower() not in allowed:
            log(ctx, user, "console.command", cmd, "abgelehnt (Moderator)", ok=False)
            raise HTTPException(403, f"Moderatoren dürfen nur folgende Befehle senden: {', '.join(sorted(allowed))}")
    await ctx.server.send_command(cmd)
    log(ctx, user, "console.command", cmd)
    return {"ok": True}


@router.get("/console/history")
def console_history(lines: int = 500, user: CurrentUser = Depends(require("observer")), ctx: Context = Depends(get_ctx)):
    snap = ctx.logwatch.snapshot(max(1, min(lines, 3000)))
    if not snap and ctx.server.is_running():
        try:
            text = ctx.tmux.capture(ctx.s("tmux_session"), lines)
            snap = [{"ts": None, "text": clean_line(t), "level": level_of(t)} for t in text.splitlines() if t.strip()]
        except Exception:  # noqa: BLE001
            snap = []
    return snap


@router.get("/console/download")
def console_download(user: CurrentUser = Depends(require("moderator")), ctx: Context = Depends(get_ctx)):
    p = ctx.console_log()
    if not p.is_file():
        raise HTTPException(404, "Noch keine Konsolenaufzeichnung vorhanden.")
    return FileResponse(p, filename="console.log", media_type="text/plain")


def _log_file(ctx: Context, name: str) -> Path:
    try:
        check_name(name.replace("_", "-"), "Logname")
    except PathError as exc:
        raise HTTPException(400, str(exc)) from exc
    p = ctx.logs_dir() / name
    if not p.is_file() or p.is_symlink():
        raise HTTPException(404, "Logdatei nicht gefunden.")
    return p


@router.get("/console/logs")
def console_logs(user: CurrentUser = Depends(require("moderator")), ctx: Context = Depends(get_ctx)):
    d = ctx.logs_dir()
    if not d.is_dir():
        return []
    files = [p for p in d.iterdir() if p.is_file() and not p.is_symlink()]
    return [{"name": p.name, "size": p.stat().st_size, "modified": p.stat().st_mtime} for p in sorted(files, key=lambda p: p.stat().st_mtime, reverse=True)]


@router.get("/console/logs/{name}")
def console_log_view(name: str, tail_kb: int = 256, user: CurrentUser = Depends(require("moderator")), ctx: Context = Depends(get_ctx)):
    p = _log_file(ctx, name)
    size = p.stat().st_size
    with open(p, "rb") as fh:
        fh.seek(max(0, size - max(1, min(tail_kb, 4096)) * 1024))
        text = fh.read().decode("utf-8", "replace")
    return PlainTextResponse(text)


@router.get("/console/logs/{name}/download")
def console_log_download(name: str, user: CurrentUser = Depends(require("moderator")), ctx: Context = Depends(get_ctx)):
    return FileResponse(_log_file(ctx, name), filename=name, media_type="text/plain")


@router.websocket("/ws/console")
async def ws_console(ws: WebSocket):
    user = ws_user(ws, "observer")
    if not user:
        await ws.close(code=4401)
        return
    ctx: Context = ws.app.state.ctx
    await ws.accept()
    q = ctx.logwatch.subscribe()
    try:
        await ws.send_json({"type": "snapshot", "lines": ctx.logwatch.snapshot(500)})
        while True:
            try:
                entry = await asyncio.wait_for(q.get(), timeout=20)
                await ws.send_json({"type": "line", **entry})
            except asyncio.TimeoutError:
                await ws.send_json({"type": "ping", "ts": time.time()})
    except (WebSocketDisconnect, RuntimeError):
        pass
    finally:
        ctx.logwatch.unsubscribe(q)


# --- Panel-Einstellungen -----------------------------------------------------------------
@router.get("/settings")
def settings_get(user: CurrentUser = Depends(require("admin")), ctx: Context = Depends(get_ctx)):
    return {"values": ctx.settings.all(), "specs": [{"key": s.key, "kind": s.kind, "group": s.group, "options": s.options} for s in SPECS],
            "env": {"port": ctx.env.port, "host": ctx.env.host, "data_dir": str(ctx.env.data_dir)}}


class SettingsBody(BaseModel):
    values: dict[str, Any]


@router.put("/settings")
def settings_put(body: SettingsBody, user: CurrentUser = Depends(require("owner")), ctx: Context = Depends(get_ctx)):
    try:
        data = ctx.settings.update(body.values)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    log(ctx, user, "settings.update", ", ".join(body.values))
    return {"values": data}
