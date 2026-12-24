"""Liest die von tmux (pipe-pane) mitgeschnittene Serverausgabe und verteilt sie an WebSocket-Clients."""
from __future__ import annotations

import asyncio
import re
import time
from collections import deque
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from ..context import Context

ANSI = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]|\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)|\x1b[()][A-Za-z0-9]|\x1b[=>]")
ERR = re.compile(r"(?i)\b(error|exception|fatal|severe|crash)\b")
WARN = re.compile(r"(?i)\b(warn|warning)\b")


def clean_line(raw: str) -> str:
    return ANSI.sub("", raw).replace("\r", "").rstrip()


def level_of(text: str) -> str:
    if ERR.search(text):
        return "error"
    if WARN.search(text):
        return "warn"
    return "info"


class LogWatcher:
    def __init__(self, ctx: "Context") -> None:
        self.ctx = ctx
        self.ring: deque[dict[str, Any]] = deque(maxlen=3000)
        self.subscribers: set[asyncio.Queue] = set()
        self._pos = 0
        self._partial = ""
        self._primed = False

    def subscribe(self) -> asyncio.Queue:
        q: asyncio.Queue = asyncio.Queue(maxsize=2000)
        self.subscribers.add(q)
        return q

    def unsubscribe(self, q: asyncio.Queue) -> None:
        self.subscribers.discard(q)

    def snapshot(self, n: int = 500) -> list[dict[str, Any]]:
        return list(self.ring)[-n:]

    def _prime(self) -> None:
        """Beim Start die letzten ~256 KB der vorhandenen Konsolenaufzeichnung laden."""
        path = self.ctx.console_log()
        self._primed = True
        if not path.exists():
            self._pos = 0
            return
        size = path.stat().st_size
        start = max(0, size - 256 * 1024)
        with open(path, "rb") as fh:
            fh.seek(start)
            data = fh.read().decode("utf-8", "replace")
        lines = data.split("\n")
        if start:
            lines = lines[1:]
        for raw in lines:
            text = clean_line(raw)
            if text:
                self.ring.append({"ts": None, "text": text, "level": level_of(text)})
        self._pos = size

    def read_new(self) -> list[dict[str, Any]]:
        path = self.ctx.console_log()
        if not self._primed:
            self._prime()
            return []
        if not path.exists():
            return []
        size = path.stat().st_size
        if size < self._pos:  # Datei wurde gekürzt/rotiert
            self._pos, self._partial = 0, ""
        if size == self._pos:
            return []
        with open(path, "rb") as fh:
            fh.seek(self._pos)
            chunk = fh.read(1024 * 1024)
        self._pos += len(chunk)
        data = self._partial + chunk.decode("utf-8", "replace")
        parts = data.split("\n")
        self._partial = parts.pop()
        out = []
        for raw in parts:
            text = clean_line(raw)
            if text:
                out.append({"ts": time.time(), "text": text, "level": level_of(text)})
        return out

    def handle(self, entries: list[dict[str, Any]]) -> None:
        from .players import process_line

        ready = self.ctx.s("ready_marker")
        for entry in entries:
            self.ring.append(entry)
            if ready and ready in entry["text"]:
                self.ctx.server.mark_ready()
            process_line(self.ctx, entry["text"])
            for q in list(self.subscribers):
                try:
                    q.put_nowait(entry)
                except asyncio.QueueFull:
                    self.subscribers.discard(q)  # zu langsamer Client; er verbindet sich neu

    async def run(self) -> None:
        while True:
            try:
                new = await asyncio.to_thread(self.read_new)
                if new:
                    self.handle(new)
            except Exception:  # noqa: BLE001 - Watcher darf nie sterben
                pass
            await asyncio.sleep(0.5)
