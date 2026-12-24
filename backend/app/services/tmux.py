"""tmux-Anbindung. Es werden ausschließlich feste Argumentlisten genutzt (keine Shell)."""
from __future__ import annotations

import re
import shlex
import shutil
import subprocess
from typing import Callable

_CTRL = re.compile(r"[\x00-\x08\x0a-\x1f\x7f]")


class TmuxError(RuntimeError):
    pass


class Tmux:
    def __init__(self, runner: Callable[..., subprocess.CompletedProcess] | None = None) -> None:
        self._runner = runner or subprocess.run

    def available(self) -> bool:
        return shutil.which("tmux") is not None

    def _run(self, args: list[str], check: bool = False) -> subprocess.CompletedProcess:
        try:
            proc = self._runner(["tmux", *args], capture_output=True, text=True, timeout=15, shell=False)
        except FileNotFoundError as exc:
            raise TmuxError("tmux ist nicht installiert (apt install tmux).") from exc
        except subprocess.TimeoutExpired as exc:
            raise TmuxError("tmux antwortet nicht (Timeout).") from exc
        if check and proc.returncode != 0:
            raise TmuxError((proc.stderr or proc.stdout or "tmux-Fehler").strip())
        return proc

    def has_session(self, name: str) -> bool:
        try:
            return self._run(["has-session", "-t", f"={name}"]).returncode == 0
        except TmuxError:
            return False

    def new_session(self, name: str, cwd: str) -> None:
        self._run(["new-session", "-d", "-s", name, "-c", cwd, "-x", "200", "-y", "50"], check=True)

    def send_line(self, name: str, text: str) -> None:
        """Sendet `text` wörtlich (keine tmux-Tastennamen) und drückt Enter."""
        if _CTRL.search(text):
            raise TmuxError("Steuerzeichen sind in Konsolenbefehlen nicht erlaubt.")
        self._run(["send-keys", "-t", f"={name}:", "-l", "--", text], check=True)
        self._run(["send-keys", "-t", f"={name}:", "Enter"], check=True)

    def capture(self, name: str, lines: int = 500) -> str:
        proc = self._run(["capture-pane", "-p", "-J", "-t", f"={name}:", "-S", f"-{int(lines)}"])
        return proc.stdout if proc.returncode == 0 else ""

    def pipe_to_file(self, name: str, path: str) -> None:
        self._run(["pipe-pane", "-t", f"={name}:", f"cat >> {shlex.quote(path)}"], check=True)

    def kill_session(self, name: str) -> None:
        self._run(["kill-session", "-t", f"={name}"])
