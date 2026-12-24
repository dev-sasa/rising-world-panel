"""Dateimanager, beschränkt auf freigegebene Wurzelverzeichnisse."""
from __future__ import annotations

import os
import shutil
import zipfile
from pathlib import Path
from typing import TYPE_CHECKING, Any

from fastapi import HTTPException

from ..paths import PathError, check_name, is_within, resolve_within
from . import fsutil

if TYPE_CHECKING:
    from ..context import Context

MAX_EDIT_BYTES = 2 * 1024 * 1024
TEXT_EXT = {".txt", ".properties", ".json", ".xml", ".cfg", ".conf", ".ini", ".yml", ".yaml", ".lua", ".js", ".md", ".log", ".csv",
            ".sh", ".toml", ".html", ".css", ".java", ""}


def roots(ctx: "Context") -> list[dict[str, str]]:
    """Freigegebene Verzeichnisse. Das Panel-Datenverzeichnis ist grundsätzlich ausgeschlossen."""
    out = []
    data = Path(os.path.realpath(ctx.env.data_dir))
    for i, raw in enumerate(ctx.s("file_roots")):
        p = Path(os.path.realpath(raw))
        if p.is_dir() and not is_within(p, data) and not is_within(data, p):
            out.append({"id": str(i), "name": p.name or str(p), "path": str(p)})
    return out


def _root(ctx: "Context", root_id: str) -> Path:
    for r in roots(ctx):
        if r["id"] == str(root_id):
            return Path(r["path"])
    raise HTTPException(404, "Unbekanntes oder nicht freigegebenes Verzeichnis.")


def resolve(ctx: "Context", root_id: str, rel: str, follow_final: bool = True) -> tuple[Path, Path]:
    base = _root(ctx, root_id)
    try:
        return base, resolve_within(base, rel, follow_final=follow_final)
    except PathError as exc:
        raise HTTPException(400, str(exc)) from exc


def _entry(p: Path, base: Path) -> dict[str, Any]:
    st = p.lstat()
    link = p.is_symlink()
    return {"name": p.name, "is_dir": p.is_dir() and not link, "is_link": link, "size": 0 if p.is_dir() else st.st_size, "modified": st.st_mtime}


def list_dir(ctx: "Context", root_id: str, rel: str) -> dict[str, Any]:
    base, path = resolve(ctx, root_id, rel)
    if not path.is_dir():
        raise HTTPException(404, "Verzeichnis nicht gefunden.")
    items = []
    for p in path.iterdir():
        try:
            items.append(_entry(p, base))
        except OSError:
            continue
    items.sort(key=lambda e: (not e["is_dir"], e["name"].lower()))
    return {"path": "/".join(path.relative_to(base).parts) if path != base else "", "items": items}


def read_text(ctx: "Context", root_id: str, rel: str) -> str:
    _, path = resolve(ctx, root_id, rel)
    if not path.is_file():
        raise HTTPException(404, "Datei nicht gefunden.")
    if path.stat().st_size > MAX_EDIT_BYTES:
        raise HTTPException(413, "Datei zu groß zum Bearbeiten (max. 2 MiB). Bitte herunterladen.")
    data = path.read_bytes()
    if b"\x00" in data:
        raise HTTPException(415, "Binärdatei – nicht bearbeitbar.")
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise HTTPException(415, "Datei ist nicht UTF-8-kodiert und kann nicht bearbeitet werden.") from exc


def write_text(ctx: "Context", root_id: str, rel: str, content: str) -> None:
    _, path = resolve(ctx, root_id, rel)
    if path.exists() and not path.is_file():
        raise HTTPException(400, "Ziel ist keine Datei.")
    if len(content.encode()) > MAX_EDIT_BYTES:
        raise HTTPException(413, "Inhalt zu groß (max. 2 MiB).")
    if not path.parent.is_dir():
        raise HTTPException(404, "Zielverzeichnis existiert nicht.")
    tmp = path.with_name(path.name + ".panel-tmp")
    tmp.write_text(content, encoding="utf-8", newline="")
    if path.exists():
        shutil.copymode(path, tmp)
    os.replace(tmp, path)


def mkdir(ctx: "Context", root_id: str, rel: str, name: str) -> None:
    _, parent = resolve(ctx, root_id, rel)
    try:
        check_name(name, "Ordnername")
    except PathError as exc:
        raise HTTPException(400, str(exc)) from exc
    target = parent / name
    if target.exists():
        raise HTTPException(409, "Existiert bereits.")
    target.mkdir()


def _protect_root(base: Path, path: Path) -> None:
    if path == base:
        raise HTTPException(400, "Das Wurzelverzeichnis kann nicht verändert werden.")


def rename(ctx: "Context", root_id: str, rel: str, new_name: str) -> None:
    base, path = resolve(ctx, root_id, rel, follow_final=False)
    _protect_root(base, path)
    try:
        check_name(new_name, "Neuer Name")
    except PathError as exc:
        raise HTTPException(400, str(exc)) from exc
    if not os.path.lexists(path):
        raise HTTPException(404, "Nicht gefunden.")
    dst = path.with_name(new_name)
    if os.path.lexists(dst):
        raise HTTPException(409, "Zielname existiert bereits.")
    path.rename(dst)


def delete(ctx: "Context", root_id: str, rel: str) -> None:
    base, path = resolve(ctx, root_id, rel, follow_final=False)
    _protect_root(base, path)
    if not os.path.lexists(path):
        raise HTTPException(404, "Nicht gefunden.")
    if path.is_symlink() or path.is_file():
        path.unlink()  # Symlink selbst, nie das Ziel
    else:
        shutil.rmtree(path)


def zip_paths(ctx: "Context", root_id: str, rel_dir: str, names: list[str], archive_name: str) -> str:
    base, folder = resolve(ctx, root_id, rel_dir)
    check_name(archive_name.removesuffix(".zip"), "Archivname")
    out = folder / (archive_name if archive_name.endswith(".zip") else archive_name + ".zip")
    if out.exists():
        raise HTTPException(409, "Archiv existiert bereits.")
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED, allowZip64=True) as zf:
        for n in names:
            if not n or "/" in n or "\\" in n or n in {".", ".."} or "\x00" in n:
                raise HTTPException(400, f"Ungültiger Dateiname: {n}")
            src = folder / n
            if src.is_symlink() or not src.exists():
                raise HTTPException(400, f"{n}: nicht vorhanden oder symbolischer Link")
            if src.is_dir():
                for p in sorted(src.rglob("*")):
                    if not p.is_symlink():
                        zf.write(p, p.relative_to(folder))
            else:
                zf.write(src, n)
    return out.name


def unzip(ctx: "Context", root_id: str, rel: str) -> int:
    base, path = resolve(ctx, root_id, rel)
    if not path.is_file() or not zipfile.is_zipfile(path):
        raise HTTPException(400, "Keine gültige ZIP-Datei.")
    dest = path.parent / path.stem
    if dest.exists():
        raise HTTPException(409, f"Zielordner '{dest.name}' existiert bereits.")
    limit = min(int(fsutil.free_space(path.parent) * 0.9), 50 * 1024**3)
    try:
        with zipfile.ZipFile(path) as zf:
            n = fsutil.safe_extract_zip(zf, dest, limit)
    except PathError as exc:
        shutil.rmtree(dest, ignore_errors=True)
        raise HTTPException(400, f"Archiv abgelehnt: {exc}") from exc
    except Exception:
        shutil.rmtree(dest, ignore_errors=True)
        raise
    return n
