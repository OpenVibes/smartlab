from __future__ import annotations

import pytest

from smartlab_server.mcp_tools import Caller, Tools


@pytest.fixture()
def tools(app, client):
    user = app.state.auth.find_user("owner@example.com")
    raw, tok = app.state.auth.issue(user["id"], "key", "claude-code", "full")
    raw2, ro = app.state.auth.issue(user["id"], "key", "reader", "read")
    return Tools(app), Caller(user, tok), Caller(user, ro)


def test_agent_writes_a_notebook_and_reads_it(tools, app):
    t, full, ro = tools
    res = t.create_notebook(full, "Agent research", "probe", script="# %%\nimport math\n# %%\nprint(math.pi)\n")
    assert res["ref"] == "agent-research/probe" and len(res["cells"]) == 2
    ed = t.edit_notebook(full, "agent-research/probe", [{"op": "insert", "index": 0, "cell_type": "markdown", "source": "# Probe"}])
    assert ed["cells"][0]["type"] == "markdown"
    nb = t.get_notebook(ro, "agent-research/probe")
    assert [c["type"] for c in nb["cells"]] == ["markdown", "code", "code"]
    ov = t.lab_overview(ro)
    assert {p["slug"] for p in ov["projects"]} >= {"agent-research", "getting-started"}
    acts = t.recent_activity(ro)["activity"]
    assert acts[0]["who"] == "claude-code" and acts[0]["via"] == "mcp"
    with pytest.raises(Exception):
        t.create_project(ro, "nope")


def test_run_on_offline_runtime_explains(tools, app):
    t, full, _ = tools
    app.state.hub.create("Laptop", "machine", {}, full.actor)
    from smartlab_server.db import Unavailable

    with pytest.raises(Unavailable, match="offline"):
        t.run_notebook(full, "getting-started/welcome-to-smart-lab", "Laptop")


def test_mcp_endpoint_needs_key(app):
    from fastapi.testclient import TestClient

    with TestClient(app) as c:
        assert c.post("/mcp", json={}).status_code == 401
