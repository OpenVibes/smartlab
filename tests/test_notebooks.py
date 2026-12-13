from __future__ import annotations

import json


def test_first_account_gets_a_welcome_project(client):
    projects = client.get("/api/v1/projects").json()["projects"]
    assert [p["slug"] for p in projects] == ["getting-started"]
    nbs = client.get("/api/v1/notebooks").json()["notebooks"]
    assert nbs[0]["name"] == "Welcome to Smart Lab"
    doc = client.get(f"/api/v1/notebooks/{nbs[0]['id']}").json()["doc"]
    assert any("parameters" in (c["metadata"].get("tags") or []) for c in doc["cells"])


def test_registration_closes_after_owner(client):
    r = client.post("/api/v1/auth/register", json={"email": "x@example.com", "password": "another-password"})
    assert r.status_code == 403


def test_save_keeps_outputs_and_detects_conflicts(client, app):
    p = client.post("/api/v1/projects", json={"name": "Exp"}).json()["project"]
    n = client.post("/api/v1/notebooks", json={"project": p["slug"], "name": "a",
                                               "cells": [{"cell_type": "code", "source": "1+1"}]}).json()["notebook"]
    doc = client.get(f"/api/v1/notebooks/{n['id']}").json()["doc"]
    cid = doc["cells"][0]["id"]
    # a runtime writes outputs into the file
    app.state.lab.set_cell_outputs(n["id"], cid, [{"output_type": "stream", "name": "stdout", "text": "2\n"}], 1)
    # the editor saves sources only: outputs survive, revision goes up
    r = client.put(f"/api/v1/notebooks/{n['id']}", json={"rev": 1, "cells": [{"id": cid, "cell_type": "code", "source": "1+2"}]})
    assert r.json() == {"rev": 2, "changed": True}
    doc = client.get(f"/api/v1/notebooks/{n['id']}").json()["doc"]
    assert doc["cells"][0]["outputs"][0]["text"] == "2\n" and doc["cells"][0]["source"] == "1+2"
    # a stale editor is refused
    r = client.put(f"/api/v1/notebooks/{n['id']}", json={"rev": 1, "cells": []})
    assert r.status_code == 409
    # explicit outputs (clear) are taken
    client.put(f"/api/v1/notebooks/{n['id']}", json={"rev": 2, "cells": [{"id": cid, "cell_type": "code", "source": "1+2", "outputs": []}]})
    assert client.get(f"/api/v1/notebooks/{n['id']}").json()["doc"]["cells"][0]["outputs"] == []
    # file on disk is a real notebook
    f = app.state.settings.store / "projects" / "exp" / "notebooks" / "a.ipynb"
    disk = json.loads(f.read_text())
    assert disk["nbformat"] == 4 and disk["cells"][0]["source"] == ["1+2"]


def test_checkpoints_and_undo(client, app):
    nb = client.get("/api/v1/notebooks").json()["notebooks"][0]
    doc = client.get(f"/api/v1/notebooks/{nb['id']}").json()["doc"]
    cells = doc["cells"][:2]
    client.put(f"/api/v1/notebooks/{nb['id']}", json={"rev": nb["rev"], "cells": cells})
    acts = client.get("/api/v1/activity").json()["activity"]
    edit = next(a for a in acts if a["action"] == "notebook.edit")
    assert edit["can_undo"]
    client.post(f"/api/v1/activity/{edit['id']}/undo")
    doc2 = client.get(f"/api/v1/notebooks/{nb['id']}").json()["doc"]
    assert len(doc2["cells"]) == len(doc["cells"])
    assert len(client.get(f"/api/v1/notebooks/{nb['id']}/checkpoints").json()["checkpoints"]) == 3


def test_import_script_and_ipynb(client):
    files = {"file": ("train.py", b"# %% [markdown]\n# # Title\n# %% tags=['parameters']\nlr = 1\n# %%\nprint(lr)\n", "text/x-python")}
    n = client.post("/api/v1/notebooks/import", data={"project": "getting-started"}, files=files).json()["notebook"]
    doc = client.get(f"/api/v1/notebooks/{n['id']}").json()["doc"]
    assert [c["cell_type"] for c in doc["cells"]] == ["markdown", "code", "code"]
    assert doc["cells"][1]["metadata"]["tags"] == ["parameters"]
    bad = client.post("/api/v1/notebooks/import", data={"project": "getting-started"},
                      files={"file": ("x.ipynb", b"not json", "application/json")})
    assert bad.status_code == 400


def test_edit_cells_ops(app, client):
    lab = app.state.lab
    from smartlab_server.lab import Actor

    nb = lab.create_nb("getting-started", "ops", {"cells": [{"cell_type": "code", "source": "a=1"}]}, Actor("t", "mcp"))
    first = lab.read_nb(nb["id"])[1]["cells"][0]["id"]
    res = lab.edit_cells(nb["id"], [{"op": "insert", "after": first, "source": "b=2"},
                                    {"op": "replace", "cell_id": first, "source": "a=10"},
                                    {"op": "insert", "index": 0, "cell_type": "markdown", "source": "# hi"}], Actor("t", "mcp"))
    srcs = [c["source"] for c in res["cells"]]
    assert srcs == ["# hi", "a=10", "b=2"]


def test_path_safety():
    import pytest

    from smartlab_server.db import Invalid
    from smartlab_server.lab import safe_rel

    for bad in ("../x", "/etc/passwd", "a/../../b", "", "a\x00b"):
        with pytest.raises(Invalid):
            safe_rel(bad)
    assert safe_rel("./a//b/c.txt") == "a/b/c.txt"


def test_guard_rules(app, client):
    from fastapi.testclient import TestClient

    anon = TestClient(app)
    if True:
        assert anon.get("/api/v1/projects").status_code == 401
        assert anon.get("/api/v1/health").json()["app"] == "smartlab"
    # cookie writes need the CSRF header
    del client.headers["X-SmartLab"]
    assert client.post("/api/v1/projects", json={"name": "x"}).status_code == 403
    client.headers["X-SmartLab"] = "1"
    key = client.post("/api/v1/keys", json={"name": "reader", "scope": "read"}).json()["token"]
    k = TestClient(app)
    if True:
        k.headers["Authorization"] = f"Bearer {key}"
        assert k.get("/api/v1/projects").status_code == 200
        assert k.post("/api/v1/projects", json={"name": "x"}).status_code == 403
    # worker endpoints want a worker token
    w = TestClient(app)
    if True:
        assert w.post("/api/v1/worker/hello", json={}).status_code == 401
        w.headers["Authorization"] = f"Bearer {key}"
        assert w.post("/api/v1/worker/events", json={"events": []}).status_code == 401
