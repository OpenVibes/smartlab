from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import httpx

from conftest import EMAIL, PASSWORD, LiveServer


def test_kaggle_run_round_trip(tmp_path, monkeypatch):
    state = tmp_path / "fk.json"
    monkeypatch.setenv("FAKE_KAGGLE_STATE", str(state))
    live = LiveServer(tmp_path, kaggle_cmd=[sys.executable, str(Path(__file__).parent / "fake_kaggle.py"), str(state)],
                      kaggle_poll=0.2)
    try:
        c = httpx.Client(base_url=live.url, timeout=30)
        c.post("/api/v1/auth/register", json={"email": EMAIL, "password": PASSWORD}).raise_for_status()
        c.headers["X-SmartLab"] = "1"
        rt = c.post("/api/v1/runtimes", json={"kind": "kaggle", "config": {"token": "KGAT_test"}}).json()["runtime"]
        assert rt["config"]["token"] is None and rt["config"]["token_hint"] == "…test"   # never sent back
        assert c.post(f"/api/v1/runtimes/{rt['id']}/test").json()["username"] == "tester"
        nb = c.get("/api/v1/notebooks").json()["notebooks"][0]
        # interactive cells aren't possible on Kaggle
        r = c.post(f"/api/v1/notebooks/{nb['id']}/exec", json={"runtime": "kaggle", "code": "1"})
        assert r.status_code == 400
        run = c.post(f"/api/v1/notebooks/{nb['id']}/runs", json={"runtime": "kaggle", "params": {"epochs": 3},
                                                                 "options": {"accelerator": "gpu-t4", "datasets": ["a/b"]}}).json()["run"]
        end = time.time() + 30
        while time.time() < end:
            run = c.get(f"/api/v1/runs/{run['id']}").json()["run"]
            if run["status"] in ("succeeded", "failed"):
                break
            time.sleep(0.2)
        assert run["status"] == "succeeded", run
        st = json.loads(state.read_text())
        meta = st["meta"]
        assert meta["id"] == "tester/smartlab-getting-started-welcome-to-smart-lab"
        assert meta["is_private"] and meta["enable_gpu"] and meta["machine_shape"] == "NvidiaTeslaT4"
        assert meta["dataset_sources"] == ["a/b"] and meta["kernel_type"] == "script"
        assert "epochs = 3" in __import__("base64").b64decode(st["script"].split('b64decode("')[1].split('"')[0]).decode()
        assert run["external"]["url"].endswith("welcome-to-smart-lab")
        assert run["summary"]["loss"] == 0.25
        assert [a["path"] for a in run["artifacts"]] == ["models/kg/w.bin", "submission.csv"]
        assert run["models"][0]["name"] == "kg"
        execs = c.get(f"/api/v1/runs/{run['id']}/execs").json()["execs"]
        assert execs[0]["outputs"][0]["text"] == "1\n"
        assert "cell 1/1 done" in c.get(f"/api/v1/runs/{run['id']}/log").text
    finally:
        live.stop()
