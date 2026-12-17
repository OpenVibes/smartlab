"""Settings from environment variables. Generic defaults; personal values live only in the server's .env."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path


def _on(name: str, default: str) -> bool:
    return os.environ.get(name, default).strip().lower() in ("1", "on", "true", "yes")


@dataclass
class Settings:
    data: Path = Path("/data")                      # SQLite, secret.key, SSH key
    store: Path = Path("/data/store")               # notebooks, runs, outputs, models (browsable)
    bind: str = "0.0.0.0"
    port: int = 8900
    registration: str = "closed"
    session_days: int = 30
    public_url: str = ""                            # how workers reach this server; default: the browser's origin
    ai: bool = True
    ollama: str = "http://127.0.0.1:11434"
    model: str = "qwen2.5:7b"
    kaggle_cmd: list[str] = field(default_factory=list)   # override for tests: a fake bridge command
    kaggle_poll: float = 30.0
    colab_cmd: list[str] = field(default_factory=list)    # override for tests: a fake Colab CLI
    colab_poll: float = 60.0
    max_upload_gb: float = 50.0
    demo: bool = False
    run_background: bool = True

    @classmethod
    def from_env(cls) -> "Settings":
        data = Path(os.environ.get("SMARTLAB_DATA", "/data"))
        return cls(
            data=data,
            store=Path(os.environ.get("SMARTLAB_STORE") or data / "store"),
            bind=os.environ.get("SMARTLAB_BIND", "0.0.0.0"),
            port=int(os.environ.get("SMARTLAB_PORT", "8900")),
            registration=os.environ.get("SMARTLAB_REGISTRATION", "closed").strip().lower(),
            session_days=int(os.environ.get("SMARTLAB_SESSION_DAYS", "30")),
            public_url=os.environ.get("SMARTLAB_PUBLIC_URL", "").rstrip("/"),
            ai=_on("SMARTLAB_AI", "on"),
            ollama=os.environ.get("SMARTLAB_OLLAMA", "http://127.0.0.1:11434").rstrip("/"),
            model=os.environ.get("SMARTLAB_MODEL", "qwen2.5:7b"),
            kaggle_cmd=os.environ.get("SMARTLAB_KAGGLE_CMD", "").split() or [],
            kaggle_poll=float(os.environ.get("SMARTLAB_KAGGLE_POLL", "30")),
            colab_cmd=os.environ.get("SMARTLAB_COLAB_CMD", "").split() or [],
            colab_poll=float(os.environ.get("SMARTLAB_COLAB_POLL", "60")),
            max_upload_gb=float(os.environ.get("SMARTLAB_MAX_UPLOAD_GB", "50")),
            demo=_on("SMARTLAB_DEMO", "off"),
        )
