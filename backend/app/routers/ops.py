"""Backups, Updates, Zeitplaner und Dateimanager."""
from __future__ import annotations

import asyncio
import time
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, PlainTextResponse
from pydantic import BaseModel, Field

from ..context import Context
from ..deps import CurrentUser, get_ctx, log, require
from ..services import backups, filemanager, scheduler, updates
from .game import save_upload

router = APIRouter(prefix="/api")


# ===== Backups ================================================================================
@router.get("/backups")
def backups_list(user: CurrentUser = Depends(require("admin")), ctx: Context = Depends(get_ctx)):
    return {"backups": backups.list_backups(ctx), "dir": str(ctx.backup_dir()), "mode": ctx.s("backup_mode")}


class BackupBody(BaseModel):
    kind: str = "full"
    include_plugins: bool | None = None
    note: str = Field(default="", max_length=200)


@router.post("/backups")
async def backups_create(b: BackupBody, user: CurrentUser = Depends(require("admin")), ctx: Context = Depends(get_ctx)):
    async def work(job):
        return await backups.create_backup(ctx, job, origin="manual", kind=b.kind, include_plugins=b.include_plugins, note=b.note)

    log(ctx, user, "backup.create", b.kind)
    return ctx.run_job("backup", f"Backup ({b.kind})", user.username, work).to_dict()


@router.get("/backups/{bid}/download")
def backups_download(bid: int, user: CurrentUser = Depends(require("admin")), ctx: Context = Depends(get_ctx)):
    row, path = backups.get_backup(ctx, bid)
    log(ctx, user, "backup.download", row["filename"])
    return FileResponse(path, filename=row["filename"], media_type="application/gzip")


@router.post("/backups/{bid}/verify")
async def backups_verify(bid: int, user: CurrentUser = Depends(require("admin")), ctx: Context = Depends(get_ctx)):
    return await asyncio.to_thread(backups.verify_backup, ctx, bid)


class RestoreBody(BaseModel):
    world: bool = True
    config: bool = False
    plugins: bool = False
    confirm: bool = False


@router.post("/backups/{bid}/restore")
async def backups_restore(bid: int, b: RestoreBody, user: CurrentUser = Depends(require("admin")), ctx: Context = Depends(get_ctx)):
    if not b.confirm:
        raise HTTPException(400, "Bestätigung erforderlich.")
    if not (b.world or b.config or b.plugins):
        raise HTTPException(400, "Nichts zum Wiederherstellen ausgewählt.")
    backups.get_backup(ctx, bid)

    async def work(job):
        return await backups.restore_backup(ctx, job, bid, restore_world=b.world, restore_config=b.config, restore_plugins=b.plugins)

    log(ctx, user, "backup.restore", str(bid))
    return ctx.run_job("restore", "Wiederherstellung", user.username, work).to_dict()


@router.delete("/backups/{bid}")
def backups_delete(bid: int, user: CurrentUser = Depends(require("admin")), ctx: Context = Depends(get_ctx)):
    backups.delete_backup(ctx, bid)
    log(ctx, user, "backup.delete", str(bid))
    return {"ok": True}


# ===== Updates =================================================================================
@router.get("/updates")
def updates_status(user: CurrentUser = Depends(require("admin")), ctx: Context = Depends(get_ctx)):
    return {"installed": updates.installed_info(ctx), "check": ctx.update_cache or None, "logs": updates.list_update_logs(ctx),
            "steamcmd_found": Path(ctx.s("steamcmd_path")).is_file(), "app_id": ctx.s("steam_app_id"), "branch": ctx.s("steam_branch") or "public"}


@router.post("/updates/check")
async def updates_check(user: CurrentUser = Depends(require("admin")), ctx: Context = Depends(get_ctx)):
    log(ctx, user, "update.check")
    return await asyncio.to_thread(updates.check_remote, ctx)


class UpdateBody(BaseModel):
    validate_files: bool = False
    backup_first: bool | None = None


@router.post("/updates/install")
async def updates_install(b: UpdateBody, user: CurrentUser = Depends(require("admin")), ctx: Context = Depends(get_ctx)):
    async def work(job):
        return await updates.run_update(ctx, job, validate=b.validate_files, backup_first=b.backup_first)

    log(ctx, user, "update.install", "validate" if b.validate_files else "")
    return ctx.run_job("update", "Server-Update" + (" (Validierung)" if b.validate_files else ""), user.username, work).to_dict()


@router.get("/updates/logs/{name}")
def updates_log(name: str, user: CurrentUser = Depends(require("admin")), ctx: Context = Depends(get_ctx)):
    return PlainTextResponse(updates.read_update_log(ctx, name))


# ===== Zeitplaner ===============================================================================
@router.get("/tasks")
def tasks_list(user: CurrentUser = Depends(require("admin")), ctx: Context = Depends(get_ctx)):
    return {"tasks": [t for t in scheduler.list_tasks(ctx) if t["kind"] != "system"], "timezone": ctx.s("timezone"), "now": time.time()}


class TaskBody(BaseModel):
    name: str
    type: str
    kind: str
    run_at: str | None = None
    time_of_day: str | None = None
    weekdays: list[int] = []
    payload: dict = {}
    enabled: bool = True


@router.post("/tasks")
def tasks_create(b: TaskBody, user: CurrentUser = Depends(require("admin")), ctx: Context = Depends(get_ctx)):
    tid = scheduler.save_task(ctx, b.model_dump())
    log(ctx, user, "task.create", b.name)
    return {"id": tid}


@router.put("/tasks/{tid}")
def tasks_update(tid: int, b: TaskBody, user: CurrentUser = Depends(require("admin")), ctx: Context = Depends(get_ctx)):
    scheduler.save_task(ctx, b.model_dump(), tid)
    log(ctx, user, "task.update", b.name)
    return {"ok": True}


@router.delete("/tasks/{tid}")
def tasks_delete(tid: int, user: CurrentUser = Depends(require("admin")), ctx: Context = Depends(get_ctx)):
    ctx.db.execute("DELETE FROM tasks WHERE id=? AND kind!='system'", (tid,))
    log(ctx, user, "task.delete", str(tid))
    return {"ok": True}


@router.post("/tasks/{tid}/run")
async def tasks_run(tid: int, user: CurrentUser = Depends(require("admin")), ctx: Context = Depends(get_ctx)):
    task = ctx.db.one("SELECT * FROM tasks WHERE id=? AND kind!='system'", (tid,))
    if not task:
        raise HTTPException(404, "Aufgabe nicht gefunden.")
    log(ctx, user, "task.run", task["name"])
    status, message = await scheduler.run_task(ctx, task, manual=True)
    return {"status": status, "message": message}


@router.get("/tasks/{tid}/runs")
def tasks_runs(tid: int, user: CurrentUser = Depends(require("admin")), ctx: Context = Depends(get_ctx)):
    return ctx.db.query("SELECT * FROM task_runs WHERE task_id=? ORDER BY id DESC LIMIT 50", (tid,))


# ===== Dateimanager ===============================================================================
@router.get("/files/roots")
def files_roots(user: CurrentUser = Depends(require("admin")), ctx: Context = Depends(get_ctx)):
    return filemanager.roots(ctx)


@router.get("/files/list")
def files_list(root: str, path: str = "", user: CurrentUser = Depends(require("admin")), ctx: Context = Depends(get_ctx)):
    return filemanager.list_dir(ctx, root, path)


@router.get("/files/read")
def files_read(root: str, path: str, user: CurrentUser = Depends(require("admin")), ctx: Context = Depends(get_ctx)):
    return {"text": filemanager.read_text(ctx, root, path)}


class WriteBody(BaseModel):
    root: str
    path: str
    text: str


@router.put("/files/write")
def files_write(b: WriteBody, user: CurrentUser = Depends(require("admin")), ctx: Context = Depends(get_ctx)):
    filemanager.write_text(ctx, b.root, b.path, b.text)
    log(ctx, user, "file.write", f"{b.root}:{b.path}")
    return {"ok": True}


class MkdirBody(BaseModel):
    root: str
    path: str = ""
    name: str


@router.post("/files/mkdir")
def files_mkdir(b: MkdirBody, user: CurrentUser = Depends(require("admin")), ctx: Context = Depends(get_ctx)):
    filemanager.mkdir(ctx, b.root, b.path, b.name)
    log(ctx, user, "file.mkdir", f"{b.root}:{b.path}/{b.name}")
    return {"ok": True}


class RenameBody(BaseModel):
    root: str
    path: str
    new_name: str


@router.post("/files/rename")
def files_rename(b: RenameBody, user: CurrentUser = Depends(require("admin")), ctx: Context = Depends(get_ctx)):
    filemanager.rename(ctx, b.root, b.path, b.new_name)
    log(ctx, user, "file.rename", f"{b.root}:{b.path}", b.new_name)
    return {"ok": True}


class DelBody(BaseModel):
    root: str
    path: str


@router.post("/files/delete")
def files_delete(b: DelBody, user: CurrentUser = Depends(require("admin")), ctx: Context = Depends(get_ctx)):
    filemanager.delete(ctx, b.root, b.path)
    log(ctx, user, "file.delete", f"{b.root}:{b.path}")
    return {"ok": True}


@router.get("/files/download")
def files_download(root: str, path: str, user: CurrentUser = Depends(require("admin")), ctx: Context = Depends(get_ctx)):
    _, p = filemanager.resolve(ctx, root, path)
    if not p.is_file():
        raise HTTPException(404, "Datei nicht gefunden.")
    log(ctx, user, "file.download", f"{root}:{path}")
    return FileResponse(p, filename=p.name, media_type="application/octet-stream")


@router.post("/files/upload")
async def files_upload(root: str = Form(...), path: str = Form(default=""), file: UploadFile = File(...),
                       user: CurrentUser = Depends(require("admin")), ctx: Context = Depends(get_ctx)):
    from ..paths import PathError, check_name

    _, folder = filemanager.resolve(ctx, root, path)
    name = Path(file.filename or "").name
    try:
        check_name(name, "Dateiname")
    except PathError as exc:
        raise HTTPException(400, str(exc)) from exc
    if not folder.is_dir():
        raise HTTPException(404, "Zielordner nicht gefunden.")
    dst = folder / name
    if dst.is_symlink():
        raise HTTPException(400, "Ziel ist ein symbolischer Link.")
    tmp = await save_upload(ctx, file, ".upload")
    try:
        tmp.replace(dst) if tmp.parent.stat().st_dev == folder.stat().st_dev else __import__("shutil").move(str(tmp), str(dst))
    finally:
        tmp.unlink(missing_ok=True)
    log(ctx, user, "file.upload", f"{root}:{path}/{name}")
    return {"ok": True}


class ZipBody(BaseModel):
    root: str
    path: str = ""
    names: list[str]
    archive: str


@router.post("/files/zip")
def files_zip(b: ZipBody, user: CurrentUser = Depends(require("admin")), ctx: Context = Depends(get_ctx)):
    name = filemanager.zip_paths(ctx, b.root, b.path, b.names, b.archive)
    log(ctx, user, "file.zip", f"{b.root}:{b.path}", name)
    return {"archive": name}


@router.post("/files/unzip")
def files_unzip(b: DelBody, user: CurrentUser = Depends(require("admin")), ctx: Context = Depends(get_ctx)):
    n = filemanager.unzip(ctx, b.root, b.path)
    log(ctx, user, "file.unzip", f"{b.root}:{b.path}")
    return {"bytes": n}
