"""Pfadsicherheit: Path-Traversal, Symlink-Umgehung, sichere Namen."""
from __future__ import annotations

import os
import re
from pathlib import Path


class PathError(ValueError):
    """Pfad verstößt gegen die Sicherheitsregeln."""


_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 _.\-]{0,63}$")


def check_name(name: str, what: str = "Name") -> str:
    if not isinstance(name, str) or not _NAME.match(name) or name.endswith((" ", ".")) or ".." in name:
        raise PathError(f"{what} ungültig: erlaubt sind Buchstaben, Ziffern, Leerzeichen, _ . - (max. 64 Zeichen)")
    return name


def _norm(p: Path | str) -> str:
    return os.path.normcase(str(p))


def is_within(child: Path, base: Path) -> bool:
    c, b = _norm(child), _norm(base)
    if c == b:
        return True
    return c.startswith(b.rstrip("\\/") + os.sep)


def split_rel(rel: str) -> list[str]:
    if not isinstance(rel, str) or "\x00" in rel:
        raise PathError("Ungültiger Pfad")
    if re.match(r"^([A-Za-z]:|[\\/])", rel) and rel.strip() not in {"/", ""}:
        raise PathError("Absolute Pfade sind nicht erlaubt")
    parts = [p for p in re.split(r"[\\/]+", rel) if p not in ("", ".")]
    if any(p == ".." for p in parts):
        raise PathError("'..' ist nicht erlaubt")
    return parts


def resolve_within(base: Path, rel: str, *, follow_final: bool = True) -> Path:
    """Löst `rel` unterhalb von `base` auf und stellt sicher, dass das Ergebnis (nach Auflösen
    aller Symlinks) innerhalb von `base` liegt. Bei follow_final=False wird der letzte
    Bestandteil nicht aufgelöst (zum Löschen/Umbenennen von Symlinks selbst)."""
    base_real = Path(os.path.realpath(base))
    parts = split_rel(rel)
    target = base_real.joinpath(*parts)
    if follow_final or not parts:
        real = Path(os.path.realpath(target))
    else:
        real = Path(os.path.realpath(target.parent)) / target.name
    if not is_within(real, base_real):
        raise PathError("Pfad liegt außerhalb des freigegebenen Verzeichnisses")
    return real
