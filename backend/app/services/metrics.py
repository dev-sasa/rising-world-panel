"""System- und Prozessmetriken (getrennt: gesamtes Linux-System vs. Gameserver-Prozess)."""
from __future__ import annotations

import asyncio
import socket
import time
from typing import TYPE_CHECKING, Any

import psutil

if TYPE_CHECKING:
    from ..context import Context

_primed: dict[int, psutil.Process] = {}


def _disk(path: str) -> dict[str, Any]:
    try:
        du = psutil.disk_usage(path)
        return {"total": du.total, "used": du.used, "free": du.free, "percent": du.percent, "path": path}
    except OSError:
        return {"total": 0, "used": 0, "free": 0, "percent": 0, "path": path}


def sample(ctx: "Context") -> dict[str, Any]:
    vm = psutil.virtual_memory()
    out: dict[str, Any] = {
        "system": {"cpu": psutil.cpu_percent(interval=None), "ram_percent": vm.percent, "ram_used": vm.used, "ram_total": vm.total,
                   "cpus": psutil.cpu_count(logical=True), "disk": _disk(str(ctx.server_dir()))},
        "process": None,
    }
    proc = ctx.server.find_process()
    if proc:
        try:
            procs = ctx.server.process_tree(proc)
            cached = []
            for p in procs:
                known = _primed.get(p.pid)
                if known is None or known.create_time() != p.create_time():
                    p.cpu_percent(None)  # erste Messung initialisieren
                    _primed[p.pid] = p
                    known = p
                cached.append(known)
            cpu = sum(p.cpu_percent(None) for p in cached)
            rss = sum(p.memory_info().rss for p in procs if p.is_running())
            out["process"] = {
                "pid": proc.pid, "cpu": round(cpu / max(1, psutil.cpu_count() or 1), 1), "cpu_raw": round(cpu, 1),
                "ram": rss, "ram_percent": round(rss / vm.total * 100, 1) if vm.total else 0, "threads": proc.num_threads(),
            }
        except psutil.Error:
            out["process"] = None
    return out


def local_ip() -> str:
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("192.0.2.1", 9))  # kein Paket wird gesendet; ermittelt nur die Route
            return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"


def port_open(port: int, host: str = "127.0.0.1") -> bool:
    try:
        with socket.create_connection((host, port), timeout=0.5):
            return True
    except OSError:
        return False


def record(ctx: "Context") -> None:
    from .players import online_count

    m = sample(ctx)
    proc = m["process"] or {}
    ctx.db.execute(
        "INSERT OR REPLACE INTO metrics(ts,sys_cpu,sys_ram,proc_cpu,proc_ram,proc_ram_mb,players) VALUES(?,?,?,?,?,?,?)",
        (time.time(), m["system"]["cpu"], m["system"]["ram_percent"], proc.get("cpu"), proc.get("ram_percent"),
         (proc.get("ram") or 0) / 1048576 if proc else None, online_count(ctx)),
    )
    ctx.db.execute("DELETE FROM metrics WHERE ts < ?", (time.time() - 86400,))


def history(ctx: "Context", minutes: int) -> list[dict[str, Any]]:
    since = time.time() - max(1, min(minutes, 1440)) * 60
    return ctx.db.query("SELECT * FROM metrics WHERE ts >= ? ORDER BY ts", (since,))


async def run(ctx: "Context", interval: int = 15) -> None:
    psutil.cpu_percent(None)
    while True:
        try:
            await asyncio.to_thread(record, ctx)
        except Exception:  # noqa: BLE001
            pass
        await asyncio.sleep(interval)
