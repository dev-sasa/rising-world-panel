"""SteamCMD-Integration (App-ID 339010): Update-Prüfung, Update, Validierung."""
from __future__ import annotations

import asyncio
import json
import re
import subprocess
import time
from pathlib import Path
from typing import TYPE_CHECKING, Any

from fastapi import HTTPException

from . import backups
from .jobs import Job

if TYPE_CHECKING:
    from ..context import Context

_TOKEN = re.compile(r'"((?:[^"\\]|\\.)*)"|([{}])')
PROGRESS = re.compile(r"progress:\s*([0-9]+(?:\.[0-9]+)?)")


def parse_vdf(text: str) -> dict[str, Any]:
    """Minimaler Parser für Valve-KeyValues (appmanifest, app_info_print)."""
    tokens = [m.group(1) if m.group(1) is not None else m.group(2) for m in _TOKEN.finditer(text)]
    pos = 0

    def block() -> dict[str, Any]:
        nonlocal pos
        out: dict[str, Any] = {}
        while pos < len(tokens):
            tok = tokens[pos]
            if tok == "}":
                pos += 1
                return out
            key = tok
            pos += 1
            if pos >= len(tokens):
                break
            if tokens[pos] == "{":
                pos += 1
                out[key] = block()
            else:
                out[key] = tokens[pos]
                pos += 1
        return out

    return block()


def installed_info(ctx: "Context") -> dict[str, Any]:
    manifest = ctx.server_dir() / "steamapps" / f"appmanifest_{ctx.s('steam_app_id')}.acf"
    if not manifest.is_file():
        return {"buildid": None, "branch": None}
    data = parse_vdf(manifest.read_text(encoding="utf-8", errors="replace")).get("AppState", {})
    branch = data.get("UserConfig", {}).get("BetaKey") or data.get("MountedConfig", {}).get("BetaKey") or "public"
    return {"buildid": data.get("buildid"), "branch": branch, "lastupdated": data.get("LastUpdated")}


def remote_buildid_from_output(output: str, app_id: int, branch: str) -> str | None:
    marker = f'"{app_id}"'
    idx = output.find(marker)
    if idx < 0:
        return None
    data = parse_vdf(output[idx:])
    app = data.get(str(app_id), {})
    branches = app.get("depots", {}).get("branches", {})
    entry = branches.get(branch or "public") or {}
    return entry.get("buildid")


def _steamcmd(ctx: "Context") -> Path:
    p = Path(ctx.s("steamcmd_path"))
    if not p.is_file():
        raise HTTPException(400, f"SteamCMD nicht gefunden: {p}. Pfad in den Einstellungen prüfen.")
    return p


def check_remote(ctx: "Context") -> dict[str, Any]:
    app_id, branch = int(ctx.s("steam_app_id")), ctx.s("steam_branch") or "public"
    cmd = [str(_steamcmd(ctx)), "+@ShutdownOnFailedCommand", "0", "+login", "anonymous", "+app_info_update", "1",
           "+app_info_print", str(app_id), "+quit"]
    try:
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=240, shell=False)
    except subprocess.TimeoutExpired as exc:
        raise HTTPException(504, "SteamCMD hat nicht rechtzeitig geantwortet.") from exc
    remote = remote_buildid_from_output(res.stdout, app_id, branch)
    inst = installed_info(ctx)
    info = {
        "checked_at": time.time(), "installed": inst.get("buildid"), "installed_branch": inst.get("branch"),
        "remote": remote, "branch": branch,
        "available": bool(remote and inst.get("buildid") and remote != inst["buildid"]),
        "error": None if remote else "Build-ID konnte aus der SteamCMD-Ausgabe nicht gelesen werden.",
    }
    ctx.update_cache = info
    ctx.settings.set_state("update_info", info)
    return info


def _run_steamcmd(ctx: "Context", job: Job, validate: bool, logfile: Path) -> int:
    app_id, branch = int(ctx.s("steam_app_id")), ctx.s("steam_branch")
    cmd = [str(_steamcmd(ctx)), "+force_install_dir", str(ctx.server_dir()), "+login", "anonymous", "+app_update", str(app_id)]
    if branch and branch != "public":
        cmd += ["-beta", branch]
    if validate:
        cmd.append("validate")
    cmd.append("+quit")
    job.add("Starte: " + " ".join(cmd))
    logfile.parent.mkdir(parents=True, exist_ok=True)
    with open(logfile, "a", encoding="utf-8") as lf:
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, bufsize=1, shell=False,
                                encoding="utf-8", errors="replace")
        assert proc.stdout
        for raw in proc.stdout:
            line = raw.replace("\r", "").strip()
            if not line:
                continue
            lf.write(line + "\n")
            lf.flush()
            if m := PROGRESS.search(line):
                job.progress = float(m.group(1))
            job.add(line)
        return proc.wait()


async def run_update(ctx: "Context", job: Job, *, validate: bool = False, backup_first: bool | None = None,
                     origin: str = "pre-update") -> dict[str, Any]:
    _steamcmd(ctx)
    was_running = ctx.server.is_running()
    if backup_first is None:
        backup_first = bool(ctx.s("update_backup_before"))
    if was_running:
        job.add("Fahre Server kontrolliert herunter ...")
        await ctx.server.stop(job.add)
    ctx.server.phase = "updating"
    try:
        if backup_first:
            job.add("Erstelle Backup vor dem Update ...")
            await backups.create_backup(ctx, job, origin=origin, kind="full", note="Automatisches Backup vor Update", manage_server=False)
        ctx.server.phase = "updating"
        logfile = ctx.env.data_dir / "logs" / f"update-{time.strftime('%Y%m%d-%H%M%S')}.log"
        code = await asyncio.to_thread(_run_steamcmd, ctx, job, validate, logfile)
        if code != 0:
            raise HTTPException(500, f"SteamCMD wurde mit Fehlercode {code} beendet. Siehe Update-Log.")
        job.add("SteamCMD erfolgreich beendet.")
        try:
            await asyncio.to_thread(check_remote, ctx)
        except HTTPException:
            pass
    finally:
        ctx.server.phase = None
        if was_running:
            job.add("Starte Server wieder ...")
            try:
                await ctx.server.start(job.add)
            except HTTPException as exc:
                job.add(f"Wiederstart fehlgeschlagen: {exc.detail}")
    return {"installed": installed_info(ctx), "log": logfile.name}


def list_update_logs(ctx: "Context") -> list[str]:
    d = ctx.env.data_dir / "logs"
    return sorted((p.name for p in d.glob("update-*.log")), reverse=True) if d.is_dir() else []


def read_update_log(ctx: "Context", name: str, tail_bytes: int = 200_000) -> str:
    if not re.fullmatch(r"update-[0-9\-]+\.log", name):
        raise HTTPException(400, "Ungültiger Logname.")
    p = ctx.env.data_dir / "logs" / name
    if not p.is_file():
        raise HTTPException(404, "Log nicht gefunden.")
    size = p.stat().st_size
    with open(p, "rb") as fh:
        fh.seek(max(0, size - tail_bytes))
        return fh.read().decode("utf-8", "replace")


__all__ = ["parse_vdf", "installed_info", "check_remote", "run_update", "json"]
