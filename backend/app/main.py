"""FastAPI-Anwendung."""
from __future__ import annotations

import asyncio
import contextlib
import os
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse

from .config import load_env
from .context import Context
from .paths import PathError
from .routers import auth, discord_auth, game, ops, server
from .services import metrics, scheduler
from .version import __version__

CSP = ("default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
       "connect-src 'self' ws: wss:; frame-ancestors 'none'; base-uri 'self'; form-action 'self'")


async def _watchdog(ctx: Context) -> None:
    while True:
        try:
            msg = await ctx.server.watchdog_tick()
            if msg:
                from .auth_service import audit

                audit(ctx, "system", None, "server.watchdog", detail=msg)
        except Exception:  # noqa: BLE001
            pass
        await asyncio.sleep(10)


def create_app() -> FastAPI:
    env = load_env()
    ctx = Context(env)

    @contextlib.asynccontextmanager
    async def lifespan(app: FastAPI):
        tasks: list[asyncio.Task] = []
        if not env.disable_background:
            if ctx.tmux.available() and ctx.server.is_running():
                with contextlib.suppress(Exception):  # Konsolenaufzeichnung an laufende Sitzung anhängen
                    ctx.console_log().parent.mkdir(parents=True, exist_ok=True)
                    ctx.tmux.pipe_to_file(ctx.s("tmux_session"), str(ctx.console_log()))
            tasks = [asyncio.create_task(c) for c in (ctx.logwatch.run(), metrics.run(ctx), scheduler.run(ctx), _watchdog(ctx))]
            if ctx.s("autostart_with_panel") and not ctx.server.is_running():
                async def autostart() -> None:
                    with contextlib.suppress(Exception):
                        await ctx.server.start()
                tasks.append(asyncio.create_task(autostart()))
        yield
        for t in tasks:
            t.cancel()
        ctx.db.close()

    app = FastAPI(title="Rising World Server Manager", version=__version__, lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    app.state.ctx = ctx

    @app.middleware("http")
    async def security_headers(request: Request, call_next):
        resp = await call_next(request)
        resp.headers.setdefault("X-Content-Type-Options", "nosniff")
        resp.headers.setdefault("X-Frame-Options", "DENY")
        resp.headers.setdefault("Referrer-Policy", "same-origin")
        resp.headers.setdefault("Content-Security-Policy", CSP)
        if request.url.path.startswith("/api/"):
            resp.headers.setdefault("Cache-Control", "no-store")
        return resp

    for r in (auth.router, discord_auth.router, server.router, game.router, ops.router):
        app.include_router(r)

    @app.exception_handler(FileNotFoundError)
    async def _nf(_: Request, exc: FileNotFoundError):
        return JSONResponse({"detail": f"Datei oder Verzeichnis nicht gefunden: {exc.filename or exc}"}, status_code=404)

    @app.exception_handler(PathError)
    async def _pe(_: Request, exc: PathError):
        return JSONResponse({"detail": str(exc)}, status_code=400)

    @app.exception_handler(PermissionError)
    async def _perm(_: Request, exc: PermissionError):
        return JSONResponse({"detail": f"Zugriff verweigert (Dateirechte des Panel-Benutzers prüfen): {exc.filename or exc}"}, status_code=500)

    @app.get("/api/health")
    def health():
        return {"ok": True}

    dist = env.frontend_dir
    if dist and dist.is_dir():
        index = dist / "index.html"

        @app.get("/{path:path}", include_in_schema=False)
        def spa(path: str):
            if path.startswith("api/"):
                raise HTTPException(404, "Nicht gefunden")
            candidate = (dist / path).resolve()
            if path and candidate.is_file() and str(candidate).startswith(str(dist.resolve()) + os.sep):
                return FileResponse(candidate)
            return FileResponse(index)

    return app
