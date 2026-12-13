from __future__ import annotations

import socket
import threading
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from smartlab_server.app import create_app
from smartlab_server.config import Settings

EMAIL, PASSWORD = "owner@example.com", "correct-horse-battery"


def settings(tmp: Path, **kw) -> Settings:
    return Settings(data=tmp / "data", store=tmp / "store", ai=False, **kw)


@pytest.fixture()
def app(tmp_path):
    return create_app(settings(tmp_path, run_background=False))


@pytest.fixture()
def client(app):
    with TestClient(app) as c:
        r = c.post("/api/v1/auth/register", json={"email": EMAIL, "password": PASSWORD})
        assert r.status_code == 200, r.text
        c.headers["X-SmartLab"] = "1"
        yield c


def free_port() -> int:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


class LiveServer:
    def __init__(self, tmp: Path, **kw):
        import uvicorn

        self.port = free_port()
        self.app = create_app(settings(tmp, port=self.port, **kw))
        self.server = uvicorn.Server(uvicorn.Config(self.app, host="127.0.0.1", port=self.port, log_level="warning"))
        self.thread = threading.Thread(target=self.server.run, daemon=True)
        self.thread.start()
        for _ in range(100):
            if self.server.started:
                break
            time.sleep(0.05)
        self.url = f"http://127.0.0.1:{self.port}"

    def stop(self) -> None:
        self.server.should_exit = True
        self.thread.join(10)


@pytest.fixture()
def live(tmp_path):
    s = LiveServer(tmp_path)
    yield s
    s.stop()
