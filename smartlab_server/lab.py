"""The lab: projects, notebooks, runs, their outputs, metrics and the model registry.

Everything a person might want to open lives in the store folder, laid out by hand-readable names:

    projects/<project>/notebooks/<notebook>.ipynb             the notebook you edit
    projects/<project>/notebooks/.history/<notebook>/<rev>.ipynb   checkpoints (every saved revision)
    projects/<project>/runs/<0007>-<notebook>-<runtime>/
        source.ipynb       the notebook exactly as it was sent
        executed.ipynb     with every output (batch runs)
        journal.md         what ran, cell by cell (interactive sessions)
        run.json           status, runtime, params, timings, last metrics
        outputs/           every file the run wrote (artifacts); .smartlab/metrics.jsonl etc.
    projects/<project>/models/<model>/v<N>/   registered model versions (weights + model.json)

The SQLite database is the index over it; the files stay useful without Smart Lab.
"""

from __future__ import annotations

import json
import mimetypes
import os
import re
import shutil
import time
from pathlib import Path
from typing import Any, Callable

from . import nb as nbf
from .bus import Bus
from .db import DB, Conflict, Invalid, NotFound, iso, jdump, jload

TERMINAL = ("succeeded", "failed", "cancelled", "ended")
ACTIVE = ("queued", "starting", "running")
HISTORY_KEEP = 60


def slugify(name: str, fallback: str = "untitled") -> str:
    s = re.sub(r"[^a-z0-9]+", "-", (name or "").lower()).strip("-")[:48].strip("-")
    return s or fallback


def safe_rel(path: str) -> str:
    """A relative path inside a folder, or Invalid. No absolute paths, no '..', no NULs."""
    p = (path or "").replace("\\", "/").strip()
    if not p or p.startswith("/") or "\x00" in p:
        raise Invalid("Give a relative path.")
    parts = [x for x in p.split("/") if x not in ("", ".")]
    if not parts or any(x == ".." for x in parts) or len(p) > 1024:
        raise Invalid("That path isn't allowed.")
    return "/".join(parts)


class Actor:
    def __init__(self, who: str, via: str):
        self.who, self.via = who, via

    def __str__(self) -> str:
        return f"{self.who} ({self.via})" if self.via not in ("web",) else self.who


SYSTEM = Actor("Smart Lab", "system")


class Lab:
    def __init__(self, db: DB, store: Path, bus: Bus):
        self.db, self.store, self.bus = db, store, bus
        self.store.mkdir(parents=True, exist_ok=True)
        self.on_run_finished: list[Callable[[int], None]] = []

    # ------------------------------------------------------------------ helpers

    def now(self) -> float:
        return time.time()

    def emit(self, type_: str, **kw: Any) -> None:
        self.bus.publish({"type": type_, **kw})

    def log(self, actor: Actor, action: str, target: str = "", detail: dict | None = None,
            undo: dict | None = None) -> int:
        aid = self.db.x("INSERT INTO activity(t,who,via,action,target,detail,undo) VALUES(?,?,?,?,?,?,?)",
                        (self.now(), actor.who, actor.via, action, target, jdump(detail or {}),
                         jdump(undo) if undo else None)).lastrowid
        self.emit("activity", id=aid, action=action, target=target, who=actor.who, via=actor.via)
        return aid

    def activity(self, limit: int = 50, before: int | None = None) -> list[dict[str, Any]]:
        rows = self.db.q("SELECT * FROM activity WHERE (? IS NULL OR id < ?) ORDER BY id DESC LIMIT ?",
                         (before, before, max(1, min(200, limit))))
        return [{"id": r["id"], "at": iso(r["t"]), "who": r["who"], "via": r["via"], "action": r["action"],
                 "target": r["target"], "detail": jload(r["detail"], {}), "can_undo": bool(r["undo"])} for r in rows]

    def path(self, rel: str) -> Path:
        return self.store / rel

    # ------------------------------------------------------------------ projects

    def project_out(self, p: dict[str, Any]) -> dict[str, Any]:
        counts = self.db.one(
            "SELECT (SELECT COUNT(*) FROM notebooks WHERE project_id=? AND trashed_at IS NULL) nbs,"
            " (SELECT COUNT(*) FROM runs WHERE project_id=?) runs,"
            " (SELECT COUNT(*) FROM models WHERE project_id=?) models", (p["id"], p["id"], p["id"])) or {}
        return {"id": p["id"], "slug": p["slug"], "name": p["name"], "description": p["description"],
                "created_at": iso(p["created_at"]), "updated_at": iso(p["updated_at"]),
                "notebooks": counts.get("nbs", 0), "runs": counts.get("runs", 0), "models": counts.get("models", 0),
                "folder": f"projects/{p['slug']}"}

    def projects(self) -> list[dict[str, Any]]:
        return [self.project_out(p) for p in
                self.db.q("SELECT * FROM projects WHERE archived=0 ORDER BY updated_at DESC")]

    def project_row(self, ref: Any) -> dict[str, Any]:
        r = None
        if isinstance(ref, int) or (isinstance(ref, str) and ref.isdigit()):
            r = self.db.one("SELECT * FROM projects WHERE id=?", (int(ref),))
        if r is None and isinstance(ref, str):
            r = self.db.one("SELECT * FROM projects WHERE slug=? OR lower(name)=lower(?)", (ref, ref))
        if not r:
            raise NotFound(f"No project {ref!r}.")
        return r

    def create_project(self, name: str, description: str = "", actor: Actor = SYSTEM) -> dict[str, Any]:
        name = (name or "").strip()[:80]
        if not name:
            raise Invalid("Give the project a name.")
        base = slugify(name, "project")
        slug, i = base, 2
        while self.db.one("SELECT 1 FROM projects WHERE slug=?", (slug,)):
            slug, i = f"{base}-{i}", i + 1
        t = self.now()
        pid = self.db.x("INSERT INTO projects(slug,name,description,created_at,updated_at) VALUES(?,?,?,?,?)",
                        (slug, name, (description or "").strip()[:2000], t, t)).lastrowid
        for sub in ("notebooks", "runs", "models"):
            (self.store / "projects" / slug / sub).mkdir(parents=True, exist_ok=True)
        self.log(actor, "project.create", name)
        self.emit("projects")
        return self.project_out(self.project_row(pid))

    def update_project(self, ref: Any, name: str | None = None, description: str | None = None,
                       actor: Actor = SYSTEM) -> dict[str, Any]:
        p = self.project_row(ref)
        self.db.x("UPDATE projects SET name=COALESCE(?,name), description=COALESCE(?,description), updated_at=? WHERE id=?",
                  ((name or "").strip()[:80] or None, description, self.now(), p["id"]))
        self.log(actor, "project.update", p["name"])
        self.emit("projects")
        return self.project_out(self.project_row(p["id"]))

    def touch_project(self, pid: int) -> None:
        self.db.x("UPDATE projects SET updated_at=? WHERE id=?", (self.now(), pid))

    # ------------------------------------------------------------------ notebooks

    def nb_row(self, ref: Any, project: Any = None) -> dict[str, Any]:
        r = None
        if isinstance(ref, int) or (isinstance(ref, str) and ref.isdigit()):
            r = self.db.one("SELECT * FROM notebooks WHERE id=?", (int(ref),))
        elif isinstance(ref, str):
            if "/" in ref and project is None:
                project, ref = ref.split("/", 1)
            q = "SELECT n.* FROM notebooks n JOIN projects p ON p.id=n.project_id WHERE (n.slug=? OR lower(n.name)=lower(?)) AND n.trashed_at IS NULL"
            args: list[Any] = [ref.removesuffix(".ipynb"), ref.removesuffix(".ipynb")]
            if project is not None:
                pr = self.project_row(project)
                q += " AND n.project_id=?"
                args.append(pr["id"])
            rows = self.db.q(q + " ORDER BY n.updated_at DESC", args)
            if len(rows) > 1 and project is None:
                raise Invalid(f"Several notebooks are called {ref!r}: give the project too (project/notebook).")
            r = rows[0] if rows else None
        if not r:
            raise NotFound(f"No notebook {ref!r}.")
        return r

    def nb_file(self, n: dict[str, Any]) -> Path:
        p = self.project_row(n["project_id"])
        return self.store / "projects" / p["slug"] / "notebooks" / f"{n['slug']}.ipynb"

    def nb_out(self, n: dict[str, Any]) -> dict[str, Any]:
        p = self.project_row(n["project_id"])
        last = self.db.one("SELECT id, number, status, provider, runtime_name, created_at FROM runs "
                           "WHERE notebook_id=? ORDER BY id DESC LIMIT 1", (n["id"],))
        return {"id": n["id"], "slug": n["slug"], "name": n["name"], "rev": n["rev"],
                "project": {"id": p["id"], "slug": p["slug"], "name": p["name"]},
                "runtime_id": n["runtime_id"], "updated_at": iso(n["updated_at"]), "updated_by": n["updated_by"],
                "created_at": iso(n["created_at"]), "trashed": n["trashed_at"] is not None,
                "file": f"projects/{p['slug']}/notebooks/{n['slug']}.ipynb",
                "last_run": ({"id": last["id"], "number": last["number"], "status": last["status"],
                              "provider": last["provider"], "runtime": last["runtime_name"],
                              "at": iso(last["created_at"])} if last else None)}

    def notebooks(self, project: Any = None, trashed: bool = False) -> list[dict[str, Any]]:
        q = "SELECT * FROM notebooks WHERE " + ("trashed_at IS NOT NULL" if trashed else "trashed_at IS NULL")
        args: list[Any] = []
        if project is not None:
            q += " AND project_id=?"
            args.append(self.project_row(project)["id"])
        return [self.nb_out(n) for n in self.db.q(q + " ORDER BY updated_at DESC", args)]

    def read_nb(self, ref: Any) -> tuple[dict[str, Any], dict[str, Any]]:
        n = self.nb_row(ref)
        f = self.nb_file(n)
        if not f.exists():
            doc = nbf.empty(n["name"])
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text(nbf.to_disk(doc))
            return n, doc
        return n, nbf.parse(f.read_bytes())

    def _write_nb(self, n: dict[str, Any], doc: dict[str, Any]) -> None:
        f = self.nb_file(n)
        f.parent.mkdir(parents=True, exist_ok=True)
        tmp = f.with_suffix(".ipynb.tmp")
        tmp.write_text(nbf.to_disk(doc))
        os.replace(tmp, f)

    def _checkpoint(self, n: dict[str, Any], doc: dict[str, Any], rev: int) -> None:
        h = self.nb_file(n).parent / ".history" / n["slug"]
        h.mkdir(parents=True, exist_ok=True)
        (h / f"{rev:05d}.ipynb").write_text(nbf.to_disk(doc))
        old = sorted(h.glob("*.ipynb"))
        for x in old[:-HISTORY_KEEP]:
            x.unlink(missing_ok=True)

    def create_nb(self, project: Any, name: str, doc: dict[str, Any] | None = None,
                  actor: Actor = SYSTEM) -> dict[str, Any]:
        p = self.project_row(project)
        name = (name or "").strip().removesuffix(".ipynb")[:100] or "Untitled"
        base = slugify(name, "notebook")
        slug, i = base, 2
        while self.db.one("SELECT 1 FROM notebooks WHERE project_id=? AND slug=?", (p["id"], slug)):
            slug, i = f"{base}-{i}", i + 1
        doc = nbf.normalize(doc) if doc else nbf.empty(name)
        t = self.now()
        nid = self.db.x("INSERT INTO notebooks(project_id,slug,name,rev,created_at,updated_at,updated_by) VALUES(?,?,?,?,?,?,?)",
                        (p["id"], slug, name, 1, t, t, actor.who)).lastrowid
        n = self.nb_row(nid)
        self._write_nb(n, doc)
        self._checkpoint(n, doc, 1)
        self.touch_project(p["id"])
        self.log(actor, "notebook.create", f"{p['slug']}/{slug}", undo={"trash_notebook": nid})
        self.emit("notebooks", project=p["id"])
        return self.nb_out(n)

    def save_nb(self, ref: Any, cells: list[dict[str, Any]], base_rev: int | None, actor: Actor,
                metadata: dict[str, Any] | None = None, log: bool = True) -> dict[str, Any]:
        """Save cell sources from an editor. Outputs the caller leaves out are kept from the file
        (the server owns outputs; they arrive from runtimes while you type)."""
        with self.db.tx():
            n, cur = self.read_nb(ref)
            if base_rev is not None and base_rev != n["rev"]:
                raise Conflict(f"This notebook changed elsewhere (now revision {n['rev']}, you had {base_rev}).")
            by_id = {c["id"]: c for c in cur["cells"]}
            fresh = []
            for c in cells:
                if not isinstance(c, dict):
                    continue
                ct = c.get("cell_type", "code")
                cell = nbf.new_cell(ct, nbf.text(c.get("source")), str(c.get("id") or "") or None)
                old = by_id.get(cell["id"])
                cell["metadata"] = c.get("metadata") if isinstance(c.get("metadata"), dict) else (old or {}).get("metadata", {})
                if ct == "code":
                    if "outputs" in c:
                        cell["outputs"] = [x for x in (nbf.normalize_output(o) for o in c.get("outputs") or []) if x]
                        cell["execution_count"] = c.get("execution_count") if isinstance(c.get("execution_count"), int) else None
                    elif old and old.get("cell_type") == "code":
                        cell["outputs"] = old.get("outputs", [])
                        cell["execution_count"] = old.get("execution_count")
                fresh.append(cell)
            doc = nbf.normalize({"cells": fresh, "metadata": {**cur["metadata"], **(metadata or {})}})
            sources_changed = [(c["id"], c["cell_type"], c["source"]) for c in doc["cells"]] != \
                              [(c["id"], c["cell_type"], c["source"]) for c in cur["cells"]]
            rev = n["rev"] + 1 if sources_changed else n["rev"]
            self._write_nb(n, doc)
            if sources_changed:
                self.db.x("UPDATE notebooks SET rev=?, updated_at=?, updated_by=? WHERE id=?",
                          (rev, self.now(), actor.who, n["id"]))
                self._checkpoint(n, doc, rev)
                self.touch_project(n["project_id"])
        if sources_changed:
            if log:
                self.log(actor, "notebook.edit", n["name"], {"rev": rev},
                         undo={"restore_notebook": n["id"], "rev": n["rev"]})
            self.emit("notebook", id=n["id"], rev=rev, by=actor.who, via=actor.via)
        return {"rev": rev, "changed": sources_changed}

    def edit_cells(self, ref: Any, ops: list[dict[str, Any]], actor: Actor) -> dict[str, Any]:
        """Agent edits: replace / insert / delete / move cells by id or index, applied in order."""
        n, doc = self.read_nb(ref)
        cells = doc["cells"]

        def find(op: dict[str, Any]) -> int:
            if op.get("cell_id"):
                for i, c in enumerate(cells):
                    if c["id"] == op["cell_id"]:
                        return i
                raise NotFound(f"No cell {op['cell_id']!r}.")
            if isinstance(op.get("index"), int) and -len(cells) <= op["index"] < len(cells):
                return op["index"] % len(cells)
            raise Invalid("Give a cell_id or a valid index.")

        made = []
        for op in ops:
            kind = op.get("op")
            if kind == "replace":
                i = find(op)
                cells[i]["source"] = nbf.text(op.get("source"))
                if op.get("cell_type") in nbf.CELL_TYPES and op["cell_type"] != cells[i]["cell_type"]:
                    cells[i] = {**nbf.new_cell(op["cell_type"], cells[i]["source"], cells[i]["id"])}
            elif kind == "insert":
                cell = nbf.new_cell(op.get("cell_type") or "code", nbf.text(op.get("source")))
                if op.get("after"):
                    i = find({"cell_id": op["after"]}) + 1
                elif op.get("before"):
                    i = find({"cell_id": op["before"]})
                elif isinstance(op.get("index"), int):
                    i = max(0, min(len(cells), op["index"]))
                else:
                    i = len(cells)
                cells.insert(i, cell)
                made.append(cell["id"])
            elif kind == "delete":
                cells.pop(find(op))
            elif kind == "move":
                c = cells.pop(find(op))
                to = max(0, min(len(cells), int(op.get("to", len(cells)))))
                cells.insert(to, c)
            else:
                raise Invalid("Each op needs op: replace, insert, delete or move.")
        res = self.save_nb(n["id"], [dict(c) for c in cells], None, actor)
        return {**res, "new_cell_ids": made, "cells": nbf.outline(self.read_nb(n["id"])[1], 300)}

    def set_cell_outputs(self, nb_id: int, cell_id: str, outputs: list[dict[str, Any]],
                         count: int | None) -> bool:
        """Write a cell's outputs into the notebook file without changing its revision."""
        with self.db.tx():
            try:
                n, doc = self.read_nb(nb_id)
            except NotFound:
                return False
            for c in doc["cells"]:
                if c["id"] == cell_id and c["cell_type"] == "code":
                    c["outputs"] = outputs
                    c["execution_count"] = count
                    self._write_nb(n, doc)
                    return True
        return False

    def rename_nb(self, ref: Any, name: str, actor: Actor) -> dict[str, Any]:
        n = self.nb_row(ref)
        name = (name or "").strip().removesuffix(".ipynb")[:100]
        if not name:
            raise Invalid("Give it a name.")
        self.db.x("UPDATE notebooks SET name=?, updated_at=? WHERE id=?", (name, self.now(), n["id"]))
        self.log(actor, "notebook.rename", f"{n['name']} → {name}")
        self.emit("notebooks", project=n["project_id"])
        return self.nb_out(self.nb_row(n["id"]))

    def trash_nb(self, ref: Any, actor: Actor, restore: bool = False) -> dict[str, Any]:
        n = self.nb_row(ref) if not restore else self.db.one("SELECT * FROM notebooks WHERE id=?", (int(ref),))
        if not n:
            raise NotFound("No such notebook.")
        self.db.x("UPDATE notebooks SET trashed_at=? WHERE id=?", (None if restore else self.now(), n["id"]))
        self.log(actor, "notebook.restore" if restore else "notebook.trash", n["name"],
                 undo=None if restore else {"restore_trashed": n["id"]})
        self.emit("notebooks", project=n["project_id"])
        return self.nb_out(self.db.one("SELECT * FROM notebooks WHERE id=?", (n["id"],)))  # type: ignore[arg-type]

    def set_nb_runtime(self, ref: Any, runtime_id: int | None) -> None:
        self.db.x("UPDATE notebooks SET runtime_id=? WHERE id=?", (runtime_id, self.nb_row(ref)["id"]))

    def checkpoints(self, ref: Any) -> list[dict[str, Any]]:
        n = self.nb_row(ref)
        h = self.nb_file(n).parent / ".history" / n["slug"]
        out = []
        for f in sorted(h.glob("*.ipynb"), reverse=True):
            st = f.stat()
            out.append({"rev": int(f.stem), "at": iso(st.st_mtime), "size": st.st_size})
        return out

    def checkpoint_doc(self, ref: Any, rev: int) -> dict[str, Any]:
        n = self.nb_row(ref)
        f = self.nb_file(n).parent / ".history" / n["slug"] / f"{int(rev):05d}.ipynb"
        if not f.exists():
            raise NotFound(f"No checkpoint for revision {rev}.")
        return nbf.parse(f.read_bytes())

    def restore_checkpoint(self, ref: Any, rev: int, actor: Actor) -> dict[str, Any]:
        doc = self.checkpoint_doc(ref, rev)
        n = self.nb_row(ref)
        res = self.save_nb(n["id"], doc["cells"], None, actor, log=False)
        self.log(actor, "notebook.restore_rev", n["name"], {"to": rev, "rev": res["rev"]})
        return res

    def undo(self, activity_id: int, actor: Actor) -> dict[str, Any]:
        a = self.db.one("SELECT * FROM activity WHERE id=?", (activity_id,))
        if not a or not a["undo"]:
            raise Invalid("That change can't be undone.")
        u = jload(a["undo"], {})
        if "restore_notebook" in u:
            self.restore_checkpoint(u["restore_notebook"], u["rev"], actor)
        elif "trash_notebook" in u:
            self.trash_nb(u["trash_notebook"], actor)
        elif "restore_trashed" in u:
            self.trash_nb(u["restore_trashed"], actor, restore=True)
        else:
            raise Invalid("That change can't be undone.")
        self.db.x("UPDATE activity SET undo=NULL WHERE id=?", (activity_id,))
        return {"ok": True}

    # ------------------------------------------------------------------ runs

    def run_row(self, run_id: int) -> dict[str, Any]:
        r = self.db.one("SELECT * FROM runs WHERE id=?", (int(run_id),))
        if not r:
            raise NotFound(f"No run {run_id}.")
        return r

    def run_out(self, r: dict[str, Any], full: bool = False) -> dict[str, Any]:
        p = self.db.one("SELECT slug, name FROM projects WHERE id=?", (r["project_id"],)) or {"slug": "?", "name": "?"}
        nbn = self.db.one("SELECT name, slug FROM notebooks WHERE id=?", (r["notebook_id"],)) if r["notebook_id"] else None
        end = r["finished_at"] or (self.now() if r["status"] in ("running", "starting") and r["started_at"] else None)
        out = {
            "id": r["id"], "number": r["number"], "title": r["title"] or (nbn["name"] if nbn else "Scratch"),
            "project": {"id": r["project_id"], "slug": p["slug"], "name": p["name"]},
            "notebook": ({"id": r["notebook_id"], "name": nbn["name"], "rev": r["notebook_rev"]} if nbn else None),
            "runtime": {"id": r["runtime_id"], "name": r["runtime_name"], "kind": r["provider"]},
            "mode": r["mode"], "status": r["status"], "error": r["error"],
            "params": jload(r["params"], {}), "options": jload(r["options"], {}),
            "summary": jload(r["summary"], {}), "progress": jload(r["progress"], {}),
            "external": jload(r["external"], None), "notes": r["notes"], "tags": jload(r["tags"], []),
            "starred": bool(r["starred"]), "created_by": r["created_by"],
            "created_at": iso(r["created_at"]), "started_at": iso(r["started_at"]), "finished_at": iso(r["finished_at"]),
            "duration_s": round(end - r["started_at"], 1) if end and r["started_at"] else None,
            "folder": r["dir"],
        }
        if full:
            out["artifacts"] = self.artifacts(r["id"])
            out["metric_keys"] = [x["key"] for x in self.db.q(
                "SELECT key, COUNT(*) n FROM metrics WHERE run_id=? GROUP BY key ORDER BY MIN(rowid)", (r["id"],))]
            out["logged_params"] = {x["key"]: jload(x["value"], x["value"]) for x in
                                    self.db.q("SELECT key, value FROM params WHERE run_id=?", (r["id"],))}
            out["models"] = [{"name": m["name"], "version": m["version"], "id": m["id"], "model_id": m["model_id"]}
                             for m in self.db.q("SELECT v.id, v.version, v.model_id, m.name FROM model_versions v "
                                                "JOIN models m ON m.id=v.model_id WHERE v.run_id=?", (r["id"],))]
        return out

    def create_run(self, *, project_id: int, notebook_id: int | None, notebook_rev: int | None,
                   runtime: dict[str, Any], mode: str, actor: Actor, params: dict | None = None,
                   options: dict | None = None, title: str = "", source: dict | None = None) -> dict[str, Any]:
        p = self.project_row(project_id)
        with self.db.tx():
            num = (self.db.val("SELECT MAX(number) FROM runs WHERE project_id=?", (p["id"],), 0) or 0) + 1
            nb_slug = self.db.val("SELECT slug FROM notebooks WHERE id=?", (notebook_id,), "scratch") if notebook_id else "scratch"
            d = f"projects/{p['slug']}/runs/{num:04d}-{nb_slug}-{slugify(runtime['slug'])}"
            rid = self.db.x(
                "INSERT INTO runs(number,project_id,notebook_id,notebook_rev,runtime_id,runtime_name,provider,mode,status,"
                "title,params,options,dir,created_by,created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (num, p["id"], notebook_id, notebook_rev, runtime.get("id"), runtime["name"], runtime["kind"], mode,
                 "queued", (title or "")[:200], jdump(params or {}), jdump(options or {}), d, actor.who,
                 self.now())).lastrowid
        rd = self.store / d
        (rd / "outputs").mkdir(parents=True, exist_ok=True)
        if source is not None:
            (rd / "source.ipynb").write_text(nbf.to_disk(source))
        self.touch_project(p["id"])
        self._write_run_json(rid)
        self.log(actor, "run.start" if mode == "batch" else "session.start",
                 f"#{num} on {runtime['name']}", {"run": rid})
        out = self.run_out(self.run_row(rid))
        self.emit("run", run=out)
        return out

    def _write_run_json(self, run_id: int) -> None:
        r = self.run_row(run_id)
        try:
            (self.store / r["dir"]).mkdir(parents=True, exist_ok=True)
            (self.store / r["dir"] / "run.json").write_text(json.dumps(self.run_out(r), indent=1) + "\n")
        except OSError:
            pass

    def set_run(self, run_id: int, status: str | None = None, error: str | None = None,
                progress: dict | None = None, external: dict | None = None) -> dict[str, Any]:
        r = self.run_row(run_id)
        if r["status"] in TERMINAL and status and status not in TERMINAL:
            return self.run_out(r)
        t = self.now()
        fields: dict[str, Any] = {}
        if status:
            fields["status"] = status
            if status in ("starting", "running") and not r["started_at"]:
                fields["started_at"] = t
            if status in TERMINAL and not r["finished_at"]:
                fields["finished_at"] = t
        if error is not None:
            fields["error"] = error[:4000]
        if progress is not None:
            fields["progress"] = jdump(progress)
        if external is not None:
            fields["external"] = jdump({**(jload(r["external"], {}) or {}), **external})
        if fields:
            self.db.x(f"UPDATE runs SET {', '.join(k + '=?' for k in fields)} WHERE id=?", (*fields.values(), run_id))
        out = self.run_out(self.run_row(run_id))
        if status and status in TERMINAL and r["status"] not in TERMINAL:
            self.finalize(run_id)
            out = self.run_out(self.run_row(run_id))
            for cb in self.on_run_finished:
                cb(run_id)
        self._write_run_json(run_id)
        self.emit("run", run=out)
        return out

    def runs(self, project: Any = None, notebook: Any = None, status: str = "", runtime_id: int | None = None,
             mode: str = "", q: str = "", limit: int = 50, starred: bool = False) -> list[dict[str, Any]]:
        sql = "SELECT * FROM runs WHERE 1=1"
        args: list[Any] = []
        if project is not None:
            sql += " AND project_id=?"
            args.append(self.project_row(project)["id"])
        if notebook is not None:
            sql += " AND notebook_id=?"
            args.append(self.nb_row(notebook)["id"])
        if status == "active":
            sql += " AND status IN ('queued','starting','running')"
        elif status:
            sql += " AND status=?"
            args.append(status)
        if runtime_id:
            sql += " AND runtime_id=?"
            args.append(runtime_id)
        if mode:
            sql += " AND mode=?"
            args.append(mode)
        if starred:
            sql += " AND starred=1"
        if q:
            sql += " AND (title LIKE ? OR notes LIKE ? OR runtime_name LIKE ? OR tags LIKE ?)"
            args += [f"%{q}%"] * 4
        sql += " ORDER BY id DESC LIMIT ?"
        args.append(max(1, min(500, int(limit))))
        return [self.run_out(r) for r in self.db.q(sql, args)]

    def update_run(self, run_id: int, actor: Actor, notes: str | None = None, tags: list[str] | None = None,
                   starred: bool | None = None, title: str | None = None) -> dict[str, Any]:
        r = self.run_row(run_id)
        if notes is not None:
            self.db.x("UPDATE runs SET notes=? WHERE id=?", (notes[:20000], r["id"]))
        if tags is not None:
            self.db.x("UPDATE runs SET tags=? WHERE id=?", (jdump([str(t)[:40] for t in tags][:20]), r["id"]))
        if starred is not None:
            self.db.x("UPDATE runs SET starred=? WHERE id=?", (1 if starred else 0, r["id"]))
        if title is not None:
            self.db.x("UPDATE runs SET title=? WHERE id=?", (title[:200], r["id"]))
        self.log(actor, "run.update", f"#{r['number']}")
        self._write_run_json(r["id"])
        out = self.run_out(self.run_row(r["id"]))
        self.emit("run", run=out)
        return out

    def delete_run(self, run_id: int, actor: Actor) -> None:
        r = self.run_row(run_id)
        if r["status"] in ACTIVE:
            raise Conflict("Stop the run before deleting it.")
        src = self.store / r["dir"]
        if src.exists():
            dst = self.store / ".trash" / f"{int(self.now())}-{src.name}"
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(src), str(dst))
        self.db.x("DELETE FROM runs WHERE id=?", (r["id"],))
        self.log(actor, "run.delete", f"#{r['number']} {r['title']}")
        self.emit("run_deleted", id=r["id"])

    def purge_trash(self, days: int = 30) -> None:
        t = self.store / ".trash"
        if not t.exists():
            return
        cutoff = self.now() - days * 86400
        for x in t.iterdir():
            try:
                if x.stat().st_mtime < cutoff:
                    shutil.rmtree(x) if x.is_dir() else x.unlink()
            except OSError:
                pass

    # ------------------------------------------------------------------ cell executions (journal)

    def add_exec(self, run_id: int, exec_id: str, code: str, cell_id: str | None, idx: int | None,
                 actor: Actor) -> None:
        self.db.x("INSERT OR REPLACE INTO execs(id,run_id,cell_id,idx,code,status,created_by) VALUES(?,?,?,?,?,?,?)",
                  (exec_id, run_id, cell_id, idx, code, "queued", actor.who))

    def finish_exec(self, exec_id: str, status: str, outputs: list[dict[str, Any]], count: int | None,
                    started: float | None, finished: float | None) -> None:
        self.db.x("UPDATE execs SET status=?, outputs=?, count=?, started_at=?, finished_at=? WHERE id=?",
                  (status, jdump(outputs), count, started, finished, exec_id))

    def execs(self, run_id: int, limit: int = 200) -> list[dict[str, Any]]:
        rows = self.db.q("SELECT * FROM execs WHERE run_id=? ORDER BY COALESCE(started_at, 1e18), rowid LIMIT ?",
                         (run_id, limit))
        return [{"id": e["id"], "cell_id": e["cell_id"], "index": e["idx"], "code": e["code"],
                 "outputs": jload(e["outputs"], []), "status": e["status"], "count": e["count"],
                 "started_at": iso(e["started_at"]), "finished_at": iso(e["finished_at"]),
                 "seconds": round(e["finished_at"] - e["started_at"], 2) if e["finished_at"] and e["started_at"] else None}
                for e in rows]

    def write_journal(self, run_id: int) -> None:
        """journal.md: a readable record of an interactive session."""
        r = self.run_row(run_id)
        if r["mode"] != "interactive":
            return
        parts = [f"# Session #{r['number']} on {r['runtime_name']}\n"]
        for e in self.execs(run_id, 5000):
            parts.append(f"\n## [{e['count'] or ' '}] {e['started_at'] or ''} · {e['status']}"
                         f"{' · %.1fs' % e['seconds'] if e['seconds'] else ''}\n\n```python\n{e['code']}\n```\n")
            txt = nbf.outputs_text(e["outputs"], 3000)
            if txt:
                parts.append(f"\n```text\n{txt}\n```\n")
        (self.store / r["dir"]).mkdir(parents=True, exist_ok=True)
        (self.store / r["dir"] / "journal.md").write_text("".join(parts))

    def write_executed(self, run_id: int, cell_outputs: dict[str, tuple[list, int | None]]) -> None:
        r = self.run_row(run_id)
        src = self.store / r["dir"] / "source.ipynb"
        if not src.exists():
            return
        doc = nbf.parse(src.read_bytes())
        for c in doc["cells"]:
            if c["id"] in cell_outputs:
                c["outputs"], c["execution_count"] = cell_outputs[c["id"]]
        (self.store / r["dir"] / "executed.ipynb").write_text(nbf.to_disk(doc))

    def executed(self, run_id: int) -> dict[str, Any] | None:
        r = self.run_row(run_id)
        for name in ("executed.ipynb", "source.ipynb"):
            f = self.store / r["dir"] / name
            if f.exists():
                return nbf.parse(f.read_bytes())
        return None

    # ------------------------------------------------------------------ outputs, metrics, params

    def out_dir(self, run_id: int) -> Path:
        return self.store / self.run_row(run_id)["dir"] / "outputs"

    def put_file(self, run_id: int, rel: str, src: Path) -> dict[str, Any] | None:
        """Move an uploaded file into the run's outputs and index it."""
        r = self.run_row(run_id)
        rel = safe_rel(rel)
        dst = self.store / r["dir"] / "outputs" / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        os.replace(src, dst)
        if rel.startswith(".smartlab/"):
            self.ingest_meta(run_id, rel)
            return None
        return self.index_artifact(run_id, rel)

    def index_artifact(self, run_id: int, rel: str) -> dict[str, Any]:
        r = self.run_row(run_id)
        f = self.store / r["dir"] / "outputs" / rel
        mime = mimetypes.guess_type(rel)[0] or "application/octet-stream"
        self.db.x("INSERT INTO artifacts(run_id,path,stored,size,mime,updated_at) VALUES(?,?,?,?,?,?) "
                  "ON CONFLICT(run_id,path) DO UPDATE SET size=excluded.size, stored=excluded.stored, updated_at=excluded.updated_at",
                  (run_id, rel, f"{r['dir']}/outputs/{rel}", f.stat().st_size, mime, self.now()))
        a = self.db.one("SELECT * FROM artifacts WHERE run_id=? AND path=?", (run_id, rel))
        self.emit("artifact", run=run_id, path=rel)
        return self.artifact_out(a)  # type: ignore[arg-type]

    @staticmethod
    def artifact_out(a: dict[str, Any]) -> dict[str, Any]:
        return {"id": a["id"], "path": a["path"], "size": a["size"], "mime": a["mime"],
                "updated_at": iso(a["updated_at"]), "model_version_id": a["model_version_id"],
                "file": a["stored"]}

    def artifacts(self, run_id: int) -> list[dict[str, Any]]:
        return [self.artifact_out(a) for a in
                self.db.q("SELECT * FROM artifacts WHERE run_id=? ORDER BY path", (run_id,))]

    def artifact_path(self, run_id: int, rel: str) -> Path:
        r = self.run_row(run_id)
        rel = safe_rel(rel)
        a = self.db.one("SELECT stored FROM artifacts WHERE run_id=? AND path=?", (run_id, rel))
        p = self.store / (a["stored"] if a else f"{r['dir']}/outputs/{rel}")
        if not p.is_file():
            raise NotFound("No such file in this run.")
        return p

    def ingest_meta(self, run_id: int, rel: str) -> None:
        f = self.out_dir(run_id) / rel
        name = rel.split("/", 1)[1]
        if name == "metrics.jsonl":
            self.ingest_metrics(run_id, f)
        elif name == "params.jsonl":
            rows = []
            for ln in f.read_text(errors="replace").splitlines():
                d = jload(ln, {})
                if isinstance(d, dict):
                    rows += [(run_id, str(k)[:100], jdump(v)) for k, v in d.items()]
            if rows:
                self.db.many("INSERT OR REPLACE INTO params(run_id,key,value) VALUES(?,?,?)", rows)
                self.emit("params", run=run_id)
        elif name == "models.jsonl":
            self.ingest_models(run_id)
        elif name == "notes.jsonl":
            notes = [jload(ln, {}).get("text", "") for ln in f.read_text(errors="replace").splitlines()]
            r = self.run_row(run_id)
            auto = "\n".join(f"- {n}" for n in notes if n)
            if auto and auto not in r["notes"]:
                self.db.x("UPDATE runs SET notes=? WHERE id=?", ((r["notes"] + "\n" if r["notes"] else "") + auto, run_id))

    def ingest_metrics(self, run_id: int, f: Path) -> int:
        r = self.run_row(run_id)
        lines = f.read_text(errors="replace").splitlines()
        new = lines[r["metric_lines"]:]
        if not new:
            return 0
        rows, summary = [], jload(r["summary"], {}) or {}
        for ln in new:
            d = jload(ln, None)
            if not isinstance(d, dict):
                continue
            step, t = d.pop("_step", None), d.pop("_t", None)
            for k, v in d.items():
                if isinstance(v, (int, float)) and not isinstance(v, bool) and v == v:
                    rows.append((run_id, str(k)[:100], step, float(v), t))
                    summary[str(k)[:100]] = float(v)
        if rows:
            self.db.many("INSERT INTO metrics(run_id,key,step,value,t) VALUES(?,?,?,?,?)", rows)
        self.db.x("UPDATE runs SET metric_lines=?, summary=? WHERE id=?", (len(lines), jdump(summary), run_id))
        self.emit("metrics", run=run_id, rows=[{"key": k, "step": s, "value": v} for _, k, s, v, _ in rows[-500:]])
        return len(rows)

    def metrics(self, run_id: int, keys: list[str] | None = None, max_points: int = 2000) -> dict[str, list]:
        self.run_row(run_id)
        out: dict[str, list] = {}
        for m in self.db.q("SELECT key, step, value, t FROM metrics WHERE run_id=? ORDER BY rowid", (run_id,)):
            if keys and m["key"] not in keys:
                continue
            out.setdefault(m["key"], []).append([m["step"], m["value"]])
        for k, pts in out.items():
            if len(pts) > max_points:
                stride = len(pts) / max_points
                out[k] = [pts[int(i * stride)] for i in range(max_points - 1)] + [pts[-1]]
            # missing steps become 0, 1, 2… so every series can be drawn
            if any(p[0] is None for p in out[k]):
                out[k] = [[i if p[0] is None else p[0], p[1]] for i, p in enumerate(out[k])]
        return out

    def compare(self, run_ids: list[int]) -> dict[str, Any]:
        runs = [self.run_out(self.run_row(i), full=True) for i in run_ids[:12]]
        keys: list[str] = []
        for r in runs:
            for k in r["metric_keys"]:
                if k not in keys:
                    keys.append(k)
        best = {}
        for k in keys:
            vals = [(r["summary"].get(k), r["id"]) for r in runs if r["summary"].get(k) is not None]
            if vals:
                lower = any(w in k.lower() for w in ("loss", "err", "mae", "mse", "rmse", "perplexity", "time"))
                best[k] = (min if lower else max)(vals)[1]
        params = sorted({k for r in runs for k in list(r["params"]) + list(r["logged_params"])})
        return {"runs": runs, "metric_keys": keys, "best": best, "param_keys": params,
                "series": {r["id"]: self.metrics(r["id"], max_points=800) for r in runs}}

    # ------------------------------------------------------------------ models

    def finalize(self, run_id: int) -> None:
        """Register the models a run saved (outputs/.smartlab/models.jsonl) as new versions."""
        r = self.run_row(run_id)
        out = self.store / r["dir"] / "outputs"
        mf = out / ".smartlab" / "metrics.jsonl"
        if mf.exists():
            self.ingest_metrics(run_id, mf)
        for name in ("params.jsonl", "notes.jsonl"):
            if (out / ".smartlab" / name).exists():
                self.ingest_meta(run_id, f".smartlab/{name}")
        self.ingest_models(run_id)
        if r["mode"] == "interactive":
            try:
                self.write_journal(run_id)
            except OSError:
                pass

    def ingest_models(self, run_id: int) -> list[dict[str, Any]]:
        """Each new line of outputs/.smartlab/models.jsonl becomes a new model version."""
        f = self.out_dir(run_id) / ".smartlab" / "models.jsonl"
        if not f.exists():
            return []
        key = f"models_seen:{run_id}"
        seen = int(self.db.meta(key, 0) or 0)
        made = []
        rows = f.read_text(errors="replace").splitlines()
        for ln in rows[seen:]:
            d = jload(ln, None)
            if not isinstance(d, dict) or not d.get("name"):
                continue
            try:
                made.append(self.register_model(run_id, d))
            except (OSError, Invalid) as e:
                self.db.x("UPDATE runs SET notes=notes || ? WHERE id=?", (f"\n(model {d.get('name')} not saved: {e})", run_id))
        self.db.set_meta(key, len(rows))
        return made

    def register_model(self, run_id: int, d: dict[str, Any]) -> dict[str, Any]:
        r = self.run_row(run_id)
        name = slugify(str(d["name"]), "model")
        src = self.store / r["dir"] / "outputs" / safe_rel(d.get("dir") or f"models/{name}")
        if not src.exists():
            raise Invalid(f"files for model {name} weren't uploaded")
        t = self.now()
        with self.db.tx():
            m = self.db.one("SELECT * FROM models WHERE project_id=? AND name=?", (r["project_id"], name))
            if not m:
                mid = self.db.x("INSERT INTO models(project_id,name,description,created_at,updated_at) VALUES(?,?,?,?,?)",
                                (r["project_id"], name, str(d.get("description") or "")[:500], t, t)).lastrowid
            else:
                mid = m["id"]
                self.db.x("UPDATE models SET updated_at=? WHERE id=?", (t, mid))
            ver = (self.db.val("SELECT MAX(version) FROM model_versions WHERE model_id=?", (mid,), 0) or 0) + 1
            p = self.project_row(r["project_id"])
            rel = f"projects/{p['slug']}/models/{name}/v{ver}"
            dst = self.store / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(src), str(dst))
            files, size = [], 0
            for f in sorted(dst.rglob("*")):
                if f.is_file():
                    st = f.stat().st_size
                    files.append({"path": str(f.relative_to(dst)), "size": st})
                    size += st
            metrics = d.get("metrics") if isinstance(d.get("metrics"), dict) else {}
            if not metrics:
                metrics = jload(r["summary"], {}) or {}
            vid = self.db.x("INSERT INTO model_versions(model_id,version,run_id,dir,size,files,metrics,framework,note,created_at) "
                            "VALUES(?,?,?,?,?,?,?,?,?,?)",
                            (mid, ver, run_id, rel, size, jdump(files), jdump(metrics), str(d.get("framework") or "")[:40],
                             str(d.get("note") or "")[:1000], t)).lastrowid
            (dst / "model.json").write_text(json.dumps({
                "name": name, "version": ver, "run": f"#{r['number']}", "run_folder": r["dir"],
                "framework": d.get("framework") or "", "metrics": metrics, "params": jload(r["params"], {}),
                "saved_at": iso(t), "files": files}, indent=1) + "\n")
            # the run's artifact list points at the registry copy
            old_prefix = str(src.relative_to(self.store / r["dir"] / "outputs"))
            for f in files:
                self.db.x("INSERT INTO artifacts(run_id,path,stored,size,mime,model_version_id,updated_at) VALUES(?,?,?,?,?,?,?) "
                          "ON CONFLICT(run_id,path) DO UPDATE SET stored=excluded.stored, model_version_id=excluded.model_version_id",
                          (run_id, f"{old_prefix}/{f['path']}", f"{rel}/{f['path']}", f["size"],
                           mimetypes.guess_type(f["path"])[0] or "application/octet-stream", vid, t))
        self.emit("models", project=r["project_id"])
        return {"model": name, "version": ver, "id": vid}

    def models(self, project: Any = None) -> list[dict[str, Any]]:
        sql = ("SELECT m.*, p.slug pslug, p.name pname, (SELECT COUNT(*) FROM model_versions v WHERE v.model_id=m.id) n,"
               " (SELECT SUM(size) FROM model_versions v WHERE v.model_id=m.id) bytes FROM models m JOIN projects p ON p.id=m.project_id")
        args: list[Any] = []
        if project is not None:
            sql += " WHERE m.project_id=?"
            args.append(self.project_row(project)["id"])
        out = []
        for m in self.db.q(sql + " ORDER BY m.updated_at DESC", args):
            latest = self.db.one("SELECT * FROM model_versions WHERE model_id=? ORDER BY version DESC LIMIT 1", (m["id"],))
            out.append({"id": m["id"], "name": m["name"], "description": m["description"],
                        "project": {"id": m["project_id"], "slug": m["pslug"], "name": m["pname"]},
                        "versions": m["n"], "size": m["bytes"] or 0, "updated_at": iso(m["updated_at"]),
                        "latest": self.version_out(latest) if latest else None})
        return out

    def version_out(self, v: dict[str, Any]) -> dict[str, Any]:
        run = self.db.one("SELECT number, runtime_name, provider FROM runs WHERE id=?", (v["run_id"],)) if v["run_id"] else None
        return {"id": v["id"], "version": v["version"], "run_id": v["run_id"],
                "run": ({"number": run["number"], "runtime": run["runtime_name"], "kind": run["provider"]} if run else None),
                "size": v["size"], "files": jload(v["files"], []), "metrics": jload(v["metrics"], {}),
                "framework": v["framework"], "note": v["note"], "stage": v["stage"],
                "created_at": iso(v["created_at"]), "folder": v["dir"]}

    def model(self, ref: Any, project: Any = None) -> dict[str, Any]:
        m = None
        if isinstance(ref, int) or (isinstance(ref, str) and ref.isdigit()):
            m = self.db.one("SELECT * FROM models WHERE id=?", (int(ref),))
        else:
            sql, args = "SELECT * FROM models WHERE name=?", [slugify(str(ref))]
            if project is not None:
                sql += " AND project_id=?"
                args.append(self.project_row(project)["id"])
            m = self.db.one(sql + " ORDER BY updated_at DESC", args)
        if not m:
            raise NotFound(f"No model {ref!r}.")
        base = next(x for x in self.models(m["project_id"]) if x["id"] == m["id"])
        base["all_versions"] = [self.version_out(v) for v in
                                self.db.q("SELECT * FROM model_versions WHERE model_id=? ORDER BY version DESC", (m["id"],))]
        return base

    def update_version(self, vid: int, actor: Actor, stage: str | None = None, note: str | None = None) -> dict[str, Any]:
        v = self.db.one("SELECT * FROM model_versions WHERE id=?", (vid,))
        if not v:
            raise NotFound("No such model version.")
        if stage is not None:
            if stage not in ("", "candidate", "best", "archived"):
                raise Invalid("stage is '', candidate, best or archived.")
            if stage == "best":
                self.db.x("UPDATE model_versions SET stage='' WHERE model_id=? AND stage='best'", (v["model_id"],))
            self.db.x("UPDATE model_versions SET stage=? WHERE id=?", (stage, vid))
        if note is not None:
            self.db.x("UPDATE model_versions SET note=? WHERE id=?", (note[:1000], vid))
        self.log(actor, "model.update", f"v{v['version']}", {"stage": stage})
        self.emit("models")
        return self.version_out(self.db.one("SELECT * FROM model_versions WHERE id=?", (vid,)))  # type: ignore[arg-type]

    def version_file(self, vid: int, rel: str) -> Path:
        v = self.db.one("SELECT * FROM model_versions WHERE id=?", (vid,))
        if not v:
            raise NotFound("No such model version.")
        p = self.store / v["dir"] / safe_rel(rel)
        if not p.is_file():
            raise NotFound("No such file in this version.")
        return p

    # ------------------------------------------------------------------ overview

    def overview(self) -> dict[str, Any]:
        d = self.db.one("SELECT (SELECT COUNT(*) FROM projects WHERE archived=0) projects,"
                        " (SELECT COUNT(*) FROM notebooks WHERE trashed_at IS NULL) notebooks,"
                        " (SELECT COUNT(*) FROM runs) runs,"
                        " (SELECT COUNT(*) FROM runs WHERE status IN ('queued','starting','running')) active,"
                        " (SELECT COUNT(*) FROM models) models,"
                        " (SELECT COALESCE(SUM(size),0) FROM artifacts) bytes") or {}
        return d

    def disk(self) -> dict[str, Any]:
        total = 0
        for root, _dirs, files in os.walk(self.store):
            for f in files:
                try:
                    total += os.path.getsize(os.path.join(root, f))
                except OSError:
                    pass
        st = shutil.disk_usage(self.store)
        return {"store_bytes": total, "disk_free": st.free, "disk_total": st.total}
