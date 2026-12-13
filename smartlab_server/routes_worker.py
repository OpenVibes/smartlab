"""The worker side: workers authenticate with their runtime's slw_ token (Authorization: Bearer)."""

from __future__ import annotations

import base64
import os
import tempfile
from functools import lru_cache
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Request
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel

from .db import Forbidden, Invalid, TooLarge, Unauthorized

router = APIRouter()
AGENT = Path(__file__).parent / "agent"


@lru_cache(maxsize=1)
def worker_source() -> str:
    helper = base64.b64encode((AGENT / "smartlab.py").read_bytes()).decode()
    return (AGENT / "worker.py").read_text().replace("__SMARTLAB_HELPER_B64__", helper, 1)


def _runtime(request: Request) -> dict[str, Any]:
    h = request.headers.get("authorization") or ""
    r = request.app.state.hub.by_token(h[7:].strip() if h.lower().startswith("bearer ") else None)
    if not r:
        raise Unauthorized("Unknown worker token.")
    return r


@router.get("/worker.py", include_in_schema=False)
def download_worker() -> PlainTextResponse:
    return PlainTextResponse(worker_source(), media_type="text/x-python",
                             headers={"Content-Disposition": 'attachment; filename="smartlab-worker.py"'})


@router.get("/smartlab.py", include_in_schema=False)
def download_helper() -> PlainTextResponse:
    """The notebook helper on its own, for running notebooks outside Smart Lab."""
    return PlainTextResponse((AGENT / "smartlab.py").read_text(), media_type="text/x-python",
                             headers={"Content-Disposition": 'attachment; filename="smartlab.py"'})


class Hello(BaseModel):
    info: dict[str, Any] = {}
    sessions: list[str] = []


class Events(BaseModel):
    events: list[dict[str, Any]]


@router.post("/api/v1/worker/hello")
async def hello(body: Hello, request: Request) -> dict[str, Any]:
    r = _runtime(request)
    return request.app.state.hub.hello(r, body.info, body.sessions)


@router.get("/api/v1/worker/poll")
async def poll(request: Request, wait: float = 25) -> list[dict[str, Any]]:
    r = _runtime(request)
    return await request.app.state.hub.poll(r, wait)


@router.post("/api/v1/worker/events")
async def events(body: Events, request: Request) -> dict[str, Any]:
    r = _runtime(request)
    request.app.state.hub.events(r, body.events)
    return {"ok": True}


@router.put("/api/v1/worker/files")
async def upload(request: Request, run: int, path: str) -> dict[str, Any]:
    r = _runtime(request)
    lab = request.app.state.lab
    row = lab.run_row(run)
    if row["runtime_id"] != r["id"]:
        raise Forbidden("That run belongs to another runtime.")
    from .lab import safe_rel  # noqa: PLC0415

    rel = safe_rel(path)
    cap = int(request.app.state.settings.max_upload_gb * (1 << 30))
    fd, tmp = tempfile.mkstemp(prefix="up-", dir=lab.store / row["dir"])
    n = 0
    try:
        with os.fdopen(fd, "wb") as f:
            async for chunk in request.stream():
                n += len(chunk)
                if n > cap:
                    raise TooLarge("That file is over the upload limit.")
                f.write(chunk)
        import asyncio  # noqa: PLC0415

        art = await asyncio.to_thread(lab.put_file, run, rel, Path(tmp))
    except Exception:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise
    if art is None and not rel.startswith(".smartlab/"):
        raise Invalid("Couldn't store that file.")
    return {"ok": True, "size": n}
