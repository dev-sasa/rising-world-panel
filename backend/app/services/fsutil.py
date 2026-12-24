"""Dateisystem-Hilfen: sichere ZIP/TAR-Extraktion (ZIP-Slip, Symlinks, Zip-Bomben), Größen, Kopien."""
from __future__ import annotations

import os
import re
import shutil
import stat
import tarfile
import zipfile
from pathlib import Path
from typing import Callable

from ..paths import PathError, is_within, resolve_within, split_rel

MAX_FILES = 500_000


def dir_size(path: Path) -> int:
    total = 0
    for root, _dirs, files in os.walk(path, followlinks=False):
        for f in files:
            try:
                total += os.lstat(os.path.join(root, f)).st_size
            except OSError:
                pass
    return total


def free_space(path: Path) -> int:
    p = path
    while not p.exists() and p.parent != p:
        p = p.parent
    return shutil.disk_usage(p).free


def _safe_member_path(dest: Path, name: str) -> Path:
    name = name.replace("\\", "/")
    if re.match(r"^([A-Za-z]:|/)", name):
        raise PathError(f"Unsicherer Archivpfad (absolut): {name}")
    return resolve_within(dest, name, follow_final=False)


def safe_extract_zip(zf: zipfile.ZipFile, dest: Path, max_total: int, progress: Callable[[int, int], None] | None = None) -> int:
    """Entpackt `zf` nach `dest`. Verweigert ZIP-Slip, Symlinks, Gerätedateien und zu große Archive."""
    dest.mkdir(parents=True, exist_ok=True)
    infos = zf.infolist()
    if len(infos) > MAX_FILES:
        raise PathError("Archiv enthält zu viele Dateien")
    declared = sum(i.file_size for i in infos)
    if declared > max_total:
        raise PathError(f"Archiv entpackt zu groß ({declared // 1048576} MiB > erlaubt {max_total // 1048576} MiB)")
    written = 0
    for n, info in enumerate(infos, 1):
        mode = info.external_attr >> 16
        if mode and stat.S_ISLNK(mode):
            raise PathError(f"Symbolische Links im Archiv sind nicht erlaubt: {info.filename}")
        if mode and (stat.S_ISCHR(mode) or stat.S_ISBLK(mode) or stat.S_ISFIFO(mode) or stat.S_ISSOCK(mode)):
            raise PathError(f"Gerätedatei im Archiv nicht erlaubt: {info.filename}")
        target = _safe_member_path(dest, info.filename)
        if info.is_dir():
            target.mkdir(parents=True, exist_ok=True)
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        with zf.open(info) as src, open(target, "wb") as out:
            while chunk := src.read(1024 * 1024):
                written += len(chunk)
                if written > max_total:  # tatsächlich geschriebene Menge (Header können lügen)
                    raise PathError("Archiv überschreitet die erlaubte Größe")
                out.write(chunk)
        if progress:
            progress(n, len(infos))
    return written


def safe_extract_tar(tf: tarfile.TarFile, dest: Path, allowed_prefixes: tuple[str, ...], max_total: int) -> list[str]:
    """Entpackt nur reguläre Dateien/Ordner unterhalb erlaubter Präfixe."""
    dest.mkdir(parents=True, exist_ok=True)
    seen: list[str] = []
    written = 0
    for m in tf:
        name = m.name.replace("\\", "/").lstrip("./") if m.name != "." else ""
        if not name:
            continue
        if not (m.isfile() or m.isdir()):
            raise PathError(f"Nicht erlaubter Archiveintrag (Link/Gerät): {m.name}")
        if name != "manifest.json" and not any(name == p.rstrip("/") or name.startswith(p) for p in allowed_prefixes):
            raise PathError(f"Unerwarteter Pfad im Backup: {m.name}")
        target = _safe_member_path(dest, name)
        if m.isdir():
            target.mkdir(parents=True, exist_ok=True)
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        src = tf.extractfile(m)
        assert src is not None
        with src, open(target, "wb") as out:
            while chunk := src.read(1024 * 1024):
                written += len(chunk)
                if written > max_total:
                    raise PathError("Backup überschreitet die erlaubte Größe")
                out.write(chunk)
        seen.append(name)
    return seen


def copy_tree(src: Path, dst: Path) -> None:
    shutil.copytree(src, dst, symlinks=True)


def remove_tree(path: Path) -> None:
    shutil.rmtree(path, ignore_errors=False)


def move_to_trash(ctx_backup_dir: Path, path: Path, label: str) -> Path:
    """Verschiebt ein Verzeichnis in <backup_dir>/trash statt es zu löschen."""
    import time

    trash = ctx_backup_dir / "trash"
    trash.mkdir(parents=True, exist_ok=True)
    dest = trash / f"{label}-{time.strftime('%Y%m%d-%H%M%S')}"
    n = 1
    while dest.exists():
        dest = trash / f"{label}-{time.strftime('%Y%m%d-%H%M%S')}-{n}"
        n += 1
    shutil.move(str(path), str(dest))
    return dest


__all__ = ["dir_size", "free_space", "safe_extract_zip", "safe_extract_tar", "copy_tree", "remove_tree", "move_to_trash",
           "PathError", "is_within", "split_rel"]
