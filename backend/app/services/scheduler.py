"""Zeitplaner (einmalig/wiederkehrend, Wochentage, Zeitzone Europe/Berlin) und Systemaufgaben."""
from __future__ import annotations

import asyncio
import json
import time
from datetime import date, datetime, timedelta
from typing import TYPE_CHECKING, Any
from zoneinfo import ZoneInfo

from fastapi import HTTPException

from . import backups, updates
from .players import render
from .server_control import clean_arg, validate_command

if TYPE_CHECKING:
    from ..context import Context

TASK_TYPES = {"restart", "backup", "update_check", "update_install", "message", "command"}
EXCLUSIVE = {"restart", "backup", "update_install"}


def compute_next(task: dict[str, Any], tz: ZoneInfo, now: float) -> float | None:
    """Nächster Ausführungszeitpunkt (Epoch) oder None."""
    if task["kind"] == "once":
        if task.get("last_run"):
            return None
        try:
            dt = datetime.fromisoformat(task["run_at"]).replace(tzinfo=tz)
        except (TypeError, ValueError):
            return None
        return dt.timestamp() if dt.timestamp() > now else None
    days = task["weekdays"] if isinstance(task["weekdays"], list) else json.loads(task["weekdays"] or "[]")
    if not days:
        return None
    hh, mm = (int(x) for x in task["time_of_day"].split(":"))
    start = datetime.fromtimestamp(now, tz).date()
    for offset in range(0, 8):
        d: date = start + timedelta(days=offset)
        if d.weekday() in days:
            cand = datetime(d.year, d.month, d.day, hh, mm, tzinfo=tz)
            if cand.timestamp() > now:
                return cand.timestamp()
    return None


def validate_task(data: dict[str, Any]) -> dict[str, Any]:
    if data.get("type") not in TASK_TYPES:
        raise HTTPException(400, "Unbekannter Aufgabentyp.")
    name = clean_arg(data.get("name") or "", 80)
    if not name:
        raise HTTPException(400, "Name erforderlich.")
    kind = data.get("kind")
    if kind not in {"once", "recurring"}:
        raise HTTPException(400, "kind muss once oder recurring sein.")
    payload = data.get("payload") or {}
    if data["type"] == "message":
        payload = {"message": clean_arg(payload.get("message", ""), 300)}
        if not payload["message"]:
            raise HTTPException(400, "Nachricht erforderlich.")
    elif data["type"] == "command":
        payload = {"command": validate_command(payload.get("command", ""))}
    else:
        payload = {}
    out: dict[str, Any] = {"name": name, "type": data["type"], "kind": kind, "payload": payload,
                           "enabled": bool(data.get("enabled", True)), "run_at": None, "time_of_day": None, "weekdays": []}
    if kind == "once":
        try:
            datetime.fromisoformat(str(data.get("run_at")))
        except ValueError as exc:
            raise HTTPException(400, "run_at: Format YYYY-MM-DDTHH:MM erwartet.") from exc
        out["run_at"] = str(data["run_at"])[:16]
    else:
        tod = str(data.get("time_of_day", ""))
        try:
            h, m = tod.split(":")
            assert 0 <= int(h) <= 23 and 0 <= int(m) <= 59
        except (ValueError, AssertionError) as exc:
            raise HTTPException(400, "time_of_day: Format HH:MM erwartet.") from exc
        days = data.get("weekdays")
        if not isinstance(days, list) or not days or not all(isinstance(d, int) and 0 <= d <= 6 for d in days):
            raise HTTPException(400, "weekdays: Liste mit Werten 0 (Mo) bis 6 (So) erforderlich.")
        out["time_of_day"], out["weekdays"] = f"{int(h):02d}:{int(m):02d}", sorted(set(days))
    return out


def save_task(ctx: "Context", data: dict[str, Any], task_id: int | None = None) -> int:
    t = validate_task(data)
    row = {**t, "last_run": None}
    nxt = compute_next(row, ctx.tz(), time.time()) if t["enabled"] else None
    args = (t["name"], t["type"], json.dumps(t["payload"]), t["kind"], t["run_at"], t["time_of_day"], json.dumps(t["weekdays"]),
            1 if t["enabled"] else 0, nxt)
    if task_id is None:
        return ctx.db.insert(
            "INSERT INTO tasks(name,type,payload,kind,run_at,time_of_day,weekdays,enabled,next_run,created_at) VALUES(?,?,?,?,?,?,?,?,?,?)",
            (*args, time.time()))
    if not ctx.db.one("SELECT id FROM tasks WHERE id=?", (task_id,)):
        raise HTTPException(404, "Aufgabe nicht gefunden.")
    ctx.db.execute(
        "UPDATE tasks SET name=?,type=?,payload=?,kind=?,run_at=?,time_of_day=?,weekdays=?,enabled=?,next_run=?,last_run=NULL WHERE id=?",
        (*args, task_id))
    return task_id


def list_tasks(ctx: "Context") -> list[dict[str, Any]]:
    rows = ctx.db.query("SELECT * FROM tasks ORDER BY id")
    for r in rows:
        r["payload"], r["weekdays"] = json.loads(r["payload"]), json.loads(r["weekdays"])
        last = ctx.db.one("SELECT status, message, started FROM task_runs WHERE task_id=? ORDER BY id DESC LIMIT 1", (r["id"],))
        r["last"] = last
    return rows


async def run_task(ctx: "Context", task: dict[str, Any], manual: bool = False) -> tuple[str, str]:
    """Führt eine Aufgabe aus und protokolliert den Verlauf. Gibt (status, message) zurück."""
    payload = json.loads(task["payload"]) if isinstance(task["payload"], str) else task["payload"]
    ttype = task["type"]
    run_id = ctx.db.insert("INSERT INTO task_runs(task_id,started,status) VALUES(?,?, 'running')", (task["id"], time.time()))
    exclusive = ttype in EXCLUSIVE
    status, message = "ok", ""
    try:
        if exclusive:
            ctx.ops.acquire(f"Aufgabe: {task['name']}")
        try:
            job = ctx.jobs.create("task", f"Aufgabe: {task['name']}", "scheduler" if not manual else "manual")

            async def work(j) -> Any:
                if ttype == "restart":
                    await ctx.server.restart(j.add)
                    ctx.settings.set_state("desired_running", True)
                elif ttype == "backup":
                    await backups.create_backup(ctx, j, origin="auto" if not manual else "manual", kind="full")
                elif ttype == "update_check":
                    info = await asyncio.to_thread(updates.check_remote, ctx)
                    j.add(f"Installiert {info['installed']}, verfügbar {info['remote']}")
                elif ttype == "update_install":
                    await updates.run_update(ctx, j)
                elif ttype == "message":
                    await ctx.server.send_command(render(ctx, "cmd_say", message=payload["message"]))
                elif ttype == "command":
                    await ctx.server.send_command(payload["command"])

            await ctx.jobs.execute(job, work)
            status = "ok" if job.status == "done" else "error"
            message = job.error or (job.lines[-1] if job.lines else "")
        finally:
            if exclusive:
                ctx.ops.release()
    except HTTPException as exc:  # z. B. andere Operation aktiv
        status, message = "skipped", str(exc.detail)
    ctx.db.execute("UPDATE task_runs SET finished=?, status=?, message=? WHERE id=?", (time.time(), status, message[:500], run_id))
    last = time.time()
    fresh = {**task, "last_run": last, "weekdays": json.loads(task["weekdays"]) if isinstance(task["weekdays"], str) else task["weekdays"]}
    nxt = compute_next(fresh, ctx.tz(), last) if task["enabled"] else None
    enabled = 0 if task["kind"] == "once" and not manual else task["enabled"]
    ctx.db.execute("UPDATE tasks SET last_run=?, last_status=?, next_run=?, enabled=? WHERE id=?",
                   (last, status, nxt if not manual or task["kind"] == "recurring" else task.get("next_run"), enabled, task["id"]))
    return status, message


async def system_tick(ctx: "Context") -> None:
    """Tägliches Auto-Backup und automatische Updates (aus den Panel-Einstellungen)."""
    now = datetime.now(ctx.tz())
    if ctx.s("backup_daily_enabled"):
        hh, mm = (int(x) for x in ctx.s("backup_daily_time").split(":"))
        due = now.replace(hour=hh, minute=mm, second=0, microsecond=0)
        today = now.strftime("%Y-%m-%d")
        if now >= due and ctx.settings.get_state("auto_backup_day") != today and not ctx.ops.current:
            ctx.settings.set_state("auto_backup_day", today)
            await run_task(ctx, {"id": _system_task(ctx, "Tägliches Backup", "backup"), "type": "backup", "name": "Tägliches Backup",
                                 "payload": "{}", "weekdays": "[]", "kind": "recurring", "enabled": 0}, manual=False)
    last_check = (ctx.update_cache or {}).get("checked_at", 0)
    if ctx.s("update_auto_check") and time.time() - last_check > 6 * 3600 and not ctx.ops.current:
        try:
            info = await asyncio.to_thread(updates.check_remote, ctx)
            if info["available"] and ctx.s("update_auto_install"):
                await run_task(ctx, {"id": _system_task(ctx, "Automatisches Update", "update_install"), "type": "update_install",
                                     "name": "Automatisches Update", "payload": "{}", "weekdays": "[]", "kind": "recurring", "enabled": 0})
        except HTTPException:
            ctx.update_cache = {**(ctx.update_cache or {}), "checked_at": time.time()}


def _system_task(ctx: "Context", name: str, ttype: str) -> int:
    """Interne Pseudo-Aufgabe (deaktiviert), damit der Verlauf in task_runs gespeichert werden kann."""
    row = ctx.db.one("SELECT id FROM tasks WHERE name=? AND type=? AND kind='system'", (name, ttype))
    if row:
        return row["id"]
    return ctx.db.insert("INSERT INTO tasks(name,type,payload,kind,enabled,created_at) VALUES(?,?, '{}', 'system', 0, ?)", (name, ttype, time.time()))


async def run(ctx: "Context") -> None:
    ctx.db.execute("UPDATE tasks SET next_run=NULL WHERE kind='once' AND last_run IS NOT NULL")
    for r in ctx.db.query("SELECT * FROM tasks WHERE enabled=1 AND kind!='system'"):
        r["weekdays"] = json.loads(r["weekdays"])
        ctx.db.execute("UPDATE tasks SET next_run=? WHERE id=?", (compute_next(r, ctx.tz(), time.time()), r["id"]))
    while True:
        try:
            now = time.time()
            for task in ctx.db.query("SELECT * FROM tasks WHERE enabled=1 AND kind!='system' AND next_run IS NOT NULL AND next_run<=?", (now,)):
                await run_task(ctx, task)
            await system_tick(ctx)
        except Exception:  # noqa: BLE001
            pass
        await asyncio.sleep(15)
