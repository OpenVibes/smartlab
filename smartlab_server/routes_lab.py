"""REST API for the lab: projects, notebooks, live sessions, runs, models, runtimes, AI, activity, live events."""

from __future__ import annotations

import asyncio
import json
import os
import tempfile
import zipfile
from typing import Any

from fastapi import APIRouter, File, Form, Request, UploadFile
from fastapi.responses import FileResponse, PlainTextResponse, Response, StreamingResponse
from pydantic import BaseModel, Field

from . import colab
from . import nb as nbf
from .db import Invalid, NotFound
from .deps import current, need_full, need_owner
from .hub import ACCELERATORS, COLAB_ACCELERATORS, Hub
from .lab import Lab

router = APIRouter(prefix="/api/v1")


def L(request: Request) -> Lab:
    return request.app.state.lab


def H(request: Request) -> Hub:
    return request.app.state.hub


def server_url(request: Request) -> str:
    s = request.app.state.settings
    if s.public_url:
        return s.public_url
    return f"{request.url.scheme}://{request.headers.get('host') or f'127.0.0.1:{s.port}'}"


# ---------------------------------------------------------------------------- overview

@router.get("/overview")
async def overview(request: Request) -> dict[str, Any]:
    current(request)
    lab = L(request)
    disk = await asyncio.to_thread(lab.disk)
    return {"counts": lab.overview(), "disk": disk, "ai": await request.app.state.ai.status(),
            "runtimes": H(request).list(), "recent_runs": lab.runs(limit=8), "server": server_url(request)}


# ---------------------------------------------------------------------------- projects

class ProjectIn(BaseModel):
    name: str
    description: str = ""


class ProjectPatch(BaseModel):
    name: str | None = None
    description: str | None = None


@router.get("/projects")
def projects(request: Request) -> dict[str, Any]:
    current(request)
    return {"projects": L(request).projects()}


@router.post("/projects")
def create_project(body: ProjectIn, request: Request) -> dict[str, Any]:
    c = need_full(request)
    return {"project": L(request).create_project(body.name, body.description, c.actor)}


@router.patch("/projects/{ref}")
def patch_project(ref: str, body: ProjectPatch, request: Request) -> dict[str, Any]:
    c = need_full(request)
    return {"project": L(request).update_project(ref, body.name, body.description, c.actor)}


# ---------------------------------------------------------------------------- notebooks

class NotebookIn(BaseModel):
    project: str | int
    name: str
    cells: list[dict[str, Any]] | None = None
    notebook: dict[str, Any] | None = None
    script: str | None = None


class NotebookSave(BaseModel):
    cells: list[dict[str, Any]]
    rev: int | None = None
    metadata: dict[str, Any] | None = None


class NotebookPatch(BaseModel):
    name: str | None = None
    runtime_id: int | None = None


class ExecIn(BaseModel):
    runtime: str | int
    code: str = Field(max_length=2_000_000)
    cell_id: str | None = None


class SessionOp(BaseModel):
    runtime: str | int
    op: str = "start"


class CompleteIn(BaseModel):
    runtime: str | int
    code: str
    cursor: int


class RunIn(BaseModel):
    runtime: str | int
    params: dict[str, Any] = {}
    options: dict[str, Any] = {}
    title: str = ""


@router.get("/notebooks")
def notebooks(request: Request, project: str | None = None, trashed: bool = False) -> dict[str, Any]:
    current(request)
    return {"notebooks": L(request).notebooks(project, trashed)}


@router.post("/notebooks")
def create_notebook(body: NotebookIn, request: Request) -> dict[str, Any]:
    c = need_full(request)
    doc = None
    if body.notebook:
        doc = body.notebook
    elif body.script is not None:
        doc = nbf.from_script(body.script)
    elif body.cells is not None:
        doc = {"cells": [{"cell_type": x.get("cell_type") or x.get("type") or "code", "source": nbf.text(x.get("source")),
                          "metadata": x.get("metadata") or {}} for x in body.cells]}
    return {"notebook": L(request).create_nb(body.project, body.name, doc, c.actor)}


@router.post("/notebooks/import")
async def import_notebook(request: Request, project: str = Form(...), file: UploadFile = File(...)) -> dict[str, Any]:
    c = need_full(request)
    raw = await file.read(nbf.MAX_NOTEBOOK + 1)
    name = os.path.basename(file.filename or "notebook")
    if name.endswith(".py"):
        doc = nbf.from_script(raw.decode("utf-8", "replace"))
    else:
        doc = nbf.parse(raw)
    stem = name.rsplit(".", 1)[0]
    return {"notebook": L(request).create_nb(project, stem, doc, c.actor)}


@router.get("/notebooks/{ref}")
async def get_notebook(ref: str, request: Request) -> dict[str, Any]:
    current(request)
    lab, hub = L(request), H(request)
    n, doc = lab.read_nb(ref)
    sessions = [hub.session_out(s) for s in hub.sessions.values() if s.notebook_id == n["id"] and s.mode == "interactive"]
    # outputs still streaming in are newer than the file: send them too
    live = {}
    for s in hub.sessions.values():
        if s.notebook_id == n["id"]:
            for eid in s.execs:
                x = hub.execs.get(eid)
                if x and x.cell_id and x.status in ("queued", "running"):
                    live[x.cell_id] = x.out()
    return {"notebook": lab.nb_out(n), "doc": doc, "sessions": sessions, "live": live}


@router.put("/notebooks/{ref}")
def save_notebook(ref: str, body: NotebookSave, request: Request) -> dict[str, Any]:
    c = need_full(request)
    return L(request).save_nb(ref, body.cells, body.rev, c.actor, body.metadata)


@router.patch("/notebooks/{ref}")
def patch_notebook(ref: str, body: NotebookPatch, request: Request) -> dict[str, Any]:
    c = need_full(request)
    lab = L(request)
    if body.runtime_id is not None:
        lab.set_nb_runtime(ref, body.runtime_id or None)
    if body.name:
        return {"notebook": lab.rename_nb(ref, body.name, c.actor)}
    return {"notebook": lab.nb_out(lab.nb_row(ref))}


@router.delete("/notebooks/{ref}")
def trash_notebook(ref: str, request: Request) -> dict[str, Any]:
    c = need_full(request)
    return {"notebook": L(request).trash_nb(ref, c.actor)}


@router.post("/notebooks/{nid}/restore")
def restore_notebook(nid: int, request: Request) -> dict[str, Any]:
    c = need_full(request)
    return {"notebook": L(request).trash_nb(nid, c.actor, restore=True)}


@router.get("/notebooks/{ref}/download")
def download_notebook(ref: str, request: Request) -> Response:
    current(request)
    n, doc = L(request).read_nb(ref)
    return Response(nbf.to_disk(doc), media_type="application/x-ipynb+json",
                    headers={"Content-Disposition": f'attachment; filename="{n["slug"]}.ipynb"'})


@router.get("/notebooks/{ref}/checkpoints")
def checkpoints(ref: str, request: Request) -> dict[str, Any]:
    current(request)
    return {"checkpoints": L(request).checkpoints(ref)}


@router.get("/notebooks/{ref}/checkpoints/{rev}")
def checkpoint(ref: str, rev: int, request: Request) -> dict[str, Any]:
    current(request)
    return {"doc": L(request).checkpoint_doc(ref, rev)}


@router.post("/notebooks/{ref}/checkpoints/{rev}/restore")
def restore_checkpoint(ref: str, rev: int, request: Request) -> dict[str, Any]:
    c = need_full(request)
    return L(request).restore_checkpoint(ref, rev, c.actor)


@router.post("/notebooks/{ref}/exec")
async def exec_cell(ref: str, body: ExecIn, request: Request) -> dict[str, Any]:
    c = need_full(request)
    hub = H(request)
    n = L(request).nb_row(ref)
    s = hub.session_for(n["id"], body.runtime, c.actor)
    assert s is not None
    x = hub.execute(s, body.code, c.actor, body.cell_id)
    return {"exec": x.out(False), "session": hub.session_out(s)}


@router.post("/notebooks/{ref}/session")
async def session_op(ref: str, body: SessionOp, request: Request) -> dict[str, Any]:
    c = need_full(request)
    hub = H(request)
    n = L(request).nb_row(ref)
    if body.op == "start":
        s = hub.session_for(n["id"], body.runtime, c.actor)
        return {"session": hub.session_out(s)}  # type: ignore[arg-type]
    s = hub.session_for(n["id"], body.runtime, c.actor, create=False)
    if not s:
        return {"session": None}
    hub.control(s, body.op)
    return {"session": hub.session_out(s) if body.op != "stop" else None}


@router.post("/notebooks/{ref}/complete")
async def complete(ref: str, body: CompleteIn, request: Request) -> dict[str, Any]:
    c = need_full(request)
    hub = H(request)
    n = L(request).nb_row(ref)
    s = hub.session_for(n["id"], body.runtime, c.actor, create=False)
    if not s or s.state not in ("idle",):
        return {"matches": []}
    got = await hub.ask(s, "complete", 3.0, code=body.code[-20000:], cursor=body.cursor)
    return got or {"matches": []}


@router.get("/notebooks/{ref}/vars")
async def variables(ref: str, request: Request, runtime: str) -> dict[str, Any]:
    c = current(request)
    hub = H(request)
    n = L(request).nb_row(ref)
    s = hub.session_for(n["id"], runtime, c.actor, create=False)
    if not s:
        return {"vars": [], "session": False}
    got = await hub.ask(s, "vars", 8.0)
    return {"session": True, **(got or {"vars": [], "timeout": True})}


@router.post("/notebooks/{ref}/runs")
async def run_notebook(ref: str, body: RunIn, request: Request) -> dict[str, Any]:
    c = need_full(request)
    return {"run": H(request).start_batch(ref, body.runtime, c.actor, body.params, body.options, body.title)}


# ---------------------------------------------------------------------------- runs

class RunPatch(BaseModel):
    notes: str | None = None
    tags: list[str] | None = None
    starred: bool | None = None
    title: str | None = None


class RerunIn(BaseModel):
    runtime: str | int | None = None
    params: dict[str, Any] | None = None
    options: dict[str, Any] | None = None


@router.get("/runs")
def runs(request: Request, project: str | None = None, notebook: str | None = None, status: str = "",
         runtime: int | None = None, mode: str = "", q: str = "", limit: int = 100, starred: bool = False) -> dict[str, Any]:
    current(request)
    return {"runs": L(request).runs(project, notebook, status, runtime, mode, q, limit, starred)}


@router.get("/runs/{rid}")
def run(rid: int, request: Request) -> dict[str, Any]:
    current(request)
    lab = L(request)
    return {"run": lab.run_out(lab.run_row(rid), full=True)}


@router.get("/runs/{rid}/execs")
async def run_execs(rid: int, request: Request) -> dict[str, Any]:
    current(request)
    lab, hub = L(request), H(request)
    rows = lab.execs(rid, 2000)
    for e in rows:                      # live outputs beat the stored ones
        x = hub.execs.get(e["id"])
        if x and x.status in ("queued", "running"):
            e.update(status=x.status, outputs=x.outputs)
    return {"execs": rows}


@router.get("/runs/{rid}/notebook")
def run_notebook_doc(rid: int, request: Request) -> dict[str, Any]:
    current(request)
    return {"doc": L(request).executed(rid)}


@router.get("/runs/{rid}/metrics")
def run_metrics(rid: int, request: Request, keys: str = "") -> dict[str, Any]:
    current(request)
    return {"metrics": L(request).metrics(rid, [k for k in keys.split(",") if k] or None)}


@router.get("/runs/{rid}/files/{path:path}")
def run_file(rid: int, path: str, request: Request, download: bool = False) -> FileResponse:
    current(request)
    p = L(request).artifact_path(rid, path)
    inline = not download and _inline_ok(p.name)
    return FileResponse(p, filename=p.name, content_disposition_type="inline" if inline else "attachment",
                        headers={"Content-Security-Policy": "sandbox", "X-Content-Type-Options": "nosniff"})


def _inline_ok(name: str) -> bool:
    return name.lower().rsplit(".", 1)[-1] in ("png", "jpg", "jpeg", "gif", "webp", "txt", "csv", "json", "log",
                                               "md", "pdf", "mp4", "wav", "mp3", "tsv", "yaml", "yml")


@router.get("/runs/{rid}/log")
def run_log(rid: int, request: Request) -> PlainTextResponse:
    current(request)
    lab = L(request)
    r = lab.run_row(rid)
    for name in ("kaggle.txt", "journal.md"):
        f = lab.store / r["dir"] / name
        if f.exists():
            return PlainTextResponse(f.read_text(errors="replace")[-2_000_000:])
    return PlainTextResponse("")


@router.patch("/runs/{rid}")
def patch_run(rid: int, body: RunPatch, request: Request) -> dict[str, Any]:
    c = need_full(request)
    return {"run": L(request).update_run(rid, c.actor, body.notes, body.tags, body.starred, body.title)}


@router.post("/runs/{rid}/cancel")
async def cancel_run(rid: int, request: Request) -> dict[str, Any]:
    c = need_full(request)
    return {"run": H(request).cancel(rid, c.actor)}


@router.post("/runs/{rid}/rerun")
async def rerun(rid: int, body: RerunIn, request: Request) -> dict[str, Any]:
    c = need_full(request)
    lab = L(request)
    r = lab.run_row(rid)
    if not r["notebook_id"]:
        raise Invalid("Only notebook runs can be run again.")
    from .db import jload  # noqa: PLC0415

    return {"run": H(request).start_batch(
        r["notebook_id"], body.runtime or r["runtime_id"], c.actor,
        body.params if body.params is not None else jload(r["params"], {}),
        body.options if body.options is not None else jload(r["options"], {}), "")}


@router.delete("/runs/{rid}")
def delete_run(rid: int, request: Request) -> dict[str, Any]:
    c = need_full(request)
    L(request).delete_run(rid, c.actor)
    return {"ok": True}


@router.get("/compare")
def compare(request: Request, runs: str) -> dict[str, Any]:
    current(request)
    ids = [int(x) for x in runs.split(",") if x.strip().isdigit()]
    if len(ids) < 1:
        raise Invalid("Give run ids: ?runs=1,2,3")
    return L(request).compare(ids)


# ---------------------------------------------------------------------------- models

class VersionPatch(BaseModel):
    stage: str | None = None
    note: str | None = None


@router.get("/models")
def models(request: Request, project: str | None = None) -> dict[str, Any]:
    current(request)
    return {"models": L(request).models(project)}


@router.get("/models/{ref}")
def model(ref: str, request: Request) -> dict[str, Any]:
    current(request)
    return {"model": L(request).model(ref)}


@router.patch("/models/versions/{vid}")
def patch_version(vid: int, body: VersionPatch, request: Request) -> dict[str, Any]:
    c = need_full(request)
    return {"version": L(request).update_version(vid, c.actor, body.stage, body.note)}


@router.get("/models/versions/{vid}/files/{path:path}")
def version_file(vid: int, path: str, request: Request) -> FileResponse:
    current(request)
    p = L(request).version_file(vid, path)
    return FileResponse(p, filename=p.name, content_disposition_type="attachment")


@router.get("/models/versions/{vid}/download")
def version_zip(vid: int, request: Request) -> FileResponse:
    current(request)
    lab = L(request)
    v = lab.db.one("SELECT v.*, m.name FROM model_versions v JOIN models m ON m.id=v.model_id WHERE v.id=?", (vid,))
    if not v:
        raise NotFound("No such model version.")
    root = lab.store / v["dir"]
    tmp = tempfile.NamedTemporaryFile(prefix="model-", suffix=".zip", delete=False, dir=request.app.state.settings.data)
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_STORED) as z:
        for f in sorted(root.rglob("*")):
            if f.is_file():
                z.write(f, f"{v['name']}-v{v['version']}/{f.relative_to(root)}")
    tmp.close()
    from starlette.background import BackgroundTask  # noqa: PLC0415

    return FileResponse(tmp.name, filename=f"{v['name']}-v{v['version']}.zip",
                        background=BackgroundTask(os.unlink, tmp.name))


# ---------------------------------------------------------------------------- runtimes

class RuntimeIn(BaseModel):
    name: str = ""
    kind: str
    config: dict[str, Any] = {}


class RuntimePatch(BaseModel):
    name: str | None = None
    config: dict[str, Any] | None = None
    enabled: bool | None = None


@router.get("/runtimes")
async def runtimes(request: Request) -> dict[str, Any]:
    current(request)
    hub = H(request)
    out = hub.list()
    if hub.ssh is not None:
        for r in out:
            if r["kind"] == "ssh":
                r["error"] = hub.ssh.error(r["id"])
    return {"runtimes": out, "accelerators": list(ACCELERATORS), "colab_accelerators": list(COLAB_ACCELERATORS),
            "server": server_url(request)}


@router.post("/runtimes")
async def create_runtime(body: RuntimeIn, request: Request) -> dict[str, Any]:
    c = need_owner(request)
    return {"runtime": H(request).create(body.name, body.kind, body.config, c.actor), "server": server_url(request)}


@router.patch("/runtimes/{ref}")
async def patch_runtime(ref: str, body: RuntimePatch, request: Request) -> dict[str, Any]:
    c = need_owner(request)
    return {"runtime": H(request).update(ref, c.actor, body.name, body.config, body.enabled)}


@router.delete("/runtimes/{ref}")
async def delete_runtime(ref: str, request: Request) -> dict[str, Any]:
    c = need_owner(request)
    H(request).delete(ref, c.actor)
    return {"ok": True}


@router.post("/runtimes/{ref}/token")
async def runtime_token(ref: str, request: Request) -> dict[str, Any]:
    c = need_owner(request)
    return {"runtime": H(request).new_token(ref, c.actor), "server": server_url(request)}


@router.post("/runtimes/{ref}/colab-cell")
async def colab_cell(ref: str, request: Request) -> dict[str, Any]:
    c = need_owner(request)
    hub = H(request)
    r = hub.row(ref)
    if r["kind"] != "colab":
        raise Invalid("That isn't a Colab runtime.")
    token = hub.new_token(r["id"], c.actor)["worker_token"]
    cfg = hub.config(r, secrets_=True)
    return {"cell": colab.cell(server_url(request), token, cfg.get("authkey") or "", r["name"]),
            "has_authkey": bool(cfg.get("authkey"))}


class GoogleCode(BaseModel):
    code: str


def _colab_api_runtime(request: Request, ref: str) -> dict[str, Any]:
    hub = H(request)
    r = hub.row(ref)
    if not hub.colab_api(r):
        raise Invalid("That isn't a Colab runtime that goes through Google's API (Settings → How it connects).")
    return r


@router.post("/runtimes/{ref}/google/start")
async def google_start(ref: str, request: Request) -> dict[str, Any]:
    need_owner(request)
    r = _colab_api_runtime(request, ref)
    return {"url": H(request).colab.signin.start(r["id"])}


@router.post("/runtimes/{ref}/google/finish")
async def google_finish(ref: str, body: GoogleCode, request: Request) -> dict[str, Any]:
    c = need_owner(request)
    r = _colab_api_runtime(request, ref)
    hub = H(request)
    rt = await asyncio.to_thread(hub.colab.finish_signin, r["id"], body.code, c.actor)
    return {"runtime": rt}


@router.post("/runtimes/{ref}/google/forget")
async def google_forget(ref: str, request: Request) -> dict[str, Any]:
    c = need_owner(request)
    r = _colab_api_runtime(request, ref)
    return {"runtime": H(request).colab.forget(r["id"], c.actor)}


@router.post("/runtimes/{ref}/connect")
async def connect_runtime(ref: str, request: Request) -> dict[str, Any]:
    need_owner(request)
    hub = H(request)
    r = hub.row(ref)
    if r["kind"] != "ssh" or hub.ssh is None:
        raise Invalid("Only SSH runtimes are connected from here; machines and Colab connect themselves.")
    hub.ssh.start(r)
    return {"runtime": hub.out(hub.row(r["id"]))}


@router.post("/runtimes/{ref}/disconnect")
async def disconnect_runtime(ref: str, request: Request) -> dict[str, Any]:
    need_owner(request)
    hub = H(request)
    r = hub.row(ref)
    if hub.ssh is not None and r["kind"] == "ssh":
        hub.ssh.stop(r["id"])
    for s in [s for s in hub.sessions.values() if s.runtime_id == r["id"]]:
        hub.control(s, "stop")
    hub.L(r["id"]).last_seen = 0
    hub.lab.emit("runtimes")
    return {"runtime": hub.out(hub.row(r["id"]))}


@router.post("/runtimes/{ref}/test")
async def test_runtime(ref: str, request: Request) -> dict[str, Any]:
    need_owner(request)
    hub = H(request)
    r = hub.row(ref)
    if r["kind"] == "kaggle":
        return await asyncio.to_thread(hub.kaggle.check, r["id"])
    if hub.colab_api(r):
        return await asyncio.to_thread(hub.colab.check, r["id"])
    if r["kind"] == "ssh":
        return await asyncio.to_thread(hub.ssh.test, r)
    return {"ok": hub.online(r), "online": hub.online(r)}


@router.get("/runtimes/{ref}/log")
async def runtime_log(ref: str, request: Request) -> dict[str, Any]:
    current(request)
    hub = H(request)
    r = hub.row(ref)
    return {"log": list(hub.L(r["id"]).log)}


@router.get("/ssh-key")
def ssh_key(request: Request) -> dict[str, Any]:
    need_owner(request)
    return {"public_key": H(request).ssh.public_key()}


# ---------------------------------------------------------------------------- AI at home

class ExplainIn(BaseModel):
    code: str
    error: str
    context: list[str] = []


class WriteIn(BaseModel):
    ask: str
    context: list[str] = []


@router.get("/ai")
async def ai_status(request: Request) -> dict[str, Any]:
    current(request)
    return await request.app.state.ai.status()


@router.post("/ai/explain")
async def ai_explain(body: ExplainIn, request: Request) -> dict[str, Any]:
    need_full(request)
    return await request.app.state.ai.explain(body.code, body.error, body.context[-8:])


@router.post("/ai/write")
async def ai_write(body: WriteIn, request: Request) -> dict[str, Any]:
    need_full(request)
    return await request.app.state.ai.write(body.ask, body.context[-8:])


# ---------------------------------------------------------------------------- activity + live events

@router.get("/activity")
def activity(request: Request, limit: int = 50, before: int | None = None) -> dict[str, Any]:
    current(request)
    return {"activity": L(request).activity(limit, before)}


@router.post("/activity/{aid}/undo")
def undo(aid: int, request: Request) -> dict[str, Any]:
    c = need_full(request)
    return L(request).undo(aid, c.actor)


@router.get("/stream")
async def stream(request: Request) -> StreamingResponse:
    current(request)
    bus = request.app.state.bus
    q = bus.subscribe()

    async def gen():  # type: ignore[no-untyped-def]
        try:
            yield "retry: 3000\n\n"
            while True:
                if await request.is_disconnected():
                    break
                try:
                    e = await asyncio.wait_for(q.get(), timeout=15)
                    yield f"data: {json.dumps(e, default=str)}\n\n"
                except asyncio.TimeoutError:
                    yield ": ping\n\n"
        finally:
            bus.unsubscribe(q)

    return StreamingResponse(gen(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})
