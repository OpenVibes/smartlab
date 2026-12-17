"""Colab through Google's API, end to end against a stand-in for Google's Colab CLI (tests/fake_colab.py):
sign-in, a whole notebook run (new → upload → start → status → pack → download → stop) and a refused GPU."""

from __future__ import annotations

import importlib.util
import json
import sys
import time
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import httpx
import pytest

from conftest import EMAIL, PASSWORD, LiveServer
from smartlab_server import colab_api

SCRIPT = """# %% tags=["parameters"]
epochs = 1
# %%
import smartlab as lab
lab.param(epochs=epochs)
for step in range(epochs):
    lab.log(step=step, loss=1.0 / (step + 1))
open("result.txt", "w").write("done")
lab.save("result.txt")
print(6 * 7)
"""


def _wait(c: httpx.Client, run_id: int, timeout: float = 120) -> dict:
    end = time.time() + timeout
    while time.time() < end:
        run = c.get(f"/api/v1/runs/{run_id}").json()["run"]
        if run["status"] in ("succeeded", "failed", "cancelled"):
            return run
        time.sleep(0.3)
    raise AssertionError(f"run {run_id} still {run['status']}")


def test_colab_api_round_trip(tmp_path, monkeypatch):
    pytest.importorskip("nbclient")
    pytest.importorskip("ipykernel")
    state = tmp_path / "fake-colab"
    monkeypatch.setattr(colab_api.SignIn, "finish", lambda self, rid, code: {
        "type": "authorized_user", "client_id": "cid", "client_secret": "cs", "refresh_token": "test-refresh",
        "account": "tester@example.com"} if code == "4/good-code" else (_ for _ in ()).throw(colab_api.Invalid("bad code")))
    live = LiveServer(tmp_path, colab_cmd=[sys.executable, str(Path(__file__).parent / "fake_colab.py"), str(state)],
                      colab_poll=0.3)
    try:
        c = httpx.Client(base_url=live.url, timeout=60)
        c.post("/api/v1/auth/register", json={"email": EMAIL, "password": PASSWORD}).raise_for_status()
        c.headers["X-SmartLab"] = "1"
        x = c.post("/api/v1/runtimes", json={"name": "Colab", "kind": "colab",
                                             "config": {"mode": "api", "accelerator": "gpu-t4"}}).json()
        rt = x["runtime"]
        assert "worker_token" not in rt and rt["state"] == "needs key" and rt["interactive"] is False
        assert "gpu-t4" in c.get("/api/v1/runtimes").json()["colab_accelerators"]

        # Google's sign-in page: the CLI's public client, the copy-paste landing page, only the scopes needed
        if importlib.util.find_spec("colab_cli") and importlib.util.find_spec("google_auth_oauthlib"):
            url = c.post(f"/api/v1/runtimes/{rt['id']}/google/start").json()["url"]
            q = parse_qs(urlparse(url).query)
            assert urlparse(url).hostname == "accounts.google.com"
            assert q["redirect_uri"] == [colab_api.REDIRECT] and q["token_usage"] == ["remote"]
            assert set(q["scope"][0].split()) == set(colab_api.SCOPES) and q["access_type"] == ["offline"]

        assert c.post(f"/api/v1/runtimes/{rt['id']}/google/finish", json={"code": "nope"}).status_code == 400
        rt = c.post(f"/api/v1/runtimes/{rt['id']}/google/finish", json={"code": "4/good-code"}).json()["runtime"]
        assert rt["state"] == "ready" and rt["config"]["account"] == "tester@example.com"
        assert rt["config"]["google"] is None and rt["config"]["google_hint"] == "signed in"   # never sent back
        assert c.post(f"/api/v1/runtimes/{rt['id']}/test").json() == {"ok": True, "account": "tester@example.com",
                                                                      "sessions": 0}
        # no new worker token for it
        assert c.post(f"/api/v1/runtimes/{rt['id']}/token").status_code == 400

        proj = c.get("/api/v1/notebooks").json()["notebooks"][0]["project"]["id"]
        nb = c.post("/api/v1/notebooks", json={"project": proj, "name": "Colab check", "script": SCRIPT}).json()["notebook"]
        # cells one at a time aren't possible on it
        assert c.post(f"/api/v1/notebooks/{nb['id']}/exec", json={"runtime": rt["id"], "code": "1"}).status_code == 400

        run = c.post(f"/api/v1/notebooks/{nb['id']}/runs", json={"runtime": rt["id"], "params": {"epochs": 3}}).json()["run"]
        run = _wait(c, run["id"])
        assert run["status"] == "succeeded", run
        assert run["external"]["session"] == f"smartlab-{run['id']}" and run["external"]["accelerator"] == "gpu-t4"
        assert abs(run["summary"]["loss"] - 1 / 3) < 1e-9
        assert [a["path"] for a in run["artifacts"]] == ["result.txt"]
        execs = c.get(f"/api/v1/runs/{run['id']}/execs").json()["execs"]
        assert any("42" in "".join(o.get("text", "")) for e in execs for o in e["outputs"])
        assert "cell 3/3 done" in c.get(f"/api/v1/runs/{run['id']}/log").text

        def calls() -> list[dict]:
            return [json.loads(ln) for ln in (state / "calls.jsonl").read_text().splitlines()]

        end = time.time() + 30
        while not any(cl["cmd"] == "stop" for cl in calls()) and time.time() < end:   # released just after it ends
            time.sleep(0.2)
        new = next(cl for cl in calls() if cl["cmd"] == "new")
        assert new["args"] == ["-s", f"smartlab-{run['id']}", "--gpu", "t4"]
        assert Path(new["home"]) == tmp_path / "data" / "colab" / str(rt["id"])
        assert any(cl["cmd"] == "stop" for cl in calls())                     # the Colab machine is released
        assert not list((tmp_path / "data" / "colab" / str(rt["id"])).glob("adc-*"))   # no credentials left behind

        # a GPU the account can't have: the run fails with Colab's own words
        bad = c.post(f"/api/v1/notebooks/{nb['id']}/runs", json={"runtime": rt["id"],
                                                                 "options": {"accelerator": "gpu-h100"}}).json()["run"]
        bad = _wait(c, bad["id"])
        assert bad["status"] == "failed" and "rejected accelerator" in bad["error"]
        assert colab_api._clean_error("[colab] Upload failed: 500 for url: https://x.colab.dev/api/contents/a?authuser=0"
                                      "&colab-runtime-proxy-token=eyJsecret") == "Upload failed: 500 for url: https://x.colab.dev/api/contents/a"
        assert c.post(f"/api/v1/notebooks/{nb['id']}/runs", json={"runtime": rt["id"],
                                                                 "options": {"accelerator": "warp-9"}}).status_code == 400

        rt = c.post(f"/api/v1/runtimes/{rt['id']}/google/forget").json()["runtime"]
        assert rt["state"] == "needs key"
    finally:
        live.stop()
