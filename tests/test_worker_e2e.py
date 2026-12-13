"""A real worker with a real Jupyter kernel against a live server."""

from __future__ import annotations

import os
import subprocess
import sys
import time

import httpx
import pytest

from conftest import EMAIL, PASSWORD

pytest.importorskip("ipykernel")
pytest.importorskip("jupyter_client")


def wait_for(fn, timeout=60, every=0.25):
    end = time.time() + timeout
    while time.time() < end:
        v = fn()
        if v:
            return v
        time.sleep(every)
    raise AssertionError("timed out")


@pytest.fixture()
def lab(live, tmp_path):
    c = httpx.Client(base_url=live.url, timeout=30)
    c.post("/api/v1/auth/register", json={"email": EMAIL, "password": PASSWORD}).raise_for_status()
    c.headers["X-SmartLab"] = "1"
    rt = c.post("/api/v1/runtimes", json={"name": "Test box", "kind": "machine"}).json()["runtime"]
    env = dict(os.environ, HOME=str(tmp_path / "home"))
    proc = subprocess.Popen([sys.executable, "-m", "smartlab_server.cli", "worker", "--server", live.url,
                             "--token", rt["worker_token"], "--workdir", str(tmp_path / "work"), "--no-install",
                             "--label", "test-box"], env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    try:
        wait_for(lambda: c.get("/api/v1/runtimes").json()["runtimes"][0]["online"], 30)
        yield c, rt, live
    finally:
        proc.terminate()
        try:
            out = proc.communicate(timeout=10)[0]
        except subprocess.TimeoutExpired:
            proc.kill()
            out = proc.communicate()[0]
        print(out[-3000:])
        c.close()


def test_interactive_cells_stream_and_persist(lab):
    c, rt, live = lab
    p = c.post("/api/v1/projects", json={"name": "E2E"}).json()["project"]
    nb = c.post("/api/v1/notebooks", json={"project": p["slug"], "name": "inter",
                                          "cells": [{"source": "x = 6 * 7\nprint(x)"}, {"source": "x / 0"}]}).json()["notebook"]
    doc = c.get(f"/api/v1/notebooks/{nb['id']}").json()["doc"]
    a, b = doc["cells"][0]["id"], doc["cells"][1]["id"]
    r = c.post(f"/api/v1/notebooks/{nb['id']}/exec", json={"runtime": rt["id"], "code": "x = 6 * 7\nprint(x)", "cell_id": a})
    assert r.status_code == 200, r.text
    run_id = r.json()["session"]["run_id"]

    def done(cid):
        cells = c.get(f"/api/v1/notebooks/{nb['id']}").json()["doc"]["cells"]
        cell = next(x for x in cells if x["id"] == cid)
        return cell if cell["execution_count"] else None

    cell = wait_for(lambda: done(a), 90)
    assert cell["outputs"][0]["text"] == "42\n"
    c.post(f"/api/v1/notebooks/{nb['id']}/exec", json={"runtime": rt["id"], "code": "x / 0", "cell_id": b})
    cell = wait_for(lambda: done(b), 30)
    assert cell["outputs"][0]["ename"] == "ZeroDivisionError"
    v = c.get(f"/api/v1/notebooks/{nb['id']}/vars", params={"runtime": rt["id"]}).json()
    assert any(x["name"] == "x" and x["value"] == "42" for x in v["vars"])
    comp = c.post(f"/api/v1/notebooks/{nb['id']}/complete", json={"runtime": rt["id"], "code": "import o", "cursor": 8}).json()
    assert "os" in comp["matches"]
    execs = c.get(f"/api/v1/runs/{run_id}/execs").json()["execs"]
    assert [e["status"] for e in execs] == ["ok", "error"]
    c.post(f"/api/v1/notebooks/{nb['id']}/session", json={"runtime": rt["id"], "op": "stop"})
    run = wait_for(lambda: (r := c.get(f"/api/v1/runs/{run_id}").json()["run"])["status"] == "ended" and r, 15)
    journal = (live.app.state.settings.store / run["folder"] / "journal.md").read_text()
    assert "ZeroDivisionError" in journal and "x = 6 * 7" in journal


BATCH = [
    {"source": "import smartlab as lab\nlab.param(lr=lr, note='e2e')", "metadata": {}},
    {"source": "for i in range(5):\n    lab.log(step=i, loss=1/(i+1), acc=i/5)"},
    {"source": "open(lab.path('result.txt'), 'w').write('hello')\nlab.save_model({'w': [1, 2]}, 'tiny', metrics={'acc': 0.9})\nprint('done', lr)"},
]


def test_batch_run_records_everything(lab):
    c, rt, live = lab
    nb = c.post("/api/v1/notebooks", json={"project": "getting-started", "name": "batch",
                                          "cells": [{"source": "lr = 0.1", "metadata": {"tags": ["parameters"]}}] + BATCH}).json()["notebook"]
    run = c.post(f"/api/v1/notebooks/{nb['id']}/runs", json={"runtime": rt["slug"], "params": {"lr": 0.5}}).json()["run"]
    run = wait_for(lambda: (r := c.get(f"/api/v1/runs/{run['id']}").json()["run"])["status"] in ("succeeded", "failed") and r, 120)
    assert run["status"] == "succeeded", run
    assert run["summary"]["loss"] == pytest.approx(0.2) and run["logged_params"]["lr"] == 0.5
    m = c.get(f"/api/v1/runs/{run['id']}/metrics").json()["metrics"]
    assert len(m["loss"]) == 5 and m["loss"][0] == [0, 1.0]
    paths = [a["path"] for a in run["artifacts"]]
    assert "result.txt" in paths
    assert c.get(f"/api/v1/runs/{run['id']}/files/result.txt").text == "hello"
    assert run["models"][0]["name"] == "tiny"
    model = c.get("/api/v1/models/tiny").json()["model"]
    v1 = model["all_versions"][0]
    assert v1["version"] == 1 and v1["metrics"] == {"acc": 0.9} and v1["framework"] in ("joblib", "pickle")
    store = live.app.state.settings.store
    assert (store / v1["folder"] / "model.json").exists()
    executed = c.get(f"/api/v1/runs/{run['id']}/notebook").json()["doc"]
    texts = [o.get("text", "") for cell in executed["cells"] for o in cell.get("outputs", [])]
    assert "done 0.5\n" in texts       # the injected parameters won over the notebook's default
    # a failing run stops at the error
    bad = c.post("/api/v1/notebooks", json={"project": "getting-started", "name": "bad",
                                           "cells": [{"source": "raise ValueError('nope')"}, {"source": "print('never')"}]}).json()["notebook"]
    run = c.post(f"/api/v1/notebooks/{bad['id']}/runs", json={"runtime": rt["id"]}).json()["run"]
    run = wait_for(lambda: (r := c.get(f"/api/v1/runs/{run['id']}").json()["run"])["status"] in ("succeeded", "failed") and r, 60)
    assert run["status"] == "failed" and "Cell 1" in run["error"]
    execs = c.get(f"/api/v1/runs/{run['id']}/execs").json()["execs"]
    assert [e["status"] for e in execs] == ["error", "aborted"]
