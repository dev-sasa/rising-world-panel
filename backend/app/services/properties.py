"""Kommentar- und reihenfolgeerhaltender Parser/Schreiber für server.properties."""
from __future__ import annotations

import os
import re
import shutil
import time
from pathlib import Path
from typing import Any

_KEY_LINE = re.compile(r"^(\s*)([A-Za-z0-9_.\-]+)(\s*=\s*)(.*)$")
_BAD = re.compile(r"[\r\n\x00]")


class Props:
    def __init__(self, text: str = "") -> None:
        self.nl = "\r\n" if "\r\n" in text else "\n"
        self.lines: list[str] = text.splitlines()

    def _index(self) -> dict[str, int]:
        idx: dict[str, int] = {}
        for i, line in enumerate(self.lines):
            if line.lstrip().startswith(("#", "!")):
                continue
            m = _KEY_LINE.match(line)
            if m:
                idx[m.group(2)] = i  # bei Duplikaten gewinnt wie in Java die letzte Zeile
        return idx

    def as_dict(self) -> dict[str, str]:
        out: dict[str, str] = {}
        for k, i in self._index().items():
            m = _KEY_LINE.match(self.lines[i])
            out[k] = m.group(4) if m else ""
        return out

    def get(self, key: str, default: str | None = None) -> str | None:
        return self.as_dict().get(key, default)

    def set(self, key: str, value: Any) -> None:
        value = str(value)
        if _BAD.search(value):
            raise ValueError(f"{key}: Zeilenumbrüche sind nicht erlaubt")
        if not re.fullmatch(r"[A-Za-z0-9_.\-]+", key):
            raise ValueError(f"Ungültiger Schlüssel: {key}")
        idx = self._index()
        if key in idx:
            m = _KEY_LINE.match(self.lines[idx[key]])
            assert m
            self.lines[idx[key]] = f"{m.group(1)}{m.group(2)}{m.group(3)}{value}"
        else:
            self.lines.append(f"{key}={value}")

    def text(self) -> str:
        return self.nl.join(self.lines) + self.nl if self.lines else ""


def read_props(path: Path) -> Props:
    if not path.is_file():
        raise FileNotFoundError(f"{path} nicht gefunden")
    return Props(path.read_text(encoding="utf-8", errors="replace"))


def backup_config(path: Path, backup_root: Path, keep: int = 60) -> Path | None:
    """Legt vor jeder Änderung eine Kopie ab (data/config-backups)."""
    if not path.is_file():
        return None
    backup_root.mkdir(parents=True, exist_ok=True)
    dest = backup_root / f"{path.name}.{time.strftime('%Y%m%d-%H%M%S')}"
    n = 1
    while dest.exists():
        dest = backup_root / f"{path.name}.{time.strftime('%Y%m%d-%H%M%S')}-{n}"
        n += 1
    shutil.copy2(path, dest)
    files = sorted(backup_root.glob(f"{path.name}.*"))
    for old in files[:-keep]:
        old.unlink(missing_ok=True)
    return dest


def write_atomic(path: Path, text: str) -> None:
    tmp = path.with_name(path.name + ".panel-tmp")
    tmp.write_text(text, encoding="utf-8", newline="")
    try:
        shutil.copymode(path, tmp)
    except OSError:
        pass
    os.replace(tmp, path)
