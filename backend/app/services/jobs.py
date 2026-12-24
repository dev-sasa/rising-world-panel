"""Hintergrund-Jobs mit Log/Fortschritt und eine Sperre für exklusive Operationen."""
from __future__ import annotations

import asyncio
import time
import traceback
import uuid
from collections import OrderedDict
from contextlib import contextmanager
from typing import Any, Awaitable, Callable, Iterator

from fastapi import HTTPException


class Job:
    def __init__(self, kind: str, title: str, user: str) -> None:
        self.id = uuid.uuid4().hex[:12]
        self.kind = kind
        self.title = title
        self.user = user
        self.status = "queued"  # queued running done failed
        self.progress: float | None = None
        self.lines: list[str] = []
        self.started = time.time()
        self.finished: float | None = None
        self.result: dict[str, Any] | None = None
        self.error: str | None = None

    def add(self, message: str) -> None:
        self.lines.append(f"{time.strftime('%H:%M:%S')} {message}")
        if len(self.lines) > 2000:
            del self.lines[:500]

    def to_dict(self, tail: int = 300) -> dict[str, Any]:
        return {
            "id": self.id, "kind": self.kind, "title": self.title, "user": self.user, "status": self.status,
            "progress": self.progress, "log": self.lines[-tail:], "started": self.started,
            "finished": self.finished, "result": self.result, "error": self.error,
        }


class OpGuard:
    """Verhindert gleichzeitige exklusive Operationen (Backup, Update, Restore, Start/Stop ...)."""

    def __init__(self) -> None:
        self.current: str | None = None

    def acquire(self, name: str) -> None:
        if self.current:
            raise HTTPException(409, f"Eine andere Operation läuft bereits: {self.current}")
        self.current = name

    def release(self) -> None:
        self.current = None

    def ensure_free(self) -> None:
        if self.current:
            raise HTTPException(409, f"Eine andere Operation läuft bereits: {self.current}")

    @contextmanager
    def hold(self, name: str) -> Iterator[None]:
        self.acquire(name)
        try:
            yield
        finally:
            self.release()


class JobManager:
    def __init__(self) -> None:
        self.jobs: "OrderedDict[str, Job]" = OrderedDict()
        self._tasks: set[asyncio.Task] = set()

    def create(self, kind: str, title: str, user: str) -> Job:
        job = Job(kind, title, user)
        self.jobs[job.id] = job
        while len(self.jobs) > 60:
            self.jobs.popitem(last=False)
        return job

    async def execute(self, job: Job, fn: Callable[[Job], Awaitable[Any]]) -> None:
        job.status = "running"
        try:
            res = await fn(job)
            job.result = res if isinstance(res, dict) else ({"value": res} if res is not None else None)
            job.status = "done"
            job.progress = 100.0
        except HTTPException as exc:
            job.status, job.error = "failed", str(exc.detail)
            job.add(f"FEHLER: {exc.detail}")
        except Exception as exc:  # noqa: BLE001
            job.status, job.error = "failed", str(exc) or exc.__class__.__name__
            job.add(f"FEHLER: {job.error}")
            job.add(traceback.format_exc(limit=3))
        finally:
            job.finished = time.time()

    def keep(self, task: asyncio.Task) -> None:
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    def get(self, job_id: str) -> Job | None:
        return self.jobs.get(job_id)

    def list(self) -> list[Job]:
        return list(reversed(self.jobs.values()))
