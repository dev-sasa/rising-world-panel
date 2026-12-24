"""Spieler, server.properties, Welten und Plugins."""
from __future__ import annotations

import asyncio
import secrets
import tempfile
from pathlib import Path
from typing import Any

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from ..context import Context
from ..deps import CurrentUser, get_ctx, log, require
from ..services import avatars, players, plugins, property_schema as schema, worlds
from ..services.properties import Props, backup_config, read_props, write_atomic

router = APIRouter(prefix="/api")


async def save_upload(ctx: Context, up: UploadFile, suffix: str = "") -> Path:
    """Streamt einen Upload in eine temporäre Datei (mit Größenlimit)."""
    limit = int(ctx.s("max_upload_mb")) * 1024 * 1024
    tmpdir = ctx.env.data_dir / "uploads"
    tmpdir.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(dir=tmpdir, suffix=suffix)
    total = 0
    try:
        with open(fd, "wb") as out:
            while chunk := await up.read(1024 * 1024):
                total += len(chunk)
                if total > limit:
                    raise HTTPException(413, f"Datei überschreitet das Upload-Limit von {ctx.s('max_upload_mb')} MB.")
                out.write(chunk)
    except BaseException:
        Path(name).unlink(missing_ok=True)
        raise
    return Path(name)


# ===== Spieler ===========================================================================
@router.get("/players")
def players_list(user: CurrentUser = Depends(require("observer")), ctx: Context = Depends(get_ctx)):
    return {"players": players.list_players(ctx), "source": "log",
            "notes": ["Die Spielerliste wird aus den Serverlogs (konfigurierbare Muster) abgeleitet – es gibt keine verifizierte Rising-World-Schnittstelle dafür.",
                      "Inventar-, Positions- und Charakterverwaltung sind nicht verfügbar (erfordert ein Rising-World-Plugin)."]}


@router.get("/players/{uid}/avatar")
async def player_avatar(uid: str, user: CurrentUser = Depends(require("observer")), ctx: Context = Depends(get_ctx)):
    res = await asyncio.to_thread(avatars.lookup, ctx, uid)
    if not res:
        raise HTTPException(404, "Kein Profilbild verfügbar.")
    path, mime = res
    return FileResponse(path, media_type=mime, headers={"Cache-Control": "private, max-age=86400"})


class TargetBody(BaseModel):
    uid: str | None = Field(default=None, max_length=40)
    name: str | None = Field(default=None, max_length=64)
    reason: str = Field(default="", max_length=200)
    message: str = Field(default="", max_length=300)


def _target(b: TargetBody) -> str:
    t = (b.name or b.uid or "").strip()
    if not t:
        raise HTTPException(400, "Name oder UID erforderlich.")
    return t


@router.post("/players/kick")
async def player_kick(b: TargetBody, user: CurrentUser = Depends(require("moderator")), ctx: Context = Depends(get_ctx)):
    await ctx.server.send_command(players.render(ctx, "cmd_kick", target=_target(b), reason=b.reason))
    log(ctx, user, "player.kick", _target(b), b.reason)
    return {"ok": True}


@router.post("/players/ban")
async def player_ban(b: TargetBody, user: CurrentUser = Depends(require("moderator")), ctx: Context = Depends(get_ctx)):
    entry = b.uid or b.name or ""
    added = players.list_add(ctx, "blacklist", entry)
    warnings = []
    props = read_props(ctx.props_path()) if ctx.props_path().is_file() else None
    if props is None or (props.get("Server_UseBlacklist", "False") or "").lower() != "true":
        warnings.append("Server_UseBlacklist ist nicht aktiviert – die Sperre wirkt erst nach Aktivierung (Konfiguration → Sicherheit) und Neustart.")
    kicked = False
    if ctx.server.is_running():
        try:
            await ctx.server.send_command(players.render(ctx, "cmd_kick", target=_target(b), reason=b.reason or "gebannt"))
            kicked = True
        except HTTPException:
            pass
    log(ctx, user, "player.ban", entry, b.reason)
    return {"ok": True, "added": added, "kicked": kicked, "warnings": warnings}


@router.post("/players/unban")
def player_unban(b: TargetBody, user: CurrentUser = Depends(require("moderator")), ctx: Context = Depends(get_ctx)):
    removed = players.list_remove(ctx, "blacklist", b.uid or b.name or "")
    log(ctx, user, "player.unban", b.uid or b.name or "")
    return {"ok": True, "removed": removed}


@router.post("/players/admin/{action}")
def player_admin(action: str, b: TargetBody, user: CurrentUser = Depends(require("admin")), ctx: Context = Depends(get_ctx)):
    if action not in {"grant", "revoke"}:
        raise HTTPException(404, "Unbekannte Aktion.")
    changed = players.set_admin(ctx, b.uid or "", action == "grant")
    log(ctx, user, f"player.admin.{action}", b.uid or "")
    return {"ok": True, "changed": changed, "restart_required": ctx.server.is_running() and changed,
            "note": "Server_Admins wird vom Server beim Start gelesen."}


@router.post("/players/message")
async def player_message(b: TargetBody, user: CurrentUser = Depends(require("moderator")), ctx: Context = Depends(get_ctx)):
    if not b.message.strip():
        raise HTTPException(400, "Nachricht erforderlich.")
    if b.uid or b.name:
        cmd = players.render(ctx, "cmd_pm", target=_target(b), message=b.message)
    else:
        cmd = players.render(ctx, "cmd_say", message=b.message)
    await ctx.server.send_command(cmd)
    log(ctx, user, "player.message", b.uid or b.name or "alle", b.message[:100])
    return {"ok": True}


@router.get("/players/lists/{which}")
def list_get(which: str, user: CurrentUser = Depends(require("moderator")), ctx: Context = Depends(get_ctx)):
    return players.read_list(ctx, which)


class EntryBody(BaseModel):
    entry: str = Field(max_length=100)


@router.post("/players/lists/{which}")
def list_add(which: str, b: EntryBody, user: CurrentUser = Depends(require("moderator")), ctx: Context = Depends(get_ctx)):
    added = players.list_add(ctx, which, b.entry)
    log(ctx, user, f"{which}.add", b.entry)
    return {"added": added}


@router.delete("/players/lists/{which}")
def list_remove(which: str, entry: str, user: CurrentUser = Depends(require("moderator")), ctx: Context = Depends(get_ctx)):
    removed = players.list_remove(ctx, which, entry)
    log(ctx, user, f"{which}.remove", entry)
    return {"removed": removed}


@router.get("/players/groups")
def groups_info(user: CurrentUser = Depends(require("observer"))):
    return {"supported": False,
            "message": "Berechtigungsgruppen werden von Rising World intern verwaltet. Eine dokumentierte, sichere Schnittstelle zum Bearbeiten "
                       "existiert nicht; das Panel verändert diese Daten daher nicht. Die Standardgruppe für neue Spieler lässt sich unter "
                       "Konfiguration → Berechtigungen einstellen."}


# ===== server.properties ====================================================================
def _read(ctx: Context) -> Props:
    try:
        return read_props(ctx.props_path())
    except FileNotFoundError as exc:
        raise HTTPException(404, f"Konfigurationsdatei nicht gefunden: {ctx.props_path()}") from exc


@router.get("/config")
def config_get(user: CurrentUser = Depends(require("admin")), ctx: Context = Depends(get_ctx)):
    values = _read(ctx).as_dict()
    fields = [{**f, "options": [{"value": o[0], "label": o[1]} for o in f["options"]] if "options" in f else None,
               "value": values.get(f["key"], f["default"]), "present": f["key"] in values} for f in schema.FIELDS]
    unknown = [{"key": k, "value": v} for k, v in values.items() if k not in schema.BY_KEY]
    return {"categories": [{"id": c, "label": l, "label_en": schema.CATEGORIES_EN[c]} for c, l in schema.CATEGORIES], "fields": fields,
            "unknown": unknown, "server_running": ctx.server.is_running(), "path": str(ctx.props_path())}


class ConfigBody(BaseModel):
    values: dict[str, str]


@router.put("/config")
def config_put(body: ConfigBody, user: CurrentUser = Depends(require("admin")), ctx: Context = Depends(get_ctx)):
    path = ctx.props_path()
    props = _read(ctx)
    current = props.as_dict()
    changed: list[str] = []
    try:
        for key, raw in body.values.items():
            if key not in schema.BY_KEY and key not in current:
                raise ValueError(f"Unbekannter Schlüssel: {key} (neue unbekannte Schlüssel bitte im Expertenmodus anlegen)")
            val = schema.validate_value(key, raw)
            if current.get(key) != val:
                props.set(key, val)
                changed.append(key)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    if not changed:
        return {"changed": [], "restart_required": False, "backup": None}
    bak = backup_config(path, ctx.env.data_dir / "config-backups")
    write_atomic(path, props.text())
    log(ctx, user, "config.update", ", ".join(changed))
    return {"changed": changed, "restart_required": ctx.server.is_running(), "backup": bak.name if bak else None}


@router.get("/config/raw")
def config_raw_get(user: CurrentUser = Depends(require("admin")), ctx: Context = Depends(get_ctx)):
    _read(ctx)
    return {"text": ctx.props_path().read_text(encoding="utf-8", errors="replace")}


class RawBody(BaseModel):
    text: str = Field(max_length=1_000_000)


@router.put("/config/raw")
def config_raw_put(body: RawBody, user: CurrentUser = Depends(require("admin")), ctx: Context = Depends(get_ctx)):
    path = ctx.props_path()
    if "\x00" in body.text:
        raise HTTPException(400, "Ungültige Zeichen.")
    parsed = Props(body.text).as_dict()
    for key, val in parsed.items():
        try:
            schema.validate_value(key, val)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
    bak = backup_config(path, ctx.env.data_dir / "config-backups")
    write_atomic(path, body.text if body.text.endswith("\n") else body.text + "\n")
    log(ctx, user, "config.raw", path.name)
    return {"restart_required": ctx.server.is_running(), "backup": bak.name if bak else None}


@router.get("/config/backups")
def config_backups(user: CurrentUser = Depends(require("admin")), ctx: Context = Depends(get_ctx)):
    d = ctx.env.data_dir / "config-backups"
    files = sorted(d.glob(f"{ctx.props_path().name}.*"), reverse=True) if d.is_dir() else []
    return [{"name": f.name, "size": f.stat().st_size, "modified": f.stat().st_mtime} for f in files]


class RestoreBody(BaseModel):
    name: str


@router.post("/config/restore")
def config_restore(body: RestoreBody, user: CurrentUser = Depends(require("admin")), ctx: Context = Depends(get_ctx)):
    d = ctx.env.data_dir / "config-backups"
    src = d / Path(body.name).name
    if not src.is_file() or not src.name.startswith(ctx.props_path().name + "."):
        raise HTTPException(404, "Sicherung nicht gefunden.")
    path = ctx.props_path()
    backup_config(path, d)
    write_atomic(path, src.read_text(encoding="utf-8", errors="replace"))
    log(ctx, user, "config.restore", src.name)
    return {"restart_required": ctx.server.is_running()}


# ===== Welten ==============================================================================
@router.get("/worlds")
def worlds_list(user: CurrentUser = Depends(require("observer")), ctx: Context = Depends(get_ctx)):
    return {"worlds": worlds.list_worlds(ctx), "server_running": ctx.server.is_running(), "active": worlds.active_world(ctx)}


class WorldCreate(BaseModel):
    name: str
    game_mode: str = "Survival"
    seed: str = Field(default="", max_length=64)


@router.post("/worlds")
def worlds_create(b: WorldCreate, user: CurrentUser = Depends(require("admin")), ctx: Context = Depends(get_ctx)):
    ctx.ops.ensure_free()
    res = worlds.create(ctx, b.name, b.game_mode, b.seed)
    log(ctx, user, "world.create", b.name)
    return res


@router.post("/worlds/import")
async def worlds_import(file: UploadFile = File(...), name: str = Form(default=""), user: CurrentUser = Depends(require("admin")),
                        ctx: Context = Depends(get_ctx)):
    ctx.ops.ensure_free()
    tmp = await save_upload(ctx, file, ".zip")

    async def work(job):
        try:
            final = await asyncio.to_thread(worlds.import_zip, ctx, tmp, name.strip() or None, job.add)
            job.add(f"Welt '{final}' importiert. Zum Aktivieren: Welten → Aktivieren.")
            return {"name": final}
        finally:
            tmp.unlink(missing_ok=True)

    log(ctx, user, "world.import", file.filename or "")
    return ctx.run_job("world", f"Weltimport {file.filename}", user.username, work).to_dict()


@router.get("/worlds/{name}/export")
async def worlds_export(name: str, bg: BackgroundTasks, user: CurrentUser = Depends(require("admin")), ctx: Context = Depends(get_ctx)):
    out = ctx.env.data_dir / "uploads" / f"export-{secrets.token_hex(6)}.zip"
    out.parent.mkdir(parents=True, exist_ok=True)
    await asyncio.to_thread(worlds.export_zip, ctx, name, out)
    bg.add_task(out.unlink, missing_ok=True)
    log(ctx, user, "world.export", name)
    return FileResponse(out, filename=f"{name}.zip", media_type="application/zip", background=bg)


class NameBody(BaseModel):
    new_name: str


@router.post("/worlds/{name}/rename")
def worlds_rename(name: str, b: NameBody, user: CurrentUser = Depends(require("admin")), ctx: Context = Depends(get_ctx)):
    ctx.ops.ensure_free()
    worlds.rename(ctx, name, b.new_name)
    log(ctx, user, "world.rename", name, b.new_name)
    return {"ok": True}


@router.post("/worlds/{name}/copy")
async def worlds_copy(name: str, b: NameBody, user: CurrentUser = Depends(require("admin")), ctx: Context = Depends(get_ctx)):
    async def work(job):
        job.add(f"Kopiere '{name}' nach '{b.new_name}' ...")
        await asyncio.to_thread(worlds.copy, ctx, name, b.new_name)

    log(ctx, user, "world.copy", name, b.new_name)
    return ctx.run_job("world", f"Welt kopieren {name}", user.username, work).to_dict()


@router.post("/worlds/{name}/activate")
def worlds_activate(name: str, user: CurrentUser = Depends(require("admin")), ctx: Context = Depends(get_ctx)):
    ctx.ops.ensure_free()
    res = worlds.set_active(ctx, name)
    log(ctx, user, "world.activate", name)
    return res


class DeleteBody(BaseModel):
    confirm: str


@router.delete("/worlds/{name}")
def worlds_delete(name: str, b: DeleteBody, user: CurrentUser = Depends(require("admin")), ctx: Context = Depends(get_ctx)):
    ctx.ops.ensure_free()
    trash = worlds.delete(ctx, name, b.confirm)
    log(ctx, user, "world.delete", name, trash)
    return {"ok": True, "moved_to": trash}


# ===== Plugins ============================================================================
@router.get("/plugins")
def plugins_list(user: CurrentUser = Depends(require("admin")), ctx: Context = Depends(get_ctx)):
    return {"plugins": plugins.list_plugins(ctx), "server_running": ctx.server.is_running(), "dir": str(ctx.plugins_dir()),
            "note": "Änderungen an Plugins werden erst nach einem Serverneustart wirksam."}


@router.post("/plugins/upload")
async def plugins_upload(file: UploadFile = File(...), user: CurrentUser = Depends(require("admin")), ctx: Context = Depends(get_ctx)):
    tmp = await save_upload(ctx, file, ".upload")
    try:
        name = await asyncio.to_thread(plugins.install_upload, ctx, tmp, file.filename or "plugin.zip")
    finally:
        tmp.unlink(missing_ok=True)
    log(ctx, user, "plugin.install", name)
    return {"name": name}


@router.post("/plugins/{name}/{action}")
def plugins_toggle(name: str, action: str, user: CurrentUser = Depends(require("admin")), ctx: Context = Depends(get_ctx)):
    if action not in {"enable", "disable"}:
        raise HTTPException(404, "Unbekannte Aktion.")
    plugins.set_enabled(ctx, name, action == "enable")
    log(ctx, user, f"plugin.{action}", name)
    return {"ok": True, "restart_required": ctx.server.is_running()}


@router.delete("/plugins/{name}")
def plugins_delete(name: str, user: CurrentUser = Depends(require("admin")), ctx: Context = Depends(get_ctx)):
    trash = plugins.remove(ctx, name)
    log(ctx, user, "plugin.remove", name)
    return {"ok": True, "moved_to": trash}


@router.get("/plugins/{name}/files")
def plugins_files(name: str, user: CurrentUser = Depends(require("admin")), ctx: Context = Depends(get_ctx)):
    return plugins.config_files(ctx, name)


@router.get("/plugins/{name}/file")
def plugins_file_get(name: str, path: str, user: CurrentUser = Depends(require("admin")), ctx: Context = Depends(get_ctx)):
    return {"text": plugins.read_config(ctx, name, path)}


class FileBody(BaseModel):
    path: str
    text: str


@router.put("/plugins/{name}/file")
def plugins_file_put(name: str, b: FileBody, user: CurrentUser = Depends(require("admin")), ctx: Context = Depends(get_ctx)):
    plugins.write_config(ctx, name, b.path, b.text)
    log(ctx, user, "plugin.config", name, b.path)
    return {"ok": True}


@router.get("/plugins/{name}/logs")
def plugins_logs(name: str, user: CurrentUser = Depends(require("admin")), ctx: Context = Depends(get_ctx)):
    return {"lines": plugins.plugin_logs(ctx, name)}
