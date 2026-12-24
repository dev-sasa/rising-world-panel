"""Weltenverwaltung. Die aktive Welt wird über World_Name in server.properties bestimmt."""
from __future__ import annotations

import shutil
import tempfile
import time
import zipfile
from pathlib import Path
from typing import TYPE_CHECKING, Any

from fastapi import HTTPException

from ..paths import PathError, check_name
from . import fsutil
from .properties import backup_config, read_props, write_atomic

if TYPE_CHECKING:
    from ..context import Context


def active_world(ctx: "Context") -> str | None:
    try:
        return read_props(ctx.props_path()).get("World_Name") or None
    except FileNotFoundError:
        return None


def world_path(ctx: "Context", name: str) -> Path:
    check_name(name, "Weltname")
    return ctx.worlds_dir() / name


def list_worlds(ctx: "Context") -> list[dict[str, Any]]:
    root = ctx.worlds_dir()
    active = active_world(ctx)
    out = []
    if root.is_dir():
        for entry in sorted(root.iterdir(), key=lambda p: p.name.lower()):
            if entry.is_dir() and not entry.is_symlink() and not entry.name.startswith("."):
                out.append({"name": entry.name, "size": fsutil.dir_size(entry), "modified": entry.stat().st_mtime,
                            "active": entry.name == active})
    if active and not any(w["name"] == active for w in out):
        out.insert(0, {"name": active, "size": 0, "modified": None, "active": True, "pending": True})
    return out


def _require_existing(ctx: "Context", name: str) -> Path:
    path = world_path(ctx, name)
    if not path.is_dir() or path.is_symlink():
        raise HTTPException(404, f"Welt '{name}' nicht gefunden.")
    return path


def _block_if_active_running(ctx: "Context", name: str, action: str) -> None:
    if name == active_world(ctx) and ctx.server.is_running():
        raise HTTPException(409, f"Die aktive Welt '{name}' kann nicht {action} werden, solange der Server läuft (Datenverlustgefahr). Bitte Server zuerst stoppen.")


def set_active(ctx: "Context", name: str, game_mode: str | None = None, seed: str | None = None, must_exist: bool = True) -> dict[str, Any]:
    check_name(name, "Weltname")
    if must_exist:
        _require_existing(ctx, name)
    path = ctx.props_path()
    props = read_props(path)
    backup_config(path, ctx.env.data_dir / "config-backups")
    props.set("World_Name", name)
    if game_mode:
        if game_mode not in {"Survival", "Creative"}:
            raise HTTPException(400, "Spielmodus muss Survival oder Creative sein.")
        props.set("World_GameMode", game_mode)
    if seed is not None:
        props.set("World_Seed", seed.strip())
    write_atomic(path, props.text())
    return {"restart_required": ctx.server.is_running()}


def create(ctx: "Context", name: str, game_mode: str, seed: str) -> dict[str, Any]:
    check_name(name, "Weltname")
    if world_path(ctx, name).exists():
        raise HTTPException(409, "Eine Welt mit diesem Namen existiert bereits.")
    if ctx.server.is_running():
        raise HTTPException(409, "Bitte den Server stoppen, bevor eine neue Welt aktiviert wird.")
    res = set_active(ctx, name, game_mode, seed, must_exist=False)
    res["note"] = "Rising World erzeugt die Welt beim nächsten Serverstart anhand von World_Name, World_GameMode und World_Seed."
    return res


def rename(ctx: "Context", old: str, new: str) -> None:
    src = _require_existing(ctx, old)
    check_name(new, "Neuer Weltname")
    if old == active_world(ctx):
        raise HTTPException(409, "Die aktive Welt kann nicht umbenannt werden. Erst eine andere Welt aktivieren.")
    dst = world_path(ctx, new)
    if dst.exists():
        raise HTTPException(409, "Zielname existiert bereits.")
    src.rename(dst)


def copy(ctx: "Context", old: str, new: str) -> None:
    src = _require_existing(ctx, old)
    check_name(new, "Name der Kopie")
    _block_if_active_running(ctx, old, "kopiert")
    dst = world_path(ctx, new)
    if dst.exists():
        raise HTTPException(409, "Zielname existiert bereits.")
    need = fsutil.dir_size(src)
    if fsutil.free_space(ctx.worlds_dir()) < need * 1.1:
        raise HTTPException(507, "Nicht genug freier Speicherplatz für die Kopie.")
    fsutil.copy_tree(src, dst)


def delete(ctx: "Context", name: str, confirm: str) -> str:
    path = _require_existing(ctx, name)
    if confirm != name:
        raise HTTPException(400, "Bestätigung stimmt nicht mit dem Weltnamen überein.")
    if name == active_world(ctx):
        raise HTTPException(409, "Die aktive Welt kann nicht gelöscht werden. Erst eine andere Welt aktivieren.")
    dest = fsutil.move_to_trash(ctx.backup_dir(), path, f"world-{name}")
    return str(dest)


def export_zip(ctx: "Context", name: str, out_path: Path) -> None:
    src = _require_existing(ctx, name)
    _block_if_active_running(ctx, name, "exportiert")
    with zipfile.ZipFile(out_path, "w", zipfile.ZIP_DEFLATED, allowZip64=True) as zf:
        for p in sorted(src.rglob("*")):
            if p.is_symlink():
                continue
            zf.write(p, Path(name) / p.relative_to(src))


def import_zip(ctx: "Context", zip_path: Path, name: str | None, log=lambda m: None) -> str:
    """Importiert ein Welt-ZIP (z. B. Singleplayer-Spielstand) vollständig inkl. Gebäuden, Gelände und Spielerdaten."""
    if not zipfile.is_zipfile(zip_path):
        raise HTTPException(400, "Die Datei ist kein gültiges ZIP-Archiv.")
    worlds = ctx.worlds_dir()
    worlds.mkdir(parents=True, exist_ok=True)
    tmp_root = ctx.backup_dir() / "tmp"
    tmp_root.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix="import-", dir=tmp_root))
    try:
        limit = min(int(fsutil.free_space(tmp) * 0.9), 100 * 1024**3)
        with zipfile.ZipFile(zip_path) as zf:
            log("Entpacke Archiv (sicher) ...")
            try:
                fsutil.safe_extract_zip(zf, tmp, limit)
            except PathError as exc:
                raise HTTPException(400, f"Archiv abgelehnt: {exc}") from exc
        entries = [p for p in tmp.iterdir() if not p.name.startswith("__MACOSX")]
        root = entries[0] if len(entries) == 1 and entries[0].is_dir() else tmp
        if not any(p.is_file() for p in root.rglob("*")):
            raise HTTPException(400, "Das Archiv enthält keine Dateien.")
        final = name or (root.name if root != tmp else zip_path.stem)
        final = check_name(final, "Weltname")
        dst = world_path(ctx, final)
        if dst.exists():
            raise HTTPException(409, f"Welt '{final}' existiert bereits – bitte anderen Namen wählen.")
        log(f"Verschiebe Welt nach {dst} ...")
        shutil.move(str(root), str(dst))
        return final
    except PathError as exc:
        raise HTTPException(400, str(exc)) from exc
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
