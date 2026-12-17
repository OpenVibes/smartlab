"""Kaggle as a runtime: a notebook becomes a private Kaggle run, and its results come home.

Each Smart Lab notebook maps to one private Kaggle kernel (`<you>/smartlab-<project>-<notebook>`), so every
run is a new version of it on Kaggle too. What is pushed is a small script that executes your notebook with
nbclient on Kaggle's machine, saving the executed notebook after every cell. While it runs, Smart Lab pulls
the progress files (metrics, the executed notebook) every couple of minutes; when it ends, it downloads
everything in /kaggle/working into the run's outputs folder and registers saved models.
"""

from __future__ import annotations

import asyncio
import base64
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

from . import nb as nbf
from .db import Invalid, jload
from .lab import TERMINAL, Lab, slugify

HELPER = Path(__file__).parent / "agent" / "smartlab.py"
META = "smartlab_meta"
EXECUTED = "smartlab_executed.ipynb"

STATUS = {"queued": "queued", "running": "running", "complete": "succeeded", "error": "failed",
          "cancelrequested": "cancelled", "cancelacknowledged": "cancelled", "cancel_requested": "cancelled",
          "cancel_acknowledged": "cancelled"}

RUNNER = r'''# Smart Lab runner: executes the notebook below with nbclient and keeps the executed copy in /kaggle/working.
import base64, json, os, subprocess, sys, time, traceback
NB = json.loads(base64.b64decode("__NB__").decode())
HELPER = base64.b64decode("__HELPER__").decode()
os.makedirs("/tmp/smartlab_lib", exist_ok=True)
open("/tmp/smartlab_lib/smartlab.py", "w").write(HELPER)
WORK = "/kaggle/working" if os.path.isdir("/kaggle/working") else os.getcwd()
META = os.path.join(WORK, "__META__")
os.makedirs(META, exist_ok=True)
os.environ.update({"SMARTLAB_OUT": WORK, "SMARTLAB_META": META, "SMARTLAB_RUN": "__RUN__",
                   "SMARTLAB_PARAMS": __PARAMS__, "SMARTLAB_RUNTIME": "Kaggle",
                   "PYTHONPATH": "/tmp/smartlab_lib" + os.pathsep + os.environ.get("PYTHONPATH", "")})
try:
    import nbclient, nbformat  # noqa
except ImportError:
    subprocess.run([sys.executable, "-m", "pip", "install", "-q", "nbclient", "nbformat", "ipykernel"])
import nbformat
from nbclient import NotebookClient
nb = nbformat.reads(json.dumps(NB), as_version=4)  # joins list sources; from_dict leaves them as lists
OUT = os.path.join(WORK, "__EXECUTED__")
def save():
    try:
        nbformat.write(nb, OUT)
    except Exception:
        pass
def progress(i, n, state):
    with open(os.path.join(META, "progress.json"), "w") as f:
        json.dump({"cell": i, "cells": n, "state": state, "t": time.time()}, f)
code = [i for i, c in enumerate(nb.cells) if c.cell_type == "code"]
def on_start(cell=None, cell_index=0, **kw):
    progress(code.index(cell_index) if cell_index in code else 0, len(code), "running")
def on_done(cell=None, cell_index=0, **kw):
    save()
    print("[smartlab] cell %d/%d done" % ((code.index(cell_index) + 1) if cell_index in code else 0, len(code)), flush=True)
client = NotebookClient(nb, timeout=None, kernel_name="python3", allow_errors=False,
                        resources={"metadata": {"path": WORK}})
client.on_cell_start = on_start
client.on_cell_executed = on_done
ok = True
try:
    client.execute()
except Exception as e:
    ok = False
    print("[smartlab] the notebook stopped with an error:", type(e).__name__, flush=True)
    print(str(e)[-4000:], flush=True)
finally:
    save()
    progress(len(code), len(code), "succeeded" if ok else "failed")
sys.exit(0 if ok else 1)
'''


class KaggleRunner:
    def __init__(self, lab: Lab, hub, data: Path, cmd: list[str] | None = None, poll: float = 30.0):  # type: ignore[no-untyped-def]
        self.lab, self.hub, self.poll = lab, hub, poll
        self.work = data / "kaggle"
        self.work.mkdir(parents=True, exist_ok=True)
        self.cmd = cmd or [sys.executable, "-m", "smartlab_server.kaggle_bridge"]
        self.tasks: dict[int, asyncio.Task] = {}
        self.cancelled: set[int] = set()

    # ------------------------------------------------------------------ bridge

    def call(self, runtime: dict[str, Any], req: dict[str, Any], timeout: float = 600) -> dict[str, Any]:
        cfg = self.hub.config(runtime, secrets_=True)
        with tempfile.TemporaryDirectory(prefix="kg-") as home:
            env = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "HOME": home, "KAGGLE_CONFIG_DIR": home,
                   "PYTHONPATH": os.environ.get("PYTHONPATH", ""), "LANG": "C.UTF-8"}
            if cfg.get("token"):
                env["KAGGLE_API_TOKEN"] = cfg["token"]
            if cfg.get("username") and cfg.get("key"):
                env["KAGGLE_USERNAME"], env["KAGGLE_KEY"] = cfg["username"], cfg["key"]
            p = subprocess.run(self.cmd, input=json.dumps(req), capture_output=True, text=True, env=env, timeout=timeout)
        try:
            out = json.loads(p.stdout.strip().splitlines()[-1]) if p.stdout.strip() else {}
        except ValueError:
            out = {}
        if not out:
            raise Invalid(f"Kaggle bridge failed: {(p.stderr or p.stdout)[-500:]}")
        if out.get("error"):
            raise Invalid(str(out["error"]))
        return out

    def whoami(self, runtime: dict[str, Any]) -> str:
        cfg = self.hub.config(runtime, secrets_=True)
        if cfg.get("username") and not cfg.get("token"):
            return cfg["username"]
        return self.call(runtime, {"op": "whoami"}, 60).get("username") or ""

    def check(self, runtime_ref: Any) -> dict[str, Any]:
        r = self.hub.row(runtime_ref)
        user = self.whoami(r)
        if not user:
            raise Invalid("Kaggle accepted the token but didn't say whose it is.")
        cfg = jload(r["config"], {}) or {}
        if cfg.get("username") != user:
            cfg["username"] = user
            self.lab.db.x("UPDATE runtimes SET config=? WHERE id=?", (json.dumps(cfg), r["id"]))
            self.lab.emit("runtimes")
        return {"ok": True, "username": user}

    # ------------------------------------------------------------------ runs

    def start(self, run_id: int, resume: bool = False) -> None:
        if run_id in self.tasks and not self.tasks[run_id].done():
            return
        self.tasks[run_id] = asyncio.ensure_future(self._run(run_id, resume))

    def cancel(self, run_id: int) -> None:
        self.cancelled.add(run_id)
        t = self.tasks.get(run_id)
        if t and not t.done():
            t.cancel()
        run = self.lab.run_row(run_id)
        ext = jload(run["external"], {}) or {}
        if ext.get("url"):
            self.lab.set_run(run_id, error=f"Smart Lab stopped following this run. Kaggle has no cancel API: "
                                           f"stop it on Kaggle if it's still going ({ext['url']}).")

    def kernel_slug(self, run: dict[str, Any]) -> str:
        p = self.lab.project_row(run["project_id"])
        nbslug = self.lab.db.val("SELECT slug FROM notebooks WHERE id=?", (run["notebook_id"],), "notebook")
        return slugify(f"smartlab-{p['slug']}-{nbslug}")[:50].strip("-")

    def build(self, run: dict[str, Any], runtime: dict[str, Any], owner: str) -> tuple[Path, str | None]:
        rd = self.lab.store / run["dir"]
        doc = nbf.parse((rd / "source.ipynb").read_bytes())
        opts = jload(run["options"], {}) or {}
        acc_key = opts.get("accelerator") or "gpu-t4"
        from .hub import ACCELERATORS  # noqa: PLC0415

        acc = ACCELERATORS.get(acc_key)
        folder = self.work / str(run["id"])
        shutil.rmtree(folder, ignore_errors=True)
        folder.mkdir(parents=True)
        nb_json = json.dumps(json.loads(nbf.to_disk(doc)))
        script = (RUNNER.replace("__NB__", base64.b64encode(nb_json.encode()).decode())
                  .replace("__HELPER__", base64.b64encode(HELPER.read_bytes()).decode())
                  .replace("__META__", META).replace("__EXECUTED__", EXECUTED).replace("__RUN__", str(run["id"]))
                  .replace("__PARAMS__", json.dumps(run["params"] or "{}")))
        (folder / "smartlab_run.py").write_text(script)
        slug = self.kernel_slug(run)
        meta = {
            "id": f"{owner}/{slug}", "title": slug, "code_file": "smartlab_run.py", "language": "python",
            "kernel_type": "script", "is_private": True,
            "enable_gpu": bool(acc and acc.startswith("Nvidia")), "enable_tpu": bool(acc and acc.startswith("Tpu")),
            "enable_internet": bool(opts.get("internet", True)),
            "dataset_sources": [str(x) for x in opts.get("datasets") or []],
            "competition_sources": [str(x) for x in opts.get("competitions") or []],
            "kernel_sources": [str(x) for x in opts.get("kernels") or []],
            "model_sources": [str(x) for x in opts.get("models") or []],
        }
        if acc:
            meta["machine_shape"] = acc
        (folder / "kernel-metadata.json").write_text(json.dumps(meta, indent=1))
        return folder, acc

    async def _run(self, run_id: int, resume: bool) -> None:
        try:
            run = self.lab.run_row(run_id)
            runtime = self.hub.row(run["runtime_id"])
            ext = jload(run["external"], {}) or {}
            if not resume or not ext.get("kernel"):
                self.lab.set_run(run_id, "starting")
                owner = await asyncio.to_thread(self.whoami, runtime)
                folder, acc = await asyncio.to_thread(self.build, run, runtime, owner)
                got = await asyncio.to_thread(self.call, runtime, {"op": "push", "folder": str(folder), "acc": acc}, 900)
                kernel = f"{owner}/{self.kernel_slug(run)}"
                url = got.get("url") or f"https://www.kaggle.com/code/{kernel}"
                ext = {"kernel": kernel, "url": url, "version": got.get("version")}
                self.lab.set_run(run_id, "queued", external=ext)
            kernel = ext["kernel"]
            last_pull = 0.0
            fails = 0
            while True:
                await asyncio.sleep(self.poll)
                try:
                    st = await asyncio.to_thread(self.call, runtime, {"op": "status", "kernel": kernel}, 120)
                    fails = 0
                except Invalid as e:
                    fails += 1
                    if fails >= 10:
                        raise
                    self.lab.set_run(run_id, error=f"Kaggle didn't answer ({e}); still trying.")
                    continue
                raw = re.sub(r"^.*\.", "", st.get("status", "")).strip().lower()
                status = STATUS.get(raw, "running")
                if status in ("queued", "running"):
                    cur = self.lab.run_row(run_id)
                    if cur["status"] != status:
                        self.lab.set_run(run_id, status, error="" if cur["error"] else None)
                    if status == "running" and time.time() - last_pull > max(120.0, self.poll * 3):
                        last_pull = time.time()
                        await asyncio.to_thread(self.pull, run_id, runtime, kernel, partial=True)
                    continue
                await asyncio.to_thread(self.pull, run_id, runtime, kernel, partial=False)
                err = st.get("failure") or (None if status == "succeeded" else self._error_from_log(run_id))
                self.lab.set_run(run_id, status, error=err)
                return
        except asyncio.CancelledError:
            return
        except Exception as e:  # noqa: BLE001
            if run_id not in self.cancelled:
                self.lab.set_run(run_id, "failed", error=f"Kaggle: {e}")
        finally:
            shutil.rmtree(self.work / str(run_id), ignore_errors=True)

    def pull(self, run_id: int, runtime: dict[str, Any], kernel: str, partial: bool) -> None:
        run = self.lab.run_row(run_id)
        rd = self.lab.store / run["dir"]
        with tempfile.TemporaryDirectory(dir=self.work, prefix=f"out-{run_id}-") as tmp:
            pattern = f"^({META}/|{re.escape(EXECUTED)}$)" if partial else None
            try:
                self.call(runtime, {"op": "output", "kernel": kernel, "path": tmp, "pattern": pattern}, 3600)
            except Invalid:
                if partial:
                    return
                raise
            base = Path(tmp)
            for f in sorted(base.rglob("*")):
                if not f.is_file():
                    continue
                rel = str(f.relative_to(base))
                if rel == EXECUTED:
                    shutil.move(str(f), rd / "executed.ipynb")
                    self._progress_from_executed(run_id)
                elif rel.endswith(".log") and "/" not in rel:
                    shutil.move(str(f), rd / "kaggle.log")
                elif rel.startswith(META + "/"):
                    name = rel.split("/", 1)[1]
                    if name == "progress.json":
                        p = jload(f.read_text(), {}) or {}
                        if not partial or p.get("state") == "running":
                            self.lab.set_run(run_id, progress={"cell": p.get("cell", 0), "cells": p.get("cells")})
                        continue
                    self.lab.put_file(run_id, f".smartlab/{name}", f)
                elif not partial:
                    self.lab.put_file(run_id, rel, f)
            if not partial and (rd / "kaggle.log").exists():
                self._log_to_text(rd / "kaggle.log")

    def _progress_from_executed(self, run_id: int) -> None:
        """Copy the executed notebook's outputs into the run's journal so the run page shows them."""
        run = self.lab.run_row(run_id)
        doc = self.lab.executed(run_id)
        if not doc:
            return
        code = [c for c in doc["cells"] if c["cell_type"] == "code"]
        for i, c in enumerate(code):
            eid = f"r{run_id}-c{i}"
            status = "ok" if c.get("execution_count") else "queued"
            if any(o.get("output_type") == "error" for o in c.get("outputs", [])):
                status = "error"
            if not self.lab.db.one("SELECT 1 FROM execs WHERE id=?", (eid,)):
                self.lab.db.x("INSERT INTO execs(id,run_id,cell_id,idx,code,status) VALUES(?,?,?,?,?,?)",
                              (eid, run_id, c["id"], i, c["source"], status))
            self.lab.db.x("UPDATE execs SET outputs=?, count=?, status=? WHERE id=?",
                          (json.dumps(c.get("outputs", [])), c.get("execution_count"), status, eid))
        self.lab.emit("execs", run=run["id"])

    @staticmethod
    def _log_to_text(p: Path) -> None:
        """Kaggle's .log is a JSON list of {stream_name, time, data}; keep a plain-text copy beside it."""
        try:
            items = json.loads(p.read_text())
            text = "".join(str(x.get("data", "")) for x in items if isinstance(x, dict))
            p.with_suffix(".txt").write_text(text)
        except (ValueError, OSError):
            pass

    def _error_from_log(self, run_id: int) -> str:
        run = self.lab.run_row(run_id)
        t = self.lab.store / run["dir"] / "kaggle.txt"
        if t.exists():
            tail = t.read_text(errors="replace")[-1500:]
            return "The notebook failed on Kaggle. End of the log:\n" + tail
        return "The notebook failed on Kaggle."

    async def resume_all(self) -> None:
        for run in self.lab.db.q("SELECT id FROM runs WHERE provider='kaggle' AND status IN ('queued','starting','running')"):
            if self.lab.run_row(run["id"])["status"] not in TERMINAL:
                self.start(run["id"], resume=True)
