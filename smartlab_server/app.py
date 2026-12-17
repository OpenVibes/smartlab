"""The FastAPI app: REST under /api/v1, the worker protocol, the web app at /app/, landing page at /, MCP at /mcp."""

from __future__ import annotations

import asyncio
import time
from contextlib import AsyncExitStack, asynccontextmanager, suppress
from pathlib import Path
from typing import AsyncIterator

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.routing import Mount, Route

from . import __version__
from .ai import AI
from .auth import Auth
from .bus import Bus
from .config import Settings
from .db import DB, LabError
from .guard import Guard
from .hub import Hub
from .colab_api import ColabRunner
from .kaggle import KaggleRunner
from .lab import Lab
from .mcp_tools import create_mcp
from .routes_auth import router as auth_router
from .routes_lab import router as lab_router
from .routes_worker import router as worker_router
from .routes_worker import worker_source
from .sshrt import SSHManager
from .vault import Vault

WEB = Path(__file__).parent / "web"
HTML_CSP = ("default-src 'self'; img-src 'self' data: blob:; media-src 'self' blob:; style-src 'self' 'unsafe-inline'; "
            "script-src 'self'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'")
PLACEHOLDER = """<!doctype html><meta charset="utf-8"><title>Smart Lab</title>
<body style="font:16px system-ui;margin:12vh auto;max-width:34rem;padding:0 1rem">
<h1>Smart Lab</h1><p>The web app isn't in this build. The API is at <a href="/api/docs">/api/docs</a>.</p>"""


class Site(StaticFiles):
    def __init__(self, directory: Path, spa: bool = False) -> None:
        super().__init__(directory=directory, html=True, check_dir=False)
        self.root, self.spa = Path(directory), spa

    async def get_response(self, path: str, scope):  # type: ignore[no-untyped-def]
        if not (self.root / "index.html").is_file():
            return HTMLResponse(PLACEHOLDER)
        try:
            return await super().get_response(path, scope)
        except StarletteHTTPException as e:
            if e.status_code == 404 and self.spa and "." not in path.rsplit("/", 1)[-1]:
                return await super().get_response("index.html", scope)
            if e.status_code == 404 and scope["path"].startswith("/api/"):
                return JSONResponse({"detail": "Not found."}, status_code=404)
            raise


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings.from_env()
    settings.data.mkdir(parents=True, exist_ok=True)
    settings.store.mkdir(parents=True, exist_ok=True)
    db = DB(settings.data / "smartlab.sqlite")
    bus = Bus()
    vault = Vault(settings.data)
    lab = Lab(db, settings.store, bus)
    hub = Hub(lab, vault)
    hub.kaggle = KaggleRunner(lab, hub, settings.data, settings.kaggle_cmd or None, settings.kaggle_poll)
    hub.colab = ColabRunner(lab, hub, settings.data, settings.colab_cmd or None, settings.colab_poll)
    hub.ssh = SSHManager(hub, settings.data, settings.port, worker_source)
    ai = AI(settings.ai, settings.ollama, settings.model)

    @asynccontextmanager
    async def lifespan(a: FastAPI) -> AsyncIterator[None]:
        bus.bind(asyncio.get_running_loop())
        tasks: list[asyncio.Task] = []
        if settings.run_background:
            if not settings.demo:
                hub.recover()
            for r in db.q("SELECT * FROM runtimes WHERE kind='ssh' AND enabled=1"):
                cfg = hub.config(r)
                if cfg.get("autoconnect"):
                    hub.ssh.start(r)

            async def housekeeping() -> None:
                last_purge = 0.0
                while True:
                    await asyncio.sleep(20)
                    try:
                        hub.sweep()
                        if time.time() - last_purge > 3600:
                            last_purge = time.time()
                            await asyncio.to_thread(lab.purge_trash)
                    except Exception:  # noqa: BLE001
                        pass

            tasks.append(asyncio.create_task(housekeeping()))
        if settings.demo:
            from .demo import tick  # noqa: PLC0415
            tasks.append(asyncio.create_task(tick(a)))
        async with AsyncExitStack() as stack:
            for srv in a.state.mcp.values():
                await stack.enter_async_context(srv.session_manager.run())
            yield
        for t in tasks:
            t.cancel()
        for t in tasks:
            with suppress(asyncio.CancelledError):
                await t
        for rid in list(hub.ssh.want):
            hub.ssh.stop(rid)
        await ai.aclose()

    app = FastAPI(title="Smart Lab", version=__version__, docs_url="/api/docs", redoc_url=None,
                  openapi_url="/api/openapi.json", lifespan=lifespan)
    app.state.settings, app.state.db, app.state.bus = settings, db, bus
    app.state.lab, app.state.hub, app.state.ai, app.state.vault = lab, hub, ai, vault
    app.state.auth = Auth(db, settings.registration, settings.session_days)

    app.include_router(auth_router)
    app.include_router(lab_router)
    app.include_router(worker_router)

    app.state.mcp, mcp_asgi = create_mcp(app)
    for path in ("/mcp", "/mcp/"):
        app.router.routes.append(Route(path, endpoint=mcp_asgi, methods=["GET", "POST", "DELETE"], include_in_schema=False))

    @app.exception_handler(LabError)
    async def _err(_: Request, e: LabError) -> JSONResponse:
        return JSONResponse({"detail": e.detail}, status_code=e.status)

    @app.exception_handler(RequestValidationError)
    async def _invalid(_: Request, e: RequestValidationError) -> JSONResponse:
        first = e.errors()[0] if e.errors() else {}
        where = ".".join(str(x) for x in first.get("loc", ())[1:])
        return JSONResponse({"detail": f"{where + ': ' if where else ''}{first.get('msg', 'Invalid request.')}"},
                            status_code=422)

    @app.exception_handler(StarletteHTTPException)
    async def _http(_: Request, e: StarletteHTTPException) -> JSONResponse:
        return JSONResponse({"detail": e.detail if isinstance(e.detail, str) else "Error."}, status_code=e.status_code,
                            headers=getattr(e, "headers", None))

    app.add_middleware(Guard, fastapi_app=app)

    @app.middleware("http")
    async def _headers(request: Request, call_next):  # type: ignore[no-untyped-def]
        r = await call_next(request)
        r.headers.setdefault("X-Content-Type-Options", "nosniff")
        r.headers.setdefault("Referrer-Policy", "no-referrer")
        if not request.url.path.startswith("/api/"):
            r.headers.setdefault("Cache-Control", "no-cache")
        if (r.headers.get("content-type") or "").lower().startswith("text/html") and not request.url.path.startswith("/api/docs"):
            r.headers.setdefault("Content-Security-Policy", HTML_CSP)
        return r

    @app.get("/api/v1/health")
    def health() -> dict[str, object]:
        return {"app": "smartlab", "version": __version__, "ok": True}

    @app.get("/app", include_in_schema=False)
    def app_redirect() -> RedirectResponse:
        return RedirectResponse("/app/")

    app.router.routes.append(Mount("/app", app=Site(WEB / "app", spa=True), name="web"))
    app.router.routes.append(Mount("/", app=Site(WEB / "landing"), name="landing"))
    return app
