"""The admin CLI: add-runtime makes a machine runtime whose token the worker API accepts."""

from smartlab_server import cli


def test_add_runtime_prints_a_working_token(app, client, capsys, monkeypatch):
    monkeypatch.setenv("SMARTLAB_DATA", str(app.state.settings.data))
    assert cli.main(["add-runtime", "--name", "This server"]) == 0
    tok = capsys.readouterr().out.strip()
    assert tok.startswith("slw_")
    r = client.post("/api/v1/worker/hello", json={"hostname": "box", "python": "3.13"},
                    headers={"Authorization": f"Bearer {tok}"})
    assert r.status_code == 200, r.text
    # running it again rotates the token of the same runtime
    assert cli.main(["add-runtime", "--name", "This server"]) == 0
    tok2 = capsys.readouterr().out.strip()
    assert tok2 != tok
    assert client.post("/api/v1/worker/hello", json={}, headers={"Authorization": f"Bearer {tok}"}).status_code == 401
