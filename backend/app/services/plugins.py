"""Pluginverwaltung.

Die Verzeichnisstruktur ist nicht offiziell verifiziert (siehe docs/RISING_WORLD_NOTES.md). Annahme: jedes
Unterverzeichnis von `plugins/` ist ein Plugin. Deaktivierte Plugins werden in ein Geschwisterverzeichnis
(`plugins_disabled/`) verschoben, damit der Server sie garantiert nicht lädt. Beide Pfade sind konfigurierbar.
"""
from __future__ import annotations

import shutil
import tempfile
import zipfile
from pathlib import Path
from typing import TYPE_CHECKING, Any

from fastapi import HTTPException

from ..paths import PathError, check_name, resolve_within
from . import fsutil

if TYPE_CHECKING:
    from ..context import Context

CONFIG_EXT = {".xml", ".json", ".properties", ".txt", ".cfg", ".conf", ".ini", ".yml", ".yaml", ".toml"}
MAX_CFG = 1024 * 1024


def _kind(d: Path) -> str:
    exts = {p.suffix.lower() for p in d.rglob("*") if p.is_file()}
    kinds = [k for k, e in (("Java", ".jar"), ("Lua", ".lua"), ("JavaScript", ".js")) if e in exts]
    return "/".join(kinds) or "unbekannt"


def list_plugins(ctx: "Context") -> list[dict[str, Any]]:
    out = []
    for enabled, root in ((True, ctx.plugins_dir()), (False, ctx.plugins_disabled_dir())):
        if root.is_dir():
            for d in sorted(root.iterdir(), key=lambda p: p.name.lower()):
                if d.is_dir() and not d.is_symlink():
                    out.append({"name": d.name, "enabled": enabled, "type": _kind(d), "size": fsutil.dir_size(d), "modified": d.stat().st_mtime})
    return out


def _find(ctx: "Context", name: str) -> tuple[Path, bool]:
    check_name(name, "Pluginname")
    for enabled, root in ((True, ctx.plugins_dir()), (False, ctx.plugins_disabled_dir())):
        p = root / name
        if p.is_dir() and not p.is_symlink():
            return p, enabled
    raise HTTPException(404, "Plugin nicht gefunden.")


def set_enabled(ctx: "Context", name: str, enable: bool) -> None:
    src, enabled = _find(ctx, name)
    if enabled == enable:
        return
    dst_root = ctx.plugins_dir() if enable else ctx.plugins_disabled_dir()
    dst_root.mkdir(parents=True, exist_ok=True)
    if (dst_root / name).exists():
        raise HTTPException(409, "Im Zielverzeichnis existiert bereits ein Plugin mit diesem Namen.")
    shutil.move(str(src), str(dst_root / name))


def remove(ctx: "Context", name: str) -> str:
    src, _ = _find(ctx, name)
    return str(fsutil.move_to_trash(ctx.backup_dir(), src, f"plugin-{name}"))


def install_upload(ctx: "Context", upload: Path, filename: str) -> str:
    """Installiert ein Plugin aus ZIP (Ordner oder Dateien) oder einer einzelnen .jar/.lua-Datei."""
    root = ctx.plugins_dir()
    root.mkdir(parents=True, exist_ok=True)
    lower = filename.lower()
    if lower.endswith((".jar", ".lua", ".js")):
        name = check_name(Path(filename).stem, "Pluginname")
        dst = root / name
        if dst.exists() or (ctx.plugins_disabled_dir() / name).exists():
            raise HTTPException(409, "Plugin existiert bereits.")
        dst.mkdir()
        shutil.copy2(upload, dst / Path(filename).name)
        return name
    if not lower.endswith(".zip") or not zipfile.is_zipfile(upload):
        raise HTTPException(400, "Erlaubt sind .zip, .jar, .lua oder .js.")
    tmp = Path(tempfile.mkdtemp(prefix="plugin-", dir=str(ctx.backup_dir() / "tmp") if (ctx.backup_dir() / "tmp").is_dir() else None))
    try:
        try:
            with zipfile.ZipFile(upload) as zf:
                fsutil.safe_extract_zip(zf, tmp, 2 * 1024**3)
        except PathError as exc:
            raise HTTPException(400, f"Archiv abgelehnt: {exc}") from exc
        entries = [p for p in tmp.iterdir() if not p.name.startswith("__MACOSX")]
        if len(entries) == 1 and entries[0].is_dir():
            src, name = entries[0], entries[0].name
        else:
            src, name = tmp, Path(filename).stem
        name = check_name(name, "Pluginname")
        if (root / name).exists() or (ctx.plugins_disabled_dir() / name).exists():
            raise HTTPException(409, "Plugin existiert bereits.")
        shutil.move(str(src), str(root / name))
        return name
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def config_files(ctx: "Context", name: str) -> list[str]:
    d, _ = _find(ctx, name)
    return sorted(p.relative_to(d).as_posix() for p in d.rglob("*")
                  if p.is_file() and not p.is_symlink() and p.suffix.lower() in CONFIG_EXT and p.stat().st_size <= MAX_CFG)


def _cfg_path(ctx: "Context", name: str, rel: str) -> Path:
    d, _ = _find(ctx, name)
    try:
        p = resolve_within(d, rel)
    except PathError as exc:
        raise HTTPException(400, str(exc)) from exc
    if p.suffix.lower() not in CONFIG_EXT or not p.is_file():
        raise HTTPException(400, "Nur vorhandene Konfigurationsdateien (xml, json, properties, txt, cfg, ini, yml, toml) sind bearbeitbar.")
    return p


def read_config(ctx: "Context", name: str, rel: str) -> str:
    p = _cfg_path(ctx, name, rel)
    if p.stat().st_size > MAX_CFG:
        raise HTTPException(413, "Datei zu groß.")
    return p.read_text(encoding="utf-8", errors="replace")


def write_config(ctx: "Context", name: str, rel: str, content: str) -> None:
    p = _cfg_path(ctx, name, rel)
    if len(content.encode()) > MAX_CFG:
        raise HTTPException(413, "Inhalt zu groß.")
    shutil.copy2(p, p.with_name(p.name + ".bak"))
    p.write_text(content, encoding="utf-8", newline="")


def plugin_logs(ctx: "Context", name: str, limit: int = 300) -> list[str]:
    """Zeilen aus der aktuellen Konsolenaufzeichnung und der neuesten Logdatei, die den Pluginnamen enthalten."""
    check_name(name, "Pluginname")
    needle = name.lower()
    sources = [ctx.console_log()]
    logs = ctx.logs_dir()
    if logs.is_dir():
        files = sorted((p for p in logs.iterdir() if p.is_file()), key=lambda p: p.stat().st_mtime, reverse=True)[:2]
        sources += files
    lines: list[str] = []
    for src in sources:
        try:
            size = src.stat().st_size
            with open(src, "rb") as fh:
                fh.seek(max(0, size - 2 * 1024 * 1024))
                for ln in fh.read().decode("utf-8", "replace").splitlines():
                    if needle in ln.lower():
                        lines.append(ln.rstrip())
        except OSError:
            continue
    return lines[-limit:]
