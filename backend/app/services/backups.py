"""Backups (tar.gz), Integritätsprüfung, Wiederherstellung und Aufbewahrungsregeln."""
from __future__ import annotations

import asyncio
import hashlib
import io
import json
import shutil
import tarfile
import tempfile
import time
from pathlib import Path
from typing import TYPE_CHECKING, Any

from fastapi import HTTPException

from ..paths import PathError, check_name
from . import fsutil, worlds
from .jobs import Job
from .properties import backup_config, write_atomic

if TYPE_CHECKING:
    from ..context import Context

PREFIXES = ("world/", "config/", "plugins/", "plugins_disabled/")
CONFIG_FILES = ("whitelist", "blacklist")


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        while chunk := fh.read(1024 * 1024):
            h.update(chunk)
    return h.hexdigest()


def _add_dir(tar: tarfile.TarFile, src: Path, arc: str, job: Job) -> int:
    count = 0
    tar.add(src, arcname=arc, recursive=False)
    for p in sorted(src.rglob("*")):
        if p.is_symlink() or not (p.is_file() or p.is_dir()):
            job.add(f"Übersprungen (Link/Spezialdatei): {p}")
            continue
        tar.add(p, arcname=f"{arc}/{p.relative_to(src).as_posix()}", recursive=False)
        count += 1
    return count


def _build_archive(ctx: "Context", dest: Path, kind: str, world: str | None, include_plugins: bool, job: Job) -> dict[str, Any]:
    manifest: dict[str, Any] = {"format": 1, "kind": kind, "created": time.time(), "world": world, "includes": []}
    with tarfile.open(dest, "w:gz", compresslevel=6) as tar:
        if kind in {"full", "world"} and world:
            wdir = worlds.world_path(ctx, world)
            if not wdir.is_dir():
                raise HTTPException(404, f"Welt '{world}' nicht gefunden – nichts zu sichern.")
            job.add(f"Sichere Welt '{world}' ...")
            _add_dir(tar, wdir, f"world/{world}", job)
            manifest["includes"].append("world")
        if kind in {"full", "config"}:
            props = ctx.props_path()
            if props.is_file():
                tar.add(props, arcname=f"config/{props.name}")
                manifest["includes"].append("config")
            for extra in CONFIG_FILES:
                f = ctx.server_dir() / extra
                if f.is_file():
                    tar.add(f, arcname=f"config/{extra}")
        if include_plugins or kind == "plugins":
            for label, d in (("plugins", ctx.plugins_dir()), ("plugins_disabled", ctx.plugins_disabled_dir())):
                if d.is_dir():
                    job.add(f"Sichere {label} ...")
                    _add_dir(tar, d, label, job)
                    if "plugins" not in manifest["includes"]:
                        manifest["includes"].append("plugins")
        data = json.dumps(manifest, indent=2).encode()
        info = tarfile.TarInfo("manifest.json")
        info.size, info.mtime = len(data), time.time()
        tar.addfile(info, io.BytesIO(data))
    return manifest


def verify_archive(path: Path, expected_sha: str | None = None) -> tuple[bool, str]:
    try:
        if expected_sha and _sha256(path) != expected_sha:
            return False, "Prüfsumme stimmt nicht überein (Datei verändert oder beschädigt)."
        manifest_ok = False
        with tarfile.open(path, "r:gz") as tar:
            for m in tar:
                if m.isfile():
                    f = tar.extractfile(m)
                    assert f is not None
                    while f.read(1024 * 1024):
                        pass
                if m.name == "manifest.json":
                    manifest_ok = True
        return (True, "OK") if manifest_ok else (False, "manifest.json fehlt.")
    except (tarfile.TarError, OSError, EOFError) as exc:
        return False, f"Archiv beschädigt: {exc}"


async def create_backup(ctx: "Context", job: Job, *, origin: str = "manual", kind: str = "full", world: str | None = None,
                        include_plugins: bool | None = None, note: str = "", manage_server: bool = True) -> dict[str, Any]:
    if kind not in {"full", "world", "config", "plugins"}:
        raise HTTPException(400, "Unbekannte Backup-Art.")
    world = world or worlds.active_world(ctx)
    if kind in {"full", "world"} and not world:
        raise HTTPException(400, "Keine aktive Welt in server.properties (World_Name) gefunden.")
    if include_plugins is None:
        include_plugins = bool(ctx.s("backup_include_plugins")) and kind == "full"
    bdir = ctx.backup_dir()
    bdir.mkdir(parents=True, exist_ok=True)

    needs_stop = kind in {"full", "world"} and ctx.server.is_running()
    was_running = needs_stop
    mode = ctx.s("backup_mode")
    if needs_stop and manage_server:
        if mode == "skip":
            raise HTTPException(409, "Backup übersprungen: Server läuft und der Modus ist 'nur bei gestopptem Server'.")
        if mode == "stop":
            job.add("Stoppe Server für ein konsistentes Backup ...")
            await ctx.server.stop(job.add)
        else:
            job.add("WARNUNG: Live-Backup bei laufendem Server – der Spielstand kann inkonsistent sein.")
            was_running = False
    elif needs_stop and not manage_server:
        was_running = False
    try:
        est = 0
        if kind in {"full", "world"} and world:
            wd = ctx.worlds_dir() / world
            est = await asyncio.to_thread(fsutil.dir_size, wd) if wd.is_dir() else 0
        if fsutil.free_space(bdir) < est * 1.05 + 50 * 1024 * 1024:
            raise HTTPException(507, "Nicht genug freier Speicherplatz im Backup-Verzeichnis.")
        stamp = time.strftime("%Y%m%d-%H%M%S")
        label = check_name(world, "Weltname") if world and kind in {"full", "world"} else kind
        base = f"rw-{kind}-{label}-{stamp}".replace(" ", "_")
        final = bdir / f"{base}.tar.gz"
        n = 1
        while final.exists():
            final = bdir / f"{base}-{n}.tar.gz"
            n += 1
        partial = final.with_suffix(final.suffix + ".partial")
        try:
            manifest = await asyncio.to_thread(_build_archive, ctx, partial, kind, world, include_plugins, job)
            job.add("Berechne Prüfsumme und prüfe Archiv ...")
            sha = await asyncio.to_thread(_sha256, partial)
            ok, msg = await asyncio.to_thread(verify_archive, partial, sha)
            if not ok:
                raise HTTPException(500, f"Integritätsprüfung fehlgeschlagen: {msg}")
            partial.replace(final)
        finally:
            partial.unlink(missing_ok=True)
        size = final.stat().st_size
        bid = ctx.db.insert(
            "INSERT INTO backups(filename,kind,origin,world,size,sha256,created_at,note,verified_at,verify_ok) VALUES(?,?,?,?,?,?,?,?,?,1)",
            (final.name, kind, origin, world if kind in {"full", "world"} else None, size, sha, time.time(), note, time.time()),
        )
        ctx.settings.set_state("last_backup", {"ts": time.time(), "file": final.name, "origin": origin})
        job.add(f"Backup erstellt: {final.name} ({size // 1048576} MiB)")
        await asyncio.to_thread(apply_retention, ctx)
        return {"id": bid, "filename": final.name, "size": size, "manifest": manifest}
    finally:
        if was_running and manage_server and not ctx.server.is_running():
            job.add("Starte Server wieder ...")
            try:
                await ctx.server.start(job.add)
            except HTTPException as exc:
                job.add(f"Wiederstart fehlgeschlagen: {exc.detail}")


def apply_retention(ctx: "Context") -> int:
    """Löscht automatisch erzeugte Backups, die die Regeln (Anzahl/Alter) überschreiten. Manuelle bleiben unberührt."""
    keep_n, keep_days = int(ctx.s("backup_keep_count")), int(ctx.s("backup_keep_days"))
    rows = ctx.db.query("SELECT * FROM backups WHERE origin IN ('auto','pre-update') ORDER BY created_at DESC")
    removed = 0
    for idx, row in enumerate(rows):
        too_many = keep_n > 0 and idx >= keep_n
        too_old = keep_days > 0 and time.time() - row["created_at"] > keep_days * 86400
        if too_many or too_old:
            (ctx.backup_dir() / row["filename"]).unlink(missing_ok=True)
            ctx.db.execute("DELETE FROM backups WHERE id=?", (row["id"],))
            removed += 1
    return removed


def list_backups(ctx: "Context") -> list[dict[str, Any]]:
    rows = ctx.db.query("SELECT * FROM backups ORDER BY created_at DESC")
    for r in rows:
        r["exists"] = (ctx.backup_dir() / r["filename"]).is_file()
    return rows


def get_backup(ctx: "Context", backup_id: int) -> tuple[dict[str, Any], Path]:
    row = ctx.db.one("SELECT * FROM backups WHERE id=?", (backup_id,))
    if not row:
        raise HTTPException(404, "Backup nicht gefunden.")
    path = ctx.backup_dir() / row["filename"]
    if not path.is_file():
        raise HTTPException(404, "Die Backup-Datei fehlt im Backup-Verzeichnis.")
    return row, path


def verify_backup(ctx: "Context", backup_id: int) -> dict[str, Any]:
    row, path = get_backup(ctx, backup_id)
    ok, msg = verify_archive(path, row["sha256"])
    ctx.db.execute("UPDATE backups SET verified_at=?, verify_ok=? WHERE id=?", (time.time(), 1 if ok else 0, backup_id))
    return {"ok": ok, "message": msg}


def delete_backup(ctx: "Context", backup_id: int) -> None:
    row = ctx.db.one("SELECT * FROM backups WHERE id=?", (backup_id,))
    if not row:
        raise HTTPException(404, "Backup nicht gefunden.")
    (ctx.backup_dir() / row["filename"]).unlink(missing_ok=True)
    ctx.db.execute("DELETE FROM backups WHERE id=?", (backup_id,))


async def restore_backup(ctx: "Context", job: Job, backup_id: int, *, restore_world: bool = True, restore_config: bool = False,
                         restore_plugins: bool = False) -> dict[str, Any]:
    row, path = get_backup(ctx, backup_id)
    job.add("Prüfe Integrität des Backups ...")
    ok, msg = await asyncio.to_thread(verify_archive, path, row["sha256"])
    if not ok:
        raise HTTPException(409, f"Wiederherstellung abgebrochen – Backup ist defekt: {msg}")
    with tarfile.open(path, "r:gz") as tar:
        manifest = json.load(tar.extractfile("manifest.json"))  # type: ignore[arg-type]
    world = manifest.get("world")
    if restore_world and not world:
        raise HTTPException(400, "Dieses Backup enthält keine Welt.")

    was_running = ctx.server.is_running()
    if was_running:
        job.add("Stoppe Server vor der Wiederherstellung ...")
        await ctx.server.stop(job.add)
    try:
        job.add("Erstelle Sicherheitskopie des aktuellen Zustands ...")
        safety_world = world if restore_world and (ctx.worlds_dir() / str(world)).is_dir() else None
        kind = "full" if safety_world else "config"
        await create_backup(ctx, job, origin="pre-restore", kind=kind, world=safety_world, include_plugins=restore_plugins,
                            note=f"Automatische Sicherheitskopie vor Wiederherstellung von {row['filename']}", manage_server=False)
        tmp_root = ctx.backup_dir() / "tmp"
        tmp_root.mkdir(parents=True, exist_ok=True)
        tmp = Path(tempfile.mkdtemp(prefix="restore-", dir=tmp_root))
        try:
            limit = min(int(fsutil.free_space(tmp) * 0.9), 200 * 1024**3)
            job.add("Entpacke Backup in Arbeitsverzeichnis ...")
            try:
                with tarfile.open(path, "r:gz") as tar:
                    await asyncio.to_thread(fsutil.safe_extract_tar, tar, tmp, PREFIXES, limit)
            except PathError as exc:
                raise HTTPException(400, f"Backup abgelehnt: {exc}") from exc
            if restore_world:
                src = tmp / "world" / str(world)
                if not src.is_dir():
                    raise HTTPException(400, "Backup enthält die Welt nicht.")
                dst = worlds.world_path(ctx, str(world))
                ctx.worlds_dir().mkdir(parents=True, exist_ok=True)
                if dst.exists():
                    fsutil.move_to_trash(ctx.backup_dir(), dst, f"replaced-{world}")
                shutil.move(str(src), str(dst))
                job.add(f"Welt '{world}' wiederhergestellt.")
            if restore_config and (tmp / "config").is_dir():
                for f in (tmp / "config").iterdir():
                    target = ctx.server_dir() / f.name
                    if f.name == ctx.props_path().name:
                        backup_config(target, ctx.env.data_dir / "config-backups")
                    write_atomic(target, f.read_text(encoding="utf-8", errors="replace"))
                job.add("Konfiguration wiederhergestellt.")
            if restore_plugins:
                for label, dest in (("plugins", ctx.plugins_dir()), ("plugins_disabled", ctx.plugins_disabled_dir())):
                    if (tmp / label).is_dir():
                        if dest.exists():
                            fsutil.move_to_trash(ctx.backup_dir(), dest, f"replaced-{label}")
                        shutil.move(str(tmp / label), str(dest))
                job.add("Plugins wiederhergestellt.")
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
    finally:
        if was_running:
            job.add("Starte Server wieder ...")
            try:
                await ctx.server.start(job.add)
            except HTTPException as exc:
                job.add(f"Wiederstart fehlgeschlagen: {exc.detail}")
    return {"restored": row["filename"], "world": world}
