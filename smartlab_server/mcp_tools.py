"""MCP server at /mcp (streamable HTTP, Bearer slk_ API key, mcp<2): agents run the lab.

They can write and edit notebooks, run cells or whole notebooks on any runtime (this PC's GPU, a rented
box, Colab, Kaggle), wait for results, read metrics and outputs, compare runs and promote models. Read-only
keys get only the reading tools. Every change is in the activity log with the key's name and can be undone
where that makes sense (notebook edits restore the previous revision).
"""

from __future__ import annotations

import asyncio
import contextvars
import json
import time
from dataclasses import dataclass
from typing import Any

from fastapi import FastAPI
from mcp.server.fastmcp import FastMCP
from mcp.server.fastmcp.exceptions import ToolError
from mcp.server.transport_security import TransportSecuritySettings
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

from . import nb as nbf
from .db import Forbidden, Invalid, LabError, jload
from .hub import ACCELERATORS, COLAB_ACCELERATORS, Hub
from .lab import TERMINAL, Actor, Lab

INSTRUCTIONS = """Smart Lab is the user's self-hosted research lab: Jupyter notebooks that run on several runtimes
(their own PC's GPU, rented GPU boxes over SSH, Google Colab, Kaggle) with every run, metric, output file and
model kept in an organized store on their server.

- Start with `lab_overview` (projects, runtimes and what is running). Notebooks are referred to as
  "project/notebook" (slugs or names) or by id; runtimes by name, slug or kind (e.g. "kaggle").
- To try code quickly use `run_code`. To develop a notebook use `create_notebook` / `edit_notebook`, then
  `run_cells` (interactive kernel, outputs saved into the notebook). For a full, recorded experiment use
  `run_notebook` (a batch run with optional `params` injected Papermill-style), then `wait_for_run`.
- Inside notebooks record results with `import smartlab as lab`: `lab.log(step=…, loss=…)`,
  `lab.param(lr=…)`, `lab.save(path)`, `lab.save_model(model, "name")`. Those become charts, artifacts and
  model versions.
- Kaggle runs use the user's free Kaggle GPU quota and take minutes to start; Colab runs (through Google's API)
  use the user's Colab quota or compute units. Prefer the user's own runtimes
  for quick checks, and don't start long or GPU-heavy runs the user didn't ask for.
- Waits are capped (run_cells/run_code 120 s, wait_for_run 300 s); call again to keep waiting.
"""


@dataclass(frozen=True)
class Caller:
    user: dict[str, Any]
    token: dict[str, Any]

    @property
    def scope(self) -> str:
        return self.token["scope"] if self.token["kind"] == "key" else "full"

    @property
    def actor(self) -> Actor:
        return Actor(self.token["name"] or self.user.get("name") or self.user["email"], "mcp")


_caller: contextvars.ContextVar[Caller | None] = contextvars.ContextVar("smartlab_mcp", default=None)


def _slim_run(r: dict[str, Any]) -> dict[str, Any]:
    keep = ("id", "number", "title", "status", "mode", "error", "params", "summary", "progress", "duration_s",
            "created_at", "finished_at", "external", "notes", "tags", "starred", "folder")
    out = {k: r.get(k) for k in keep if r.get(k) not in (None, "", {}, [])}
    out["project"] = r["project"]["slug"]
    out["notebook"] = r["notebook"]["name"] if r.get("notebook") else None
    out["runtime"] = r["runtime"]["name"]
    return out


class Tools:
    def __init__(self, app: FastAPI) -> None:
        self.app = app

    @property
    def lab(self) -> Lab:
        return self.app.state.lab

    @property
    def hub(self) -> Hub:
        return self.app.state.hub

    @staticmethod
    def _full(c: Caller) -> None:
        if c.scope != "full":
            raise Forbidden("This API key is read-only.")

    # ------------------------------------------------------------------ reading

    def lab_overview(self, c: Caller) -> dict[str, Any]:
        rts = [{"name": r["name"], "kind": r["kind"], "state": r["state"], "interactive": r["interactive"],
                "gpus": [g.get("name") for g in (r["info"].get("gpus") or [])],
                "packages": r["info"].get("packages")} for r in self.hub.list()]
        return {"account": c.user["email"], "key": c.token["name"], "scope": c.scope,
                "projects": [{k: p[k] for k in ("slug", "name", "description", "notebooks", "runs", "models")}
                             for p in self.lab.projects()],
                "runtimes": rts, "kaggle_accelerators": list(ACCELERATORS),
                "colab_accelerators": list(COLAB_ACCELERATORS),
                "active_runs": [_slim_run(r) for r in self.lab.runs(status="active", limit=20)],
                "recent_runs": [_slim_run(r) for r in self.lab.runs(limit=8)]}

    def list_notebooks(self, c: Caller, project: str = "") -> dict[str, Any]:
        return {"notebooks": [{"id": n["id"], "ref": f"{n['project']['slug']}/{n['slug']}", "name": n["name"],
                               "rev": n["rev"], "updated_at": n["updated_at"], "last_run": n["last_run"]}
                              for n in self.lab.notebooks(project or None)]}

    def get_notebook(self, c: Caller, notebook: str, max_output_chars: int = 1500) -> dict[str, Any]:
        n, doc = self.lab.read_nb(notebook)
        return {"notebook": self.lab.nb_out(n), "cells": nbf.outline(doc, max(100, min(20000, max_output_chars)))}

    def list_runs(self, c: Caller, project: str = "", notebook: str = "", status: str = "",
                  limit: int = 20) -> dict[str, Any]:
        return {"runs": [_slim_run(r) for r in self.lab.runs(project or None, notebook or None, status,
                                                              limit=max(1, min(100, limit)))]}

    def get_run(self, c: Caller, run: int, max_output_chars: int = 3000) -> dict[str, Any]:
        r = self.lab.run_out(self.lab.run_row(run), full=True)
        out = _slim_run(r)
        out.update(artifacts=[{"path": a["path"], "size": a["size"]} for a in r["artifacts"][:200]],
                   metrics_logged=r["metric_keys"], logged_params=r["logged_params"], models=r["models"])
        cells = []
        for e in self.lab.execs(run, 500):
            x = self.hub.execs.get(e["id"])
            outputs = x.outputs if x and x.status in ("queued", "running") else e["outputs"]
            status = x.status if x and x.status in ("queued", "running") else e["status"]
            cells.append({"index": e["index"], "count": e["count"], "status": status, "seconds": e["seconds"],
                          "code": e["code"][:2000], "output": nbf.outputs_text(outputs, max_output_chars)})
        failing = [x for x in cells if x["status"] == "error"]
        out["cells"] = cells[-30:] if len(cells) > 30 else cells
        if failing:
            out["first_error"] = failing[0]
        return out

    def get_run_metrics(self, c: Caller, run: int, keys: list[str] | None = None, max_points: int = 200) -> dict[str, Any]:
        m = self.lab.metrics(run, keys or None, max(10, min(2000, max_points)))
        return {"run": run, "metrics": m,
                "summary": {k: {"last": v[-1][1], "min": min(p[1] for p in v), "max": max(p[1] for p in v),
                                "points": len(v)} for k, v in m.items() if v}}

    def compare_runs(self, c: Caller, runs: list[int]) -> dict[str, Any]:
        d = self.lab.compare(runs)
        return {"runs": [{**_slim_run(r), "logged_params": r["logged_params"]} for r in d["runs"]],
                "metric_keys": d["metric_keys"], "best_run_per_metric": d["best"]}

    def read_artifact(self, c: Caller, run: int, path: str, max_chars: int = 20000) -> dict[str, Any]:
        p = self.lab.artifact_path(run, path)
        size = p.stat().st_size
        if p.suffix.lower() in (".png", ".jpg", ".jpeg", ".gif", ".webp", ".pt", ".pth", ".bin", ".safetensors",
                                ".joblib", ".pkl", ".npy", ".npz", ".h5", ".keras", ".onnx", ".zip"):
            return {"path": path, "size": size, "binary": True,
                    "note": "Binary file; open it in Smart Lab or download it from the run page."}
        raw = p.open("rb").read(max(1000, min(200000, max_chars)) * 2)
        text = raw.decode("utf-8", "replace")[: max(1000, min(200000, max_chars))]
        return {"path": path, "size": size, "text": text, "truncated": size > len(text.encode())}

    def list_models(self, c: Caller, project: str = "") -> dict[str, Any]:
        return {"models": [{"id": m["id"], "name": m["name"], "project": m["project"]["slug"],
                            "versions": m["versions"], "latest": m["latest"]} for m in self.lab.models(project or None)]}

    def get_model(self, c: Caller, model: str) -> dict[str, Any]:
        return {"model": self.lab.model(model)}

    def list_runtimes(self, c: Caller) -> dict[str, Any]:
        return {"runtimes": [{"name": r["name"], "slug": r["slug"], "kind": r["kind"], "state": r["state"],
                              "interactive": r["interactive"], "info": r["info"], "stats": r["stats"]}
                             for r in self.hub.list()]}

    def recent_activity(self, c: Caller, limit: int = 30) -> dict[str, Any]:
        return {"activity": self.lab.activity(max(1, min(100, limit)))}

    # ------------------------------------------------------------------ writing

    def create_project(self, c: Caller, name: str, description: str = "") -> dict[str, Any]:
        self._full(c)
        return {"project": self.lab.create_project(name, description, c.actor)}

    def create_notebook(self, c: Caller, project: str, name: str, cells: list[dict[str, Any]] | None = None,
                        script: str = "") -> dict[str, Any]:
        self._full(c)
        if script:
            doc = nbf.from_script(script)
        else:
            doc = {"cells": [{"cell_type": x.get("type") or x.get("cell_type") or "code", "source": nbf.text(x.get("source")),
                              "metadata": x.get("metadata") or {}} for x in (cells or [])] or [nbf.new_cell()]}
        try:
            self.lab.project_row(project)
        except LabError:
            self.lab.create_project(project, "", c.actor)
        n = self.lab.create_nb(project, name, doc, c.actor)
        _, d = self.lab.read_nb(n["id"])
        return {"notebook": n, "ref": f"{n['project']['slug']}/{n['slug']}", "cells": nbf.outline(d, 200)}

    def edit_notebook(self, c: Caller, notebook: str, ops: list[dict[str, Any]]) -> dict[str, Any]:
        self._full(c)
        return self.lab.edit_cells(notebook, ops, c.actor)

    async def _wait(self, execs: list, deadline: float) -> None:
        for x in execs:
            rem = deadline - time.monotonic()
            if rem <= 0:
                return
            try:
                await asyncio.wait_for(x.done.wait(), rem)
            except asyncio.TimeoutError:
                return

    async def run_cells(self, c: Caller, notebook: str, runtime: str, cell_ids: list[str] | None = None,
                        wait_seconds: int = 60, max_output_chars: int = 2000) -> dict[str, Any]:
        self._full(c)
        n, doc = self.lab.read_nb(notebook)
        code = [x for x in doc["cells"] if x["cell_type"] == "code"]
        if cell_ids:
            want = set(cell_ids)
            code = [x for x in code if x["id"] in want]
            if not code:
                raise Invalid("None of those cell ids are code cells in this notebook.")
        s = self.hub.session_for(n["id"], runtime, c.actor)
        assert s is not None
        deadline = time.monotonic() + max(0, min(120, wait_seconds))
        results = []
        for cell in code:
            x = self.hub.execute(s, cell["source"], c.actor, cell["id"])
            await self._wait([x], deadline)
            results.append(x)
            if x.status == "error" or not x.done.is_set():
                break
        pending = len(code) - len(results)
        return {"session_run": s.run_id, "cells": [
            {"cell_id": x.cell_id, "status": x.status, "count": x.count, "seconds": x.out(False)["seconds"],
             "output": nbf.outputs_text(x.outputs, max_output_chars)} for x in results],
            "not_started": pending,
            "note": ("Stopped at the first error." if results and results[-1].status == "error" else
                     "Still running: call get_notebook later for the saved outputs." if results and
                     not results[-1].done.is_set() else "")}

    async def run_code(self, c: Caller, runtime: str, code: str, project: str = "", wait_seconds: int = 60,
                       max_output_chars: int = 4000) -> dict[str, Any]:
        self._full(c)
        pid = self.lab.project_row(project)["id"] if project else None
        s = self.hub.session_for(None, runtime, c.actor, project_id=pid)
        assert s is not None
        x = self.hub.execute(s, code, c.actor)
        await self._wait([x], time.monotonic() + max(0, min(120, wait_seconds)))
        return {"session_run": s.run_id, "status": x.status, "count": x.count,
                "output": nbf.outputs_text(x.outputs, max_output_chars),
                "note": "" if x.done.is_set() else "Still running; its output lands in the session run (get_run)."}

    def run_notebook(self, c: Caller, notebook: str, runtime: str, params: dict[str, Any] | None = None,
                     accelerator: str = "", datasets: list[str] | None = None, internet: bool | None = None,
                     title: str = "", continue_on_error: bool = False) -> dict[str, Any]:
        self._full(c)
        opts: dict[str, Any] = {}
        if accelerator:
            opts["accelerator"] = accelerator
        if datasets:
            opts["datasets"] = datasets
        if internet is not None:
            opts["internet"] = internet
        if continue_on_error:
            opts["continue_on_error"] = True
        r = self.hub.start_batch(notebook, runtime, c.actor, params or {}, opts, title)
        return {"run": _slim_run(r), "next": "Call wait_for_run with this run id."}

    async def wait_for_run(self, c: Caller, run: int, wait_seconds: int = 120) -> dict[str, Any]:
        r = await self.hub.wait_run(run, max(0, min(300, wait_seconds)))
        out = self.get_run(c, run, 1500)
        out["done"] = r["status"] in TERMINAL
        return out

    def cancel_run(self, c: Caller, run: int) -> dict[str, Any]:
        self._full(c)
        return {"run": _slim_run(self.hub.cancel(run, c.actor))}

    def annotate_run(self, c: Caller, run: int, notes: str | None = None, tags: list[str] | None = None,
                     starred: bool | None = None, title: str | None = None) -> dict[str, Any]:
        self._full(c)
        return {"run": _slim_run(self.lab.update_run(run, c.actor, notes, tags, starred, title))}

    def session_control(self, c: Caller, notebook: str, runtime: str, op: str) -> dict[str, Any]:
        self._full(c)
        n = self.lab.nb_row(notebook)
        s = self.hub.session_for(n["id"], runtime, c.actor, create=False)
        if not s:
            return {"ok": True, "note": "No live session for that notebook on that runtime."}
        self.hub.control(s, op)
        return {"ok": True}

    def set_model_stage(self, c: Caller, model: str, version: int, stage: str = "", note: str | None = None) -> dict[str, Any]:
        self._full(c)
        m = self.lab.model(model)
        v = next((x for x in m["all_versions"] if x["version"] == int(version)), None)
        if not v:
            raise Invalid(f"{m['name']} has no version {version}.")
        return {"version": self.lab.update_version(v["id"], c.actor, stage, note)}

    def undo(self, c: Caller, activity_id: int) -> dict[str, Any]:
        self._full(c)
        return self.lab.undo(activity_id, c.actor)


class McpAuth:
    def __init__(self, fastapi_app: FastAPI, scoped: dict[str, ASGIApp]) -> None:
        self.fastapi_app, self.scoped = fastapi_app, scoped

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        headers = {k.decode("latin1").lower(): v.decode("latin1") for k, v in scope.get("headers", [])}
        h = headers.get("authorization", "")
        got = self.fastapi_app.state.auth.check(h[7:].strip()) if h.lower().startswith("bearer ") else None
        if not got:
            await JSONResponse({"detail": "Send an slk_ API key as a bearer token."}, status_code=401)(scope, receive, send)
            return
        caller = Caller(got[0], got[1])
        target = self.scoped.get(caller.scope, self.scoped["read"])
        reset = _caller.set(caller)
        try:
            await target(dict(scope, path="/", raw_path=b"/", root_path=""), receive, send)
        finally:
            _caller.reset(reset)


def _build(tools: Tools, scope_name: str) -> FastMCP:
    mcp = FastMCP(name="Smart Lab", instructions=INSTRUCTIONS, stateless_http=True, streamable_http_path="/",
                  transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False))

    def caller() -> Caller:
        c = _caller.get()
        if c is None:
            raise ToolError("Not signed in.")
        return c

    async def call(fn, *a, **kw) -> str:  # type: ignore[no-untyped-def]
        try:
            res = fn(caller(), *a, **kw)
            if asyncio.iscoroutine(res):
                res = await res
            return json.dumps(res, ensure_ascii=False, default=str)
        except LabError as e:
            raise ToolError(e.detail) from e

    @mcp.tool(description="Start here: projects, runtimes (with GPUs and state), active and recent runs.")
    async def lab_overview() -> str:
        return await call(tools.lab_overview)

    @mcp.tool(description="List notebooks (optionally in one project). Refer to them as 'project/notebook'.")
    async def list_notebooks(project: str = "") -> str:
        return await call(tools.list_notebooks, project)

    @mcp.tool(description="Read a notebook: every cell's source with its id, and outputs as text.")
    async def get_notebook(notebook: str, max_output_chars: int = 1500) -> str:
        return await call(tools.get_notebook, notebook, max_output_chars)

    @mcp.tool(description="List runs, newest first. status: active, queued, running, succeeded, failed, cancelled, ended.")
    async def list_runs(project: str = "", notebook: str = "", status: str = "", limit: int = 20) -> str:
        return await call(tools.list_runs, project, notebook, status, limit)

    @mcp.tool(description="One run in full: status, error, params, last metric values, each cell's output, artifacts and models it saved.")
    async def get_run(run: int, max_output_chars: int = 3000) -> str:
        return await call(tools.get_run, run, max_output_chars)

    @mcp.tool(description="Metric series a run logged with lab.log (step, value), with last/min/max per metric.")
    async def get_run_metrics(run: int, keys: list[str] | None = None, max_points: int = 200) -> str:
        return await call(tools.get_run_metrics, run, keys, max_points)

    @mcp.tool(description="Compare runs side by side: params, final metrics, and which run is best for each metric.")
    async def compare_runs(runs: list[int]) -> str:
        return await call(tools.compare_runs, runs)

    @mcp.tool(description="Read a text output file of a run (csv, json, txt, log…) by its path in the run's outputs.")
    async def read_artifact(run: int, path: str, max_chars: int = 20000) -> str:
        return await call(tools.read_artifact, run, path, max_chars)

    @mcp.tool(description="List registered models with their latest version and metrics.")
    async def list_models(project: str = "") -> str:
        return await call(tools.list_models, project)

    @mcp.tool(description="A model with every version: run, metrics, files, stage.")
    async def get_model(model: str) -> str:
        return await call(tools.get_model, model)

    @mcp.tool(description="Runtimes and their live state, GPUs, packages and load.")
    async def list_runtimes() -> str:
        return await call(tools.list_runtimes)

    @mcp.tool(description="Recent changes in the lab and who made them (with ids for undo).")
    async def recent_activity(limit: int = 30) -> str:
        return await call(tools.recent_activity, limit)

    if scope_name == "full":
        @mcp.tool(description="Create a project.")
        async def create_project(name: str, description: str = "") -> str:
            return await call(tools.create_project, name, description)

        @mcp.tool(description="Create a notebook in a project (made if missing) from cells [{type: code|markdown, source}] or from a Python script with '# %%' cell markers.")
        async def create_notebook(project: str, name: str, cells: list[dict[str, Any]] | None = None, script: str = "") -> str:
            return await call(tools.create_notebook, project, name, cells, script)

        @mcp.tool(description="Edit a notebook's cells. ops, applied in order: {op:'replace', cell_id, source}, {op:'insert', after|before: cell_id or index, cell_type, source}, {op:'delete', cell_id}, {op:'move', cell_id, to}. Logged and undoable.")
        async def edit_notebook(notebook: str, ops: list[dict[str, Any]]) -> str:
            return await call(tools.edit_notebook, notebook, ops)

        @mcp.tool(description="Run cells of a notebook in its live kernel on a runtime (all code cells, or the given cell_ids in order), stopping at the first error. Outputs are saved into the notebook. Waits up to 120 s.")
        async def run_cells(notebook: str, runtime: str, cell_ids: list[str] | None = None, wait_seconds: int = 60,
                            max_output_chars: int = 2000) -> str:
            return await call(tools.run_cells, notebook, runtime, cell_ids, wait_seconds, max_output_chars)

        @mcp.tool(description="Run a snippet of Python on a runtime in a scratch kernel (kept between calls), e.g. to check the GPU or try an idea. Waits up to 120 s.")
        async def run_code(runtime: str, code: str, project: str = "", wait_seconds: int = 60) -> str:
            return await call(tools.run_code, runtime, code, project, wait_seconds)

        @mcp.tool(description="Run a whole notebook as a recorded batch run on a runtime, optionally with params (set as variables after the 'parameters'-tagged cell). Kaggle: accelerator cpu|gpu-t4|tpu-v5e, datasets ['owner/dataset']. Colab (signed in through Google's API): accelerator cpu|gpu-t4 (free) or gpu-l4|gpu-a100|gpu-h100|gpu-g4|tpu-v5e1|tpu-v6e1 (paid plans); it starts a fresh Colab machine for the run and releases it afterwards. Returns the run id; then call wait_for_run.")
        async def run_notebook(notebook: str, runtime: str, params: dict[str, Any] | None = None, accelerator: str = "",
                               datasets: list[str] | None = None, internet: bool | None = None, title: str = "",
                               continue_on_error: bool = False) -> str:
            return await call(tools.run_notebook, notebook, runtime, params, accelerator, datasets, internet, title,
                              continue_on_error)

        @mcp.tool(description="Wait for a run to finish (up to 300 s per call), then return it like get_run. Call again if done is false.")
        async def wait_for_run(run: int, wait_seconds: int = 120) -> str:
            return await call(tools.wait_for_run, run, wait_seconds)

        @mcp.tool(description="Stop a run.")
        async def cancel_run(run: int) -> str:
            return await call(tools.cancel_run, run)

        @mcp.tool(description="Write notes, tags, a title or a star on a run (your findings belong here).")
        async def annotate_run(run: int, notes: str | None = None, tags: list[str] | None = None,
                               starred: bool | None = None, title: str | None = None) -> str:
            return await call(tools.annotate_run, run, notes, tags, starred, title)

        @mcp.tool(description="Interrupt, restart or stop a notebook's live kernel on a runtime.")
        async def session_control(notebook: str, runtime: str, op: str) -> str:
            return await call(tools.session_control, notebook, runtime, op)

        @mcp.tool(description="Mark a model version as best, candidate or archived (or clear with ''), with an optional note.")
        async def set_model_stage(model: str, version: int, stage: str = "", note: str | None = None) -> str:
            return await call(tools.set_model_stage, model, version, stage, note)

        @mcp.tool(description="Undo a change from recent_activity (notebook edits, creations, trashing).")
        async def undo(activity_id: int) -> str:
            return await call(tools.undo, activity_id)

    return mcp


def create_mcp(app: FastAPI) -> tuple[dict[str, FastMCP], ASGIApp]:
    tools = Tools(app)
    servers = {s: _build(tools, s) for s in ("full", "read")}
    return servers, McpAuth(app, {s: m.streamable_http_app() for s, m in servers.items()})
