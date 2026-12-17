"""Runtimes: where code runs. The hub keeps their live state and hands them work.

Kinds:
  machine  any computer running `smartlab-worker` that can reach the server (this PC, a laptop, a desktop)
  ssh      a GPU box you rent or own: the server starts the worker there over SSH, talking back through the
           SSH connection itself (a reverse tunnel), so the box never needs to reach your network
  colab    Google Colab, two ways: mode "api" (Smart Lab signs in to Google and drives Colab's own CLI: jobs only,
           nothing to paste) or mode "cell" (one bootstrap cell joins your tailnet and starts the worker)
  kaggle   Kaggle's free GPUs/TPUs: whole notebooks are sent as private Kaggle runs, results come back here

Workers long-poll `GET /api/v1/worker/poll` for commands and post events back. Each interactive session is a
Jupyter kernel on the worker, tied to a run (mode=interactive) so everything it does is recorded.
"""

from __future__ import annotations

import asyncio
import hashlib
import itertools
import secrets
import time
from collections import deque
from dataclasses import dataclass, field
from typing import Any

from . import nb as nbf
from .db import Conflict, Invalid, NotFound, Unavailable, iso, jdump, jload
from .lab import ACTIVE, SYSTEM, TERMINAL, Actor, Lab, slugify
from .vault import Vault

KINDS = ("machine", "ssh", "colab", "kaggle")
WORKER_PREFIX = "slw_"
ONLINE_S = 45
LOST_S = 300
SECRET_FIELDS = {"kaggle": ("token", "key"), "colab": ("authkey", "google"), "ssh": (), "machine": ()}


def _h(v: str) -> str:
    return hashlib.sha256(v.encode()).hexdigest()


@dataclass
class Exec:
    id: str
    run_id: int
    session: str
    code: str
    notebook_id: int | None = None
    cell_id: str | None = None
    idx: int | None = None
    outputs: list[dict[str, Any]] = field(default_factory=list)
    displays: dict[str, list[int]] = field(default_factory=dict)
    clear_next: bool = False
    status: str = "queued"
    count: int | None = None
    started: float | None = None
    finished: float | None = None
    done: asyncio.Event = field(default_factory=asyncio.Event)
    last_save: float = 0.0

    def out(self, full: bool = True) -> dict[str, Any]:
        d = {"id": self.id, "run": self.run_id, "cell_id": self.cell_id, "notebook_id": self.notebook_id,
             "status": self.status, "count": self.count, "index": self.idx,
             "seconds": round((self.finished or time.time()) - self.started, 2) if self.started else None}
        if full:
            d["outputs"] = self.outputs
        return d


@dataclass
class Session:
    id: str
    runtime_id: int
    run_id: int
    key: tuple
    notebook_id: int | None
    mode: str = "interactive"
    state: str = "starting"
    seq: itertools.count = field(default_factory=lambda: itertools.count(1))
    execs: list[str] = field(default_factory=list)
    batch_outputs: dict[str, tuple] = field(default_factory=dict)


@dataclass
class Live:
    runtime_id: int
    queue: deque = field(default_factory=deque)
    wake: asyncio.Event = field(default_factory=asyncio.Event)
    last_seen: float = 0.0
    stats: dict[str, Any] = field(default_factory=dict)
    log: deque = field(default_factory=lambda: deque(maxlen=300))
    polling: int = 0


class Hub:
    def __init__(self, lab: Lab, vault: Vault):
        self.lab, self.db, self.vault = lab, lab.db, vault
        self.live: dict[int, Live] = {}
        self.sessions: dict[str, Session] = {}
        self.by_key: dict[tuple, str] = {}
        self.execs: dict[str, Exec] = {}
        self.replies: dict[str, asyncio.Future] = {}
        self.kaggle = None          # set by app: KaggleRunner
        self.colab = None           # set by app: ColabRunner (Colab through Google's API)
        self.ssh = None             # set by app: SSHManager
        lab.on_run_finished.append(self._forget_run)

    # ------------------------------------------------------------------ runtime records

    def row(self, ref: Any) -> dict[str, Any]:
        r = None
        if isinstance(ref, int) or (isinstance(ref, str) and str(ref).isdigit()):
            r = self.db.one("SELECT * FROM runtimes WHERE id=?", (int(ref),))
        if r is None and isinstance(ref, str):
            r = self.db.one("SELECT * FROM runtimes WHERE slug=? OR lower(name)=lower(?) OR kind=? ORDER BY id",
                            (ref, ref, ref.lower()))
        if not r:
            raise NotFound(f"No runtime {ref!r}. See list_runtimes.")
        return r

    def L(self, rid: int) -> Live:
        if rid not in self.live:
            self.live[rid] = Live(rid)
        return self.live[rid]

    @staticmethod
    def colab_api(r: dict[str, Any]) -> bool:
        return r["kind"] == "colab" and (jload(r["config"], {}) or {}).get("mode") == "api"

    def jobs_only(self, r: dict[str, Any]) -> bool:
        """Kaggle and Colab through the API run whole notebooks only; there's no worker to talk to."""
        return r["kind"] == "kaggle" or self.colab_api(r)

    def online(self, r: dict[str, Any]) -> bool:
        if r["kind"] == "kaggle":
            return bool(self.config(r, secrets_=True).get("token") or self.config(r, secrets_=True).get("key"))
        if self.colab_api(r):
            return bool((jload(r["config"], {}) or {}).get("google"))
        return time.time() - self.L(r["id"]).last_seen < ONLINE_S

    def config(self, r: dict[str, Any], secrets_: bool = False) -> dict[str, Any]:
        c = jload(r["config"], {}) or {}
        for k in SECRET_FIELDS.get(r["kind"], ()):
            if k in c:
                plain = self.vault.open(c[k])
                if secrets_:
                    c[k] = plain
                else:
                    c[k] = None
                    c[k + "_hint"] = "signed in" if k == "google" else Vault.hint(plain)
        return c

    def out(self, r: dict[str, Any]) -> dict[str, Any]:
        live = self.L(r["id"])
        sess = [s for s in self.sessions.values() if s.runtime_id == r["id"]]
        active = self.db.val("SELECT COUNT(*) FROM runs WHERE runtime_id=? AND mode='batch'"
                             " AND status IN ('queued','starting','running')", (r["id"],), 0)
        info = jload(r["info"], {}) or {}
        jobs = self.jobs_only(r)
        state = "ready" if self.online(r) else ("waiting" if not jobs else "needs key")
        if r["kind"] == "ssh" and self.ssh is not None and state != "ready":
            state = self.ssh.state(r["id"]) or "offline"
        elif r["kind"] in ("machine", "colab") and not jobs and state != "ready":
            state = "offline" if r["last_seen"] or live.last_seen else "waiting"
        if state == "ready" and (any(s.state == "busy" for s in sess) or active):
            state = "busy"
        return {"id": r["id"], "slug": r["slug"], "name": r["name"], "kind": r["kind"], "state": state,
                "online": self.online(r), "config": self.config(r), "info": info, "stats": live.stats,
                "last_seen": iso(max(r["last_seen"] or 0, live.last_seen) or None),
                "sessions": len(sess), "active_runs": active, "enabled": bool(r["enabled"]),
                "interactive": not jobs, "created_at": iso(r["created_at"])}

    def list(self) -> list[dict[str, Any]]:
        return [self.out(r) for r in self.db.q("SELECT * FROM runtimes ORDER BY id")]

    def create(self, name: str, kind: str, config: dict[str, Any], actor: Actor) -> dict[str, Any]:
        if kind not in KINDS:
            raise Invalid("kind is machine, ssh, colab or kaggle.")
        name = (name or "").strip()[:60] or {"machine": "Machine", "ssh": "GPU box", "colab": "Colab",
                                                "kaggle": "Kaggle"}[kind]
        cfg = self._clean_config(kind, config or {}, {})
        base = slugify(name, kind)
        slug, i = base, 2
        while self.db.one("SELECT 1 FROM runtimes WHERE slug=?", (slug,)):
            slug, i = f"{base}-{i}", i + 1
        token = None
        th = None
        if kind != "kaggle" and not (kind == "colab" and cfg.get("mode") == "api"):
            token = WORKER_PREFIX + secrets.token_urlsafe(32)
            th = _h(token)
        rid = self.db.x("INSERT INTO runtimes(slug,name,kind,config,token_hash,created_at) VALUES(?,?,?,?,?,?)",
                        (slug, name, kind, jdump(cfg), th, time.time())).lastrowid
        self.lab.log(actor, "runtime.add", f"{name} ({kind})")
        self.lab.emit("runtimes")
        out = self.out(self.row(rid))
        if token:
            out["worker_token"] = token
        if kind == "ssh" and self.ssh is not None:
            out["public_key"] = self.ssh.public_key()
        return out

    def _clean_config(self, kind: str, new: dict[str, Any], old: dict[str, Any]) -> dict[str, Any]:
        allowed = {
            "machine": {"description"},
            "ssh": {"host", "port", "user", "python", "workdir", "description", "setup"},
            "colab": {"authkey", "description", "mode", "accelerator"},
            "kaggle": {"token", "username", "key", "accelerator", "internet", "description", "datasets"},
        }[kind]
        cfg = dict(old)
        for k, v in new.items():
            if k not in allowed:
                continue
            if k in SECRET_FIELDS[kind]:
                if v:                       # empty means "keep the saved secret"
                    cfg[k] = self.vault.seal(str(v).strip())
                continue
            cfg[k] = v
        if kind == "ssh":
            if not cfg.get("host"):
                raise Invalid("Give the SSH host.")
            cfg["port"] = int(cfg.get("port") or 22)
            for k in ("host", "user", "python", "workdir"):
                if k in cfg and cfg[k] is not None:
                    cfg[k] = str(cfg[k]).strip()
                    if any(ch in cfg[k] for ch in "\n\r\x00") or (k == "host" and cfg[k].startswith("-")):
                        raise Invalid(f"That {k} isn't allowed.")
        if kind == "colab":
            cfg["mode"] = "api" if cfg.get("mode") == "api" else "cell"
            if cfg["mode"] == "api":
                acc = cfg.get("accelerator") or "gpu-t4"
                if acc not in COLAB_ACCELERATORS:
                    raise Invalid("accelerator is one of: " + ", ".join(COLAB_ACCELERATORS))
                cfg["accelerator"] = acc
        if kind == "kaggle":
            acc = cfg.get("accelerator") or "gpu-t4"
            if acc not in ACCELERATORS:
                raise Invalid("accelerator is one of: " + ", ".join(ACCELERATORS))
            cfg["accelerator"] = acc
            cfg["internet"] = bool(cfg.get("internet", True))
        return cfg

    def update(self, ref: Any, actor: Actor, name: str | None = None, config: dict[str, Any] | None = None,
               enabled: bool | None = None) -> dict[str, Any]:
        r = self.row(ref)
        if name:
            self.db.x("UPDATE runtimes SET name=? WHERE id=?", (name.strip()[:60], r["id"]))
        if config is not None:
            cfg = self._clean_config(r["kind"], config, jload(r["config"], {}) or {})
            self.db.x("UPDATE runtimes SET config=? WHERE id=?", (jdump(cfg), r["id"]))
        if enabled is not None:
            self.db.x("UPDATE runtimes SET enabled=? WHERE id=?", (1 if enabled else 0, r["id"]))
        self.lab.log(actor, "runtime.update", r["name"])
        self.lab.emit("runtimes")
        return self.out(self.row(r["id"]))

    def new_token(self, ref: Any, actor: Actor) -> dict[str, Any]:
        r = self.row(ref)
        if r["kind"] == "kaggle":
            raise Invalid("Kaggle runtimes use your Kaggle token, not a worker token.")
        if self.colab_api(r):
            raise Invalid("This Colab runtime goes through Google's API: it signs in with Google, not a worker token.")
        token = self.issue_token(r["id"])
        self.lab.log(actor, "runtime.token", r["name"])
        return {**self.out(self.row(r["id"])), "worker_token": token}

    def issue_token(self, rid: int) -> str:
        token = WORKER_PREFIX + secrets.token_urlsafe(32)
        self.db.x("UPDATE runtimes SET token_hash=? WHERE id=?", (_h(token), rid))
        return token

    def delete(self, ref: Any, actor: Actor) -> None:
        r = self.row(ref)
        if self.db.val("SELECT COUNT(*) FROM runs WHERE runtime_id=? AND status IN ('queued','starting','running')",
                       (r["id"],), 0):
            raise Conflict("Stop this runtime's runs first.")
        for s in [s for s in self.sessions.values() if s.runtime_id == r["id"]]:
            self._end_session(s, "ended")
        if self.ssh is not None:
            self.ssh.stop(r["id"])
        self.db.x("DELETE FROM runtimes WHERE id=?", (r["id"],))
        self.live.pop(r["id"], None)
        self.lab.log(actor, "runtime.remove", r["name"])
        self.lab.emit("runtimes")

    def by_token(self, token: str | None) -> dict[str, Any] | None:
        if not token or not token.startswith(WORKER_PREFIX):
            return None
        return self.db.one("SELECT * FROM runtimes WHERE token_hash=? AND enabled=1", (_h(token),))

    # ------------------------------------------------------------------ worker side

    def hello(self, r: dict[str, Any], info: dict[str, Any], sessions: list[str]) -> dict[str, Any]:
        live = self.L(r["id"])
        live.last_seen = time.time()
        clean = {k: info.get(k) for k in ("hostname", "platform", "python", "gpus", "cpu", "ram_gb", "worker",
                                          "kernel_python", "packages", "cuda", "label") if k in info}
        self.db.x("UPDATE runtimes SET info=?, last_seen=? WHERE id=?", (jdump(clean), live.last_seen, r["id"]))
        # sessions the server thinks exist but the worker lost (it restarted) are dead
        for s in [s for s in self.sessions.values() if s.runtime_id == r["id"] and s.id not in sessions]:
            self._end_session(s, "failed" if s.mode == "batch" else "ended", "The runtime restarted.")
        live.queue.clear()
        live.log.append(f"{iso(time.time())} worker connected ({clean.get('hostname', '?')})")
        self.lab.emit("runtimes")
        return {"runtime": {"id": r["id"], "name": r["name"], "kind": r["kind"]}, "poll_wait": 25}

    async def poll(self, r: dict[str, Any], wait: float) -> list[dict[str, Any]]:
        live = self.L(r["id"])
        was_offline = time.time() - live.last_seen > ONLINE_S
        live.last_seen = time.time()
        if was_offline:
            self.lab.emit("runtimes")
        live.polling += 1
        try:
            if not live.queue:
                live.wake.clear()
                try:
                    await asyncio.wait_for(live.wake.wait(), timeout=max(0.0, min(wait, 30.0)))
                except asyncio.TimeoutError:
                    pass
            cmds = list(live.queue)
            live.queue.clear()
            live.last_seen = time.time()
            return cmds
        finally:
            live.polling -= 1

    def send(self, rid: int, cmd: dict[str, Any]) -> None:
        live = self.L(rid)
        live.queue.append(cmd)
        live.wake.set()

    def events(self, r: dict[str, Any], events: list[dict[str, Any]]) -> None:
        live = self.L(r["id"])
        live.last_seen = time.time()
        for e in events:
            try:
                self._event(r, live, e)
            except Exception as ex:  # noqa: BLE001 - one bad event must not drop the rest
                live.log.append(f"{iso(time.time())} bad event {e.get('t')}: {ex}")

    def _event(self, r: dict[str, Any], live: Live, e: dict[str, Any]) -> None:
        t = e.get("t")
        if t == "stats":
            live.stats = {k: e.get("stats", {}).get(k) for k in
                          ("gpu_util", "gpu_mem_used", "gpu_mem_total", "gpu_temp", "cpu", "ram_used", "ram_total",
                           "load", "disk_free")}
            self.lab.emit("stats", runtime=r["id"], stats=live.stats)
        elif t == "log":
            live.log.append(f"{iso(time.time())} {str(e.get('text', ''))[:500]}")
        elif t == "session":
            s = self.sessions.get(str(e.get("session")))
            if not s:
                return
            state = e.get("state")
            if state == "dead":
                self._end_session(s, "failed" if s.mode == "batch" else "ended", e.get("error"))
                return
            s.state = state
            if state in ("idle", "busy") and s.mode == "interactive":
                run = self.lab.run_row(s.run_id)
                if run["status"] in ("queued", "starting"):
                    self.lab.set_run(s.run_id, "running")
            self.lab.emit("session", session=self.session_out(s))
        elif t == "exec":
            x = self.execs.get(str(e.get("exec")))
            if not x:
                return
            st = e.get("state")
            if st == "running":
                x.status, x.started = "running", time.time()
                if x.idx is not None:
                    run = self.lab.run_row(x.run_id)
                    p = jload(run["progress"], {}) or {}
                    self.lab.set_run(x.run_id, progress={**p, "cell": x.idx})
            elif st in ("ok", "error", "aborted"):
                x.status, x.finished = st, time.time()
                secs = e.get("seconds")
                if isinstance(secs, (int, float)) and 0 <= secs < 86400 * 7:
                    x.started = x.finished - secs     # the worker's own clock: events arrive batched
                if e.get("count") is not None:
                    x.count = e.get("count")
                self._finish_exec(x)
            self.lab.emit("exec", exec=x.out(full=False))
        elif t == "out":
            x = self.execs.get(str(e.get("exec")))
            if not x:
                return
            o = nbf.normalize_output(e.get("output"))
            if not o:
                return
            if x.clear_next:
                x.outputs.clear()
                x.displays.clear()
                x.clear_next = False
            did = e.get("display_id")
            if e.get("update") and did and did in x.displays:
                for i in x.displays[did]:
                    if i < len(x.outputs):
                        x.outputs[i] = o
            else:
                before = len(x.outputs)
                nbf.merge_stream(x.outputs, o)
                if did and len(x.outputs) > before:
                    x.displays.setdefault(did, []).append(len(x.outputs) - 1)
            self.lab.emit("output", exec=x.id, cell_id=x.cell_id, notebook_id=x.notebook_id, run=x.run_id,
                          outputs=x.outputs[-50:] if len(x.outputs) > 50 else x.outputs, total=len(x.outputs))
            if x.notebook_id and x.cell_id and time.time() - x.last_save > 10:
                x.last_save = time.time()
                self.lab.set_cell_outputs(x.notebook_id, x.cell_id, x.outputs, x.count)
        elif t == "clear":
            x = self.execs.get(str(e.get("exec")))
            if x:
                if e.get("wait"):
                    x.clear_next = True
                else:
                    x.outputs.clear()
                    x.displays.clear()
                self.lab.emit("output", exec=x.id, cell_id=x.cell_id, notebook_id=x.notebook_id, run=x.run_id,
                              outputs=x.outputs, total=len(x.outputs))
        elif t == "batch":
            s = self.sessions.get(str(e.get("session")))
            run_id = int(e.get("run") or (s.run_id if s else 0))
            st = e.get("state")
            if st == "running":
                self.lab.set_run(run_id, "running", progress={"cell": e.get("cell", 0), "cells": e.get("cells")})
            elif st in ("succeeded", "failed", "cancelled"):
                if s:
                    self._end_session(s, st, e.get("error"))
                else:
                    self.lab.set_run(run_id, st, error=e.get("error"))
        elif t == "reply":
            f = self.replies.pop(str(e.get("req")), None)
            if f and not f.done():
                f.set_result(e.get("data"))

    def _finish_exec(self, x: Exec) -> None:
        self.lab.finish_exec(x.id, x.status, x.outputs, x.count, x.started, x.finished)
        if x.notebook_id and x.cell_id:          # interactive cell of a notebook: keep its outputs in the file
            self.lab.set_cell_outputs(x.notebook_id, x.cell_id, x.outputs, x.count)
        s = self.sessions.get(x.session)
        if s and s.mode == "batch" and x.cell_id:
            s.batch_outputs[x.cell_id] = (x.outputs, x.count)
            self.lab.write_executed(s.run_id, s.batch_outputs)
        x.done.set()

    # ------------------------------------------------------------------ sessions

    def session_out(self, s: Session) -> dict[str, Any]:
        return {"id": s.id, "runtime_id": s.runtime_id, "run_id": s.run_id, "notebook_id": s.notebook_id,
                "mode": s.mode, "state": s.state,
                "running": [self.execs[e].out(False) for e in s.execs if e in self.execs
                            and self.execs[e].status in ("queued", "running")]}

    def _end_session(self, s: Session, status: str, error: str | None = None) -> None:
        self.sessions.pop(s.id, None)
        if self.by_key.get(s.key) == s.id:
            self.by_key.pop(s.key, None)
        for eid in s.execs:
            x = self.execs.get(eid)
            if x and x.status in ("queued", "running"):
                x.status, x.finished = "aborted", time.time()
                self._finish_exec(x)
                self.lab.emit("exec", exec=x.out(False))
        s.state = "dead"
        if s.mode == "batch" and s.batch_outputs:
            self.lab.write_executed(s.run_id, s.batch_outputs)
        run = self.lab.run_row(s.run_id)
        if run["status"] not in TERMINAL:
            self.lab.set_run(s.run_id, status, error=error)
        self.lab.emit("session", session=self.session_out(s))

    def _forget_run(self, run_id: int) -> None:
        for eid in [k for k, x in self.execs.items() if x.run_id == run_id and x.done.is_set()]:
            self.execs.pop(eid, None)

    def _require_worker(self, r: dict[str, Any]) -> None:
        if r["kind"] == "kaggle":
            raise Invalid("Kaggle runs whole notebooks: use run_notebook (or Run on Kaggle) instead of running cells.")
        if self.colab_api(r):
            raise Invalid(f"{r['name']} runs whole notebooks on Colab: use run_notebook (or Run as a job) instead of "
                          "running cells.")
        if not r["enabled"]:
            raise Unavailable(f"{r['name']} is turned off.")
        if not self.online(r):
            if r["kind"] == "ssh" and self.ssh is not None:
                self.ssh.start(r)
                raise Unavailable(f"Connecting to {r['name']} over SSH… try again in a few seconds.")
            hint = {"colab": "Run the Smart Lab cell in your Colab notebook.",
                    "machine": "Start smartlab-worker on that machine."}.get(r["kind"], "")
            raise Unavailable(f"{r['name']} is offline. {hint}".strip())

    def worker_env(self, r: dict[str, Any], run_id: int, params: dict | None = None) -> dict[str, str]:
        return {"SMARTLAB_RUN": str(run_id), "SMARTLAB_PARAMS": jdump(params or {}),
                "SMARTLAB_RUNTIME": r["name"]}

    def session_for(self, notebook_id: int | None, runtime_ref: Any, actor: Actor, create: bool = True,
                    project_id: int | None = None) -> Session | None:
        r = self.row(runtime_ref)
        key = ("nb", notebook_id, r["id"]) if notebook_id else ("scratch", project_id, r["id"])
        sid = self.by_key.get(key)
        if sid and sid in self.sessions:
            return self.sessions[sid]
        if not create:
            return None
        self._require_worker(r)
        if notebook_id:
            n = self.lab.nb_row(notebook_id)
            pid, rev = n["project_id"], n["rev"]
        else:
            pid = project_id or self.lab.project_row(self.scratch_project())["id"]
            rev = None
        run = self.lab.create_run(project_id=pid, notebook_id=notebook_id, notebook_rev=rev,
                                  runtime={"id": r["id"], "name": r["name"], "kind": r["kind"], "slug": r["slug"]},
                                  mode="interactive", actor=actor)
        s = Session(id=f"s{run['id']}", runtime_id=r["id"], run_id=run["id"], key=key, notebook_id=notebook_id)
        self.sessions[s.id] = s
        self.by_key[key] = s.id
        self.lab.set_run(run["id"], "starting")
        self.send(r["id"], {"op": "start", "session": s.id, "run": run["id"], "env": self.worker_env(r, run["id"]),
                            "dir": run["folder"].removeprefix("projects/")})
        if notebook_id:
            self.lab.set_nb_runtime(notebook_id, r["id"])
        self.lab.emit("session", session=self.session_out(s))
        return s

    def scratch_project(self) -> int:
        p = self.db.one("SELECT id FROM projects WHERE slug='scratch'")
        if p:
            return p["id"]
        return self.lab.create_project("Scratch", "Code agents and quick tests ran outside a notebook.")["id"]

    def execute(self, s: Session, code: str, actor: Actor, cell_id: str | None = None) -> Exec:
        r = self.row(s.runtime_id)
        self._require_worker(r)
        eid = f"r{s.run_id}-{next(s.seq)}"
        x = Exec(id=eid, run_id=s.run_id, session=s.id, code=code, notebook_id=s.notebook_id, cell_id=cell_id)
        self.execs[eid] = x
        s.execs.append(eid)
        if len(s.execs) > 2000:
            for old in s.execs[:-1000]:
                if old in self.execs and self.execs[old].done.is_set():
                    self.execs.pop(old, None)
            s.execs = s.execs[-1000:]
        self.lab.add_exec(s.run_id, eid, code, cell_id, None, actor)
        self.send(r["id"], {"op": "exec", "session": s.id, "exec": eid, "code": code})
        self.lab.emit("exec", exec=x.out(False))
        return x

    def control(self, s: Session, op: str) -> None:
        if op not in ("interrupt", "restart", "stop"):
            raise Invalid("op is interrupt, restart or stop.")
        r = self.row(s.runtime_id)
        if op == "stop":
            if self.online(r):
                self.send(r["id"], {"op": "stop", "session": s.id})
            self._end_session(s, "cancelled" if s.mode == "batch" else "ended")
            return
        self._require_worker(r)
        self.send(r["id"], {"op": op, "session": s.id})
        if op == "restart":
            for eid in s.execs:
                x = self.execs.get(eid)
                if x and x.status in ("queued", "running"):
                    x.status, x.finished = "aborted", time.time()
                    self._finish_exec(x)
                    self.lab.emit("exec", exec=x.out(False))

    async def ask(self, s: Session, op: str, timeout: float = 4.0, **kw: Any) -> Any:
        r = self.row(s.runtime_id)
        self._require_worker(r)
        req = secrets.token_hex(6)
        fut: asyncio.Future = asyncio.get_running_loop().create_future()
        self.replies[req] = fut
        self.send(r["id"], {"op": op, "session": s.id, "req": req, **kw})
        try:
            return await asyncio.wait_for(fut, timeout)
        except asyncio.TimeoutError:
            return None
        finally:
            self.replies.pop(req, None)

    # ------------------------------------------------------------------ batch runs

    def start_batch(self, notebook_ref: Any, runtime_ref: Any, actor: Actor, params: dict | None = None,
                    options: dict | None = None, title: str = "") -> dict[str, Any]:
        n, doc = self.lab.read_nb(notebook_ref)
        r = self.row(runtime_ref)
        if not r["enabled"]:
            raise Unavailable(f"{r['name']} is turned off.")
        params = params or {}
        options = dict(options or {})
        if r["kind"] == "kaggle":
            cfg = self.config(r, secrets_=True)
            if not (cfg.get("token") or cfg.get("key")):
                raise Invalid("Add your Kaggle API token to this runtime first (Runtimes → Kaggle).")
            options.setdefault("accelerator", cfg.get("accelerator") or "gpu-t4")
            if options["accelerator"] not in ACCELERATORS:
                raise Invalid("accelerator is one of: " + ", ".join(ACCELERATORS))
            options.setdefault("internet", cfg.get("internet", True))
            if cfg.get("datasets") and "datasets" not in options:
                options["datasets"] = cfg["datasets"]
        elif self.colab_api(r):
            cfg = self.config(r, secrets_=True)
            if not cfg.get("google"):
                raise Invalid(f"Sign in with Google on {r['name']} first (Runtimes → {r['name']} → Sign in with Google).")
            options.setdefault("accelerator", cfg.get("accelerator") or "gpu-t4")
            if options["accelerator"] not in COLAB_ACCELERATORS:
                raise Invalid("On Colab, accelerator is one of: " + ", ".join(COLAB_ACCELERATORS))
            for k in ("datasets", "internet"):
                options.pop(k, None)
        else:
            self._require_worker(r)
        doc = with_params(doc, params)
        run = self.lab.create_run(project_id=n["project_id"], notebook_id=n["id"], notebook_rev=n["rev"],
                                  runtime={"id": r["id"], "name": r["name"], "kind": r["kind"], "slug": r["slug"]},
                                  mode="batch", actor=actor, params=params, options=options, title=title, source=doc)
        code_cells = [c for c in doc["cells"] if c["cell_type"] == "code"]
        self.lab.set_run(run["id"], progress={"cell": 0, "cells": len(code_cells)})
        if r["kind"] == "kaggle":
            assert self.kaggle is not None
            self.kaggle.start(run["id"])
            return self.lab.run_out(self.lab.run_row(run["id"]))
        if self.colab_api(r):
            assert self.colab is not None
            self.colab.start(run["id"])
            return self.lab.run_out(self.lab.run_row(run["id"]))
        s = Session(id=f"s{run['id']}", runtime_id=r["id"], run_id=run["id"], key=("batch", run["id"]),
                    notebook_id=n["id"], mode="batch")
        self.sessions[s.id] = s
        cells = []
        for i, c in enumerate(code_cells):
            eid = f"r{run['id']}-c{i}"
            x = Exec(id=eid, run_id=run["id"], session=s.id, code=c["source"], notebook_id=None, cell_id=c["id"], idx=i)
            self.execs[eid] = x
            s.execs.append(eid)
            self.lab.add_exec(run["id"], eid, c["source"], c["id"], i, actor)
            cells.append({"exec": eid, "code": c["source"]})
        self.lab.set_run(run["id"], "starting")
        self.send(r["id"], {"op": "batch", "session": s.id, "run": run["id"], "cells": cells,
                            "env": self.worker_env(r, run["id"], params),
                            "stop_on_error": not options.get("continue_on_error", False),
                            "dir": run["folder"].removeprefix("projects/")})
        return self.lab.run_out(self.lab.run_row(run["id"]))

    def cancel(self, run_id: int, actor: Actor) -> dict[str, Any]:
        run = self.lab.run_row(run_id)
        if run["status"] in TERMINAL:
            return self.lab.run_out(run)
        if run["provider"] == "kaggle" and self.kaggle is not None:
            self.kaggle.cancel(run_id)
        if run["provider"] == "colab" and self.colab is not None and (jload(run["external"], {}) or {}).get("session"):
            self.colab.cancel(run_id)
        for s in list(self.sessions.values()):
            if s.run_id == run_id:
                self.control(s, "stop")
        self.lab.log(actor, "run.cancel", f"#{run['number']}")
        run = self.lab.run_row(run_id)
        if run["status"] not in TERMINAL:
            self.lab.set_run(run_id, "cancelled")
        return self.lab.run_out(self.lab.run_row(run_id))

    async def wait_run(self, run_id: int, timeout: float) -> dict[str, Any]:
        deadline = time.monotonic() + max(0.0, min(timeout, 600.0))
        while True:
            v = self.lab.bus.version
            run = self.lab.run_row(run_id)
            if run["status"] in TERMINAL or time.monotonic() >= deadline:
                return self.lab.run_out(run, full=True)
            await self.lab.bus.wait(v, min(5.0, deadline - time.monotonic()))

    # ------------------------------------------------------------------ housekeeping

    def sweep(self) -> None:
        """Runs whose runtime vanished for good are failed; dead sessions are dropped."""
        now = time.time()
        for r in self.db.q("SELECT * FROM runtimes WHERE kind != 'kaggle'"):
            if self.colab_api(r):
                continue
            live = self.L(r["id"])
            gone = now - max(live.last_seen, 0) > LOST_S
            if not gone:
                continue
            for s in [s for s in self.sessions.values() if s.runtime_id == r["id"]]:
                self._end_session(s, "failed" if s.mode == "batch" else "ended",
                                  f"{r['name']} has been offline for over {LOST_S // 60} minutes.")
            for run in self.db.q("SELECT id FROM runs WHERE runtime_id=? AND status IN ('queued','starting','running')",
                                 (r["id"],)):
                if not any(s.run_id == run["id"] for s in self.sessions.values()):
                    self.lab.set_run(run["id"], "failed", error=f"{r['name']} went offline.")

    def recover(self) -> None:
        """After a server restart, worker sessions are gone; Kaggle runs keep going and are resumed."""
        for run in self.db.q("SELECT * FROM runs WHERE status IN ('queued','starting','running')"):
            if run["provider"] == "kaggle" and self.kaggle is not None and run["mode"] == "batch":
                self.kaggle.start(run["id"], resume=True)
            elif (run["provider"] == "colab" and self.colab is not None and run["mode"] == "batch"
                  and (jload(run["external"], {}) or {}).get("session")):
                self.colab.start(run["id"], resume=True)
            else:
                self.lab.set_run(run["id"], "failed" if run["mode"] == "batch" else "ended",
                                 error="Smart Lab restarted while this was running." if run["mode"] == "batch" else None)


from .colab_api import ACCELERATORS as COLAB_ACCELERATORS  # noqa: E402

ACCELERATORS = {
    "cpu": None,
    "gpu-t4": "NvidiaTeslaT4",
    "tpu-v5e": "TpuV5E8",
}


def with_params(doc: dict[str, Any], params: dict[str, Any]) -> dict[str, Any]:
    """Papermill-style: put a cell that sets the params right after the cell tagged `parameters`
    (or at the top). Values are Python literals, so `lr = 0.001` works in the notebook as usual."""
    if not params:
        return doc
    import json as _json

    lines = ["# Parameters (set by Smart Lab for this run)"]
    for k, v in params.items():
        if not str(k).isidentifier():
            raise Invalid(f"Parameter name {k!r} isn't a Python name.")
        lines.append(f"{k} = {_json.loads(_json.dumps(v))!r}")
    cell = nbf.new_cell("code", "\n".join(lines))
    cell["metadata"] = {"tags": ["injected-parameters"]}
    cells = list(doc["cells"])
    at = 0
    for i, c in enumerate(cells):
        if "parameters" in (c.get("metadata", {}).get("tags") or []):
            at = i + 1
            break
    cells.insert(at, cell)
    return {**doc, "cells": cells}
