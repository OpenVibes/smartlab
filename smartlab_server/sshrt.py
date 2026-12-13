"""SSH runtimes: a GPU box you rent (or any Linux machine you can SSH into).

Smart Lab has its own SSH key (Runtimes → SSH shows the public half; add it to the box's
~/.ssh/authorized_keys). To connect it runs, from the server:

    ssh -R 127.0.0.1:<port>:127.0.0.1:<smart lab port> user@box  'python3 ~/.smartlab/worker.py --server http://127.0.0.1:<port> …'

so the worker on the box reaches Smart Lab through the SSH connection itself. The box never needs a route to
your network, and Smart Lab stays private. If the connection drops it is retried with backoff.
"""

from __future__ import annotations

import random
import shlex
import subprocess
import threading
import time
from pathlib import Path
from typing import Any

from .db import Invalid


class SSHManager:
    def __init__(self, hub, data: Path, port: int, worker_source):  # type: ignore[no-untyped-def]
        self.hub, self.port, self.worker_source = hub, port, worker_source
        self.dir = data / "ssh"
        self.dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.key = self.dir / "id_ed25519"
        self.known = self.dir / "known_hosts"
        self.procs: dict[int, subprocess.Popen] = {}
        self.want: set[int] = set()
        self.states: dict[int, str] = {}
        self.errors: dict[int, str] = {}
        self.lock = threading.Lock()

    def public_key(self) -> str:
        if not self.key.exists():
            subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-C", "smartlab", "-f", str(self.key)],
                           check=True, capture_output=True)
        return (self.key.with_suffix(".pub")).read_text().strip()

    def state(self, rid: int) -> str | None:
        st = self.states.get(rid)
        if st == "failed" and self.errors.get(rid):
            return "failed"
        return st

    def error(self, rid: int) -> str:
        return self.errors.get(rid, "")

    def base(self, cfg: dict[str, Any]) -> list[str]:
        self.public_key()
        target = f"{cfg['user']}@{cfg['host']}" if cfg.get("user") else cfg["host"]
        return ["ssh", "-i", str(self.key), "-p", str(int(cfg.get("port") or 22)),
                "-o", "BatchMode=yes", "-o", "IdentitiesOnly=yes", "-o", "StrictHostKeyChecking=accept-new",
                "-o", f"UserKnownHostsFile={self.known}", "-o", "ServerAliveInterval=15",
                "-o", "ServerAliveCountMax=4", "-o", "ConnectTimeout=15", "--", target]

    def test(self, runtime: dict[str, Any]) -> dict[str, Any]:
        cfg = self.hub.config(runtime, secrets_=True)
        py = cfg.get("python") or "python3"
        cmd = self.base(cfg)[:-2] + ["--", self.base(cfg)[-1],
                                     f"{shlex.quote(py)} -c 'import sys,platform;print(sys.version.split()[0], platform.node())';"
                                     " nvidia-smi --query-gpu=name,memory.total --format=csv,noheader 2>/dev/null | head -4"]
        try:
            p = subprocess.run(cmd, capture_output=True, text=True, timeout=40)
        except subprocess.TimeoutExpired as e:
            raise Invalid("The SSH connection timed out.") from e
        if p.returncode != 0:
            msg = (p.stderr or p.stdout).strip().splitlines()[-1:] or ["?"]
            if "Permission denied" in p.stderr:
                msg = ["Permission denied: add Smart Lab's public key to ~/.ssh/authorized_keys on the box."]
            raise Invalid(f"SSH failed: {msg[0][:300]}")
        lines = p.stdout.strip().splitlines()
        return {"ok": True, "python": lines[0] if lines else "", "gpus": lines[1:]}

    def start(self, runtime: dict[str, Any]) -> None:
        rid = runtime["id"]
        with self.lock:
            self.want.add(rid)
            if rid in self.procs and self.procs[rid].poll() is None:
                return
            if self.states.get(rid) in ("connecting",):
                return
            self.states[rid] = "connecting"
        threading.Thread(target=self._keep, args=(rid,), daemon=True).start()

    def stop(self, rid: int) -> None:
        with self.lock:
            self.want.discard(rid)
            p = self.procs.pop(rid, None)
            self.states[rid] = "offline"
        if p and p.poll() is None:
            p.terminate()
            try:
                p.wait(5)
            except subprocess.TimeoutExpired:
                p.kill()

    def _keep(self, rid: int) -> None:
        backoff = 3.0
        while rid in self.want:
            try:
                runtime = self.hub.row(rid)
            except Exception:  # noqa: BLE001
                self.want.discard(rid)
                break
            cfg = self.hub.config(runtime, secrets_=True)
            token = self.hub.issue_token(rid)          # a fresh token for each connection
            rport = random.randint(20000, 60000)
            py = cfg.get("python") or "python3"
            workdir = cfg.get("workdir") or "~/.smartlab/work"
            workdir = ("~/" + shlex.quote(workdir[2:])) if workdir.startswith("~/") else shlex.quote(workdir)
            setup = cfg.get("setup") or ""
            remote = (
                "mkdir -p ~/.smartlab && cat > ~/.smartlab/worker.py && "
                + (f"{setup} && " if setup else "")
                + f"exec {shlex.quote(py)} ~/.smartlab/worker.py --server http://127.0.0.1:{rport}"
                f" --token {shlex.quote(token)} --python {shlex.quote(py)} --workdir {workdir}"
                f" --label {shlex.quote(runtime['name'])}"
            )
            cmd = self.base(cfg)
            cmd = cmd[:-2] + ["-o", "ExitOnForwardFailure=yes", "-R", f"127.0.0.1:{rport}:127.0.0.1:{self.port}",
                              "--", cmd[-1], remote]
            self.states[rid] = "connecting"
            started = time.time()
            try:
                p = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                                     text=True)
                with self.lock:
                    self.procs[rid] = p
                assert p.stdin is not None
                p.stdin.write(self.worker_source())
                p.stdin.close()
                tail: list[str] = []
                assert p.stderr is not None
                for line in p.stderr:
                    line = line.rstrip()
                    if line:
                        tail = (tail + [line])[-20:]
                        self.hub.L(rid).log.append(line[:300])
                        if "Connected to Smart Lab" in line:
                            self.states[rid] = "ready"
                            self.errors.pop(rid, None)
                            backoff = 3.0
                p.wait()
                if rid in self.want:
                    err = next((x for x in reversed(tail) if "Permission denied" in x or "refused" in x
                                or "not resolve" in x or "timed out" in x or "Error" in x), tail[-1] if tail else "")
                    self.errors[rid] = err[:300]
            except Exception as e:  # noqa: BLE001
                self.errors[rid] = str(e)[:300]
            if rid not in self.want:
                break
            self.states[rid] = "failed" if time.time() - started < 20 else "reconnecting"
            self.hub.lab.emit("runtimes")
            time.sleep(backoff)
            backoff = min(backoff * 2, 120)
        self.states[rid] = "offline"

