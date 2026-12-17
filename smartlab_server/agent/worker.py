#!/usr/bin/env python3
"""smartlab-worker: lets Smart Lab run notebooks on this machine.

    python3 smartlab-worker.py --server http://<server>:8900 --token slw_…  [--python /path/to/python] [--save]

It connects out to Smart Lab (long polling over plain HTTP; nothing listens here), starts Jupyter kernels
with the Python you choose (your ML environment), runs the cells it is sent, streams outputs back and
uploads what each run writes to its outputs folder. `--save` remembers the server and token in
~/.config/smartlab/worker.json so next time `python3 smartlab-worker.py` is enough.

Needs: Python 3.9+, `jupyter_client` for itself (installed into ~/.smartlab/venv when missing) and
`ipykernel` in the kernel's Python (installed there when missing, unless --no-install).
"""

from __future__ import annotations

import argparse
import base64
import json
import os
import platform
import queue
import re
import shutil
import socket
import subprocess
import sys
import threading
import time
import traceback
import urllib.error
import urllib.parse
import urllib.request

VERSION = "0.1.0"
HELPER_B64 = "__SMARTLAB_HELPER_B64__"
CONFIG = os.path.expanduser("~/.config/smartlab/worker.json")
HOME = os.path.expanduser("~/.smartlab")
STOP = threading.Event()


def say(msg: str) -> None:
    sys.stderr.write(time.strftime("%H:%M:%S ") + msg + "\n")
    sys.stderr.flush()


# ----------------------------------------------------------------------------- setup

def ensure_jupyter_client(no_install: bool) -> None:
    try:
        import jupyter_client  # noqa: F401
        return
    except ImportError:
        pass
    if os.environ.get("SMARTLAB_WORKER_REEXEC"):
        raise SystemExit("jupyter_client is still missing after installing it.")
    if no_install:
        raise SystemExit("This Python has no jupyter_client: pip install jupyter_client ipykernel")
    venv = os.path.join(HOME, "venv")
    py = os.path.join(venv, "bin", "python")
    if not os.path.exists(py):
        say("Setting up ~/.smartlab/venv for the worker (one time)…")
        subprocess.check_call([sys.executable, "-m", "venv", venv])
    subprocess.check_call([py, "-m", "pip", "install", "-q", "--disable-pip-version-check",
                           "jupyter_client>=7", "ipykernel>=6"])
    os.environ["SMARTLAB_WORKER_REEXEC"] = "1"
    os.execv(py, [py, os.path.abspath(__file__)] + sys.argv[1:])


def ensure_ipykernel(python: str, no_install: bool) -> None:
    ok = subprocess.call([python, "-c", "import ipykernel"], stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL) == 0
    if ok:
        return
    if no_install:
        raise SystemExit(f"{python} has no ipykernel: install it there (pip install ipykernel)")
    say(f"Installing ipykernel into {python}…")
    for cmd in ([python, "-m", "pip", "install", "-q", "ipykernel"],
                ["uv", "pip", "install", "--python", python, "-q", "ipykernel"]):
        try:
            if subprocess.call(cmd) == 0:
                return
        except FileNotFoundError:
            continue
    raise SystemExit(f"Couldn't install ipykernel into {python}.")


def helper_dir() -> str:
    d = os.path.join(HOME, "lib")
    os.makedirs(d, exist_ok=True)
    src = base64.b64decode(HELPER_B64).decode() if not HELPER_B64.startswith("__") else ""
    if not src:  # running from a source checkout
        here = os.path.join(os.path.dirname(os.path.abspath(__file__)), "smartlab.py")
        src = open(here).read() if os.path.exists(here) else ""
    with open(os.path.join(d, "smartlab.py"), "w") as f:
        f.write(src)
    return d


# ----------------------------------------------------------------------------- machine facts

def run_out(cmd: list, timeout: float = 5) -> str:
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout).stdout
    except Exception:  # noqa: BLE001
        return ""


def gpus() -> list:
    out = run_out(["nvidia-smi", "--query-gpu=name,memory.total,driver_version", "--format=csv,noheader,nounits"])
    res = []
    for ln in out.strip().splitlines():
        p = [x.strip() for x in ln.split(",")]
        if len(p) >= 2:
            res.append({"name": p[0], "mem_mb": float(p[1] or 0), "driver": p[2] if len(p) > 2 else ""})
    if not res and platform.system() == "Darwin":
        chip = run_out(["sysctl", "-n", "machdep.cpu.brand_string"]).strip()
        if "Apple" in chip:
            res.append({"name": chip + " GPU (MPS)", "mem_mb": 0, "driver": "metal"})
    return res


def ram_total() -> float:
    try:
        if platform.system() == "Darwin":
            return int(run_out(["sysctl", "-n", "hw.memsize"]).strip() or 0) / 2**30
        with open("/proc/meminfo") as f:
            for ln in f:
                if ln.startswith("MemTotal"):
                    return int(ln.split()[1]) / 2**20
    except Exception:  # noqa: BLE001
        pass
    return 0.0


def mac_ram_used() -> float:
    """GB in use on macOS, counted like Activity Monitor's "Memory Used": app memory + wired + compressed."""
    out = run_out(["vm_stat"])
    m = re.search(r"page size of (\d+) bytes", out)
    pages = {k.strip().strip('"'): int(v.strip().rstrip(".")) for k, v in re.findall(r"^([^:\n]+):\s+(\d+)\.?$", out, re.M)}
    if not m or not pages:
        return 0.0
    app = pages.get("Anonymous pages", pages.get("Pages active", 0)) - pages.get("Pages purgeable", 0)
    used = max(app, 0) + pages.get("Pages wired down", 0) + pages.get("Pages occupied by compressor", 0)
    return used * int(m.group(1)) / 2**30


def stats() -> dict:
    s: dict = {}
    out = run_out(["nvidia-smi", "--query-gpu=utilization.gpu,memory.used,memory.total,temperature.gpu",
                   "--format=csv,noheader,nounits"])
    if out.strip():
        p = [x.strip() for x in out.strip().splitlines()[0].split(",")]
        try:
            s.update(gpu_util=float(p[0]), gpu_mem_used=float(p[1]), gpu_mem_total=float(p[2]), gpu_temp=float(p[3]))
        except (ValueError, IndexError):
            pass
    try:
        s["load"] = round(os.getloadavg()[0], 2)
        s["cpu"] = round(100 * os.getloadavg()[0] / (os.cpu_count() or 1), 1)
    except OSError:
        pass
    try:
        with open("/proc/meminfo") as f:
            mi = {ln.split(":")[0]: int(ln.split()[1]) for ln in f}
        s["ram_total"] = round(mi["MemTotal"] / 2**20, 1)
        s["ram_used"] = round((mi["MemTotal"] - mi.get("MemAvailable", 0)) / 2**20, 1)
    except Exception:  # noqa: BLE001
        s["ram_total"] = round(ram_total(), 1)
        if platform.system() == "Darwin":
            s["ram_used"] = round(min(mac_ram_used(), s["ram_total"] or 1e9), 1)
    try:
        s["disk_free"] = round(shutil.disk_usage(HOME).free / 2**30, 1)
    except OSError:
        pass
    return s


def facts(kernel_python: str, label: str) -> dict:
    pkgs = run_out([kernel_python, "-c",
                    "import importlib.metadata as m,json;n=['torch','tensorflow','jax','transformers','scikit-learn','numpy','pandas','xgboost','lightgbm'];"
                    "print(json.dumps({k:m.version(k) for k in n if __import__('importlib.util').util.find_spec(k.replace('scikit-learn','sklearn'))}))"],
                   timeout=20)
    cuda = run_out([kernel_python, "-c", "import torch;print(torch.cuda.is_available() and torch.version.cuda or '')"],
                   timeout=30).strip()
    try:
        packages = json.loads(pkgs.strip().splitlines()[-1]) if pkgs.strip() else {}
    except ValueError:
        packages = {}
    return {"hostname": socket.gethostname() if not label else label, "label": label,
            "platform": f"{platform.system()} {platform.release()} {platform.machine()}",
            "python": platform.python_version(), "kernel_python": run_out([kernel_python, "--version"]).strip(),
            "gpus": gpus(), "cpu": os.cpu_count(), "ram_gb": round(ram_total(), 1), "worker": VERSION,
            "packages": packages, "cuda": cuda}


# ----------------------------------------------------------------------------- server API

class Api:
    def __init__(self, server: str, token: str):
        self.server = server.rstrip("/")
        self.token = token

    def call(self, method: str, path: str, body=None, timeout: float = 30, data=None, length=None):
        headers = {"Authorization": f"Bearer {self.token}", "User-Agent": f"smartlab-worker/{VERSION}"}
        if body is not None:
            data = json.dumps(body).encode()
            headers["Content-Type"] = "application/json"
        if length is not None:
            headers["Content-Length"] = str(length)
            headers["Content-Type"] = "application/octet-stream"
        req = urllib.request.Request(self.server + path, data=data, method=method, headers=headers)
        with urllib.request.urlopen(req, timeout=timeout) as r:
            raw = r.read()
            return json.loads(raw) if raw else None


class Events:
    """Batches events to the server; keeps them through short outages."""

    def __init__(self, api: Api):
        self.api = api
        self.q: queue.Queue = queue.Queue()
        threading.Thread(target=self.loop, daemon=True).start()

    def put(self, e: dict) -> None:
        self.q.put(e)

    def loop(self) -> None:
        pending: list = []
        while not STOP.is_set():
            try:
                pending.append(self.q.get(timeout=0.5))
                time.sleep(0.12)
                while len(pending) < 500:
                    pending.append(self.q.get_nowait())
            except queue.Empty:
                pass
            if not pending:
                continue
            try:
                self.api.call("POST", "/api/v1/worker/events", {"events": pending}, timeout=30)
                pending = []
            except Exception as e:  # noqa: BLE001
                if len(pending) > 20000:
                    pending = pending[-10000:]
                say(f"events: {e}; retrying")
                time.sleep(2)

    def flush(self, timeout: float = 30) -> None:
        end = time.time() + timeout
        while not self.q.empty() and time.time() < end:
            time.sleep(0.1)
        time.sleep(0.4)


# ----------------------------------------------------------------------------- outputs sync

class Sync:
    """Uploads new or changed files under a run's outputs folder."""

    def __init__(self, api: Api, run: int, out: str):
        self.api, self.run, self.out = api, run, out
        self.sent: dict = {}
        self.seen: dict = {}
        self.lock = threading.Lock()

    def scan(self, final: bool = False) -> None:
        with self.lock:
            files = []
            for root, dirs, names in os.walk(self.out):
                dirs[:] = [d for d in dirs if d not in ("__pycache__", ".ipynb_checkpoints")]
                for n in names:
                    p = os.path.join(root, n)
                    rel = os.path.relpath(p, self.out).replace(os.sep, "/")
                    try:
                        st = os.stat(p)
                    except OSError:
                        continue
                    files.append((rel, p, (st.st_size, st.st_mtime)))
            # model files before the manifest that points at them, metadata last
            files.sort(key=lambda f: (f[0].startswith(".smartlab/"), f[0]))
            waiting = False
            for rel, p, sig in files:
                if self.sent.get(rel) == sig:
                    continue
                stable = self.seen.get(rel) == sig
                self.seen[rel] = sig
                if not (final or stable or rel.startswith(".smartlab/")):
                    waiting = True
                    continue        # still being written; next scan
                if rel == ".smartlab/models.jsonl" and waiting:
                    continue        # a model's files aren't all up yet; send the manifest after them
                try:
                    with open(p, "rb") as f:
                        self.api.call("PUT", f"/api/v1/worker/files?run={self.run}&path={urllib.parse.quote(rel)}",
                                      data=f, length=sig[0], timeout=3600)
                    self.sent[rel] = sig
                except Exception as e:  # noqa: BLE001
                    waiting = True
                    say(f"upload {rel}: {e}")


# ----------------------------------------------------------------------------- kernels

ID_SAFE = re.compile(r"[^A-Za-z0-9._/-]")


class KSession:
    def __init__(self, w: "Worker", sid: str, run: int, env: dict, rel: str):
        self.w, self.sid, self.run = w, sid, run
        rel = "/".join(x for x in ID_SAFE.sub("-", rel or f"run-{run}").split("/") if x not in ("", ".", ".."))
        self.dir = os.path.join(w.root, rel)
        self.out = os.path.join(self.dir, "outputs")
        os.makedirs(self.out, exist_ok=True)
        self.env = dict(env)
        self.q: queue.Queue = queue.Queue()
        self.km = None
        self.kc = None
        self.busy = False
        self.gen = 0
        self.cancelled = False
        self.sync = Sync(w.api, run, self.out)
        self.alive = True
        threading.Thread(target=self.loop, daemon=True).start()
        threading.Thread(target=self.sync_loop, daemon=True).start()

    def ev(self, **e) -> None:
        self.w.events.put(e)

    # --- kernel lifecycle

    def start_kernel(self) -> None:
        from jupyter_client import KernelManager  # noqa: PLC0415
        from jupyter_client.kernelspec import KernelSpec  # noqa: PLC0415

        self.ev(t="session", session=self.sid, state="starting")
        env = dict(os.environ)
        env.pop("SMARTLAB_WORKER_REEXEC", None)
        env.update({k: str(v) for k, v in self.env.items()})
        env["SMARTLAB_OUT"] = self.out
        env["PYTHONPATH"] = self.w.helper + (os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else "")
        env.setdefault("MPLBACKEND", "module://matplotlib_inline.backend_inline")
        env["PYTHONUNBUFFERED"] = "1"
        km = KernelManager()
        km._kernel_spec = KernelSpec(argv=[self.w.python, "-m", "ipykernel_launcher", "-f", "{connection_file}"],
                                     display_name="Python", language="python", env={})
        km.start_kernel(env=env, cwd=self.dir)
        kc = km.client()
        kc.start_channels()
        kc.wait_for_ready(timeout=120)
        self.km, self.kc = km, kc
        self.ev(t="session", session=self.sid, state="idle")

    def kernel_ok(self) -> bool:
        try:
            return bool(self.km and self.km.is_alive())
        except Exception:  # noqa: BLE001
            return False

    def stop(self) -> None:
        self.alive = False
        try:
            if self.kc:
                self.kc.stop_channels()
            if self.km:
                self.km.shutdown_kernel(now=True)
        except Exception:  # noqa: BLE001
            pass
        try:
            self.sync.scan(final=True)
        except Exception:  # noqa: BLE001
            pass

    # --- command loop

    def loop(self) -> None:
        while self.alive:
            try:
                cmd = self.q.get(timeout=1)
            except queue.Empty:
                continue
            try:
                self.handle(cmd)
            except Exception as e:  # noqa: BLE001
                say(f"{self.sid}: {e}\n{traceback.format_exc()}")
                if cmd.get("op") == "exec":
                    self.ev(t="out", exec=cmd["exec"], output={"output_type": "error", "ename": "SmartLabWorkerError",
                                                                 "evalue": str(e), "traceback": [str(e)]})
                    self.ev(t="exec", exec=cmd["exec"], state="error")
                if cmd.get("op") in ("start", "batch"):
                    self.ev(t="session", session=self.sid, state="dead", error=f"Kernel didn't start: {e}")
                    if cmd.get("op") == "batch":
                        self.ev(t="batch", session=self.sid, run=self.run, state="failed", error=str(e))
                    self.alive = False
        self.w.forget(self.sid)

    def handle(self, cmd: dict) -> None:
        op = cmd.get("op")
        if op == "start":
            self.start_kernel()
        elif op == "exec":
            if not self.kernel_ok():
                self.start_kernel()
            self.execute(cmd["exec"], cmd.get("code", ""))
        elif op == "batch":
            self.batch(cmd)

    def execute(self, eid: str, code: str) -> str:
        gen = self.gen
        self.busy = True
        self.ev(t="session", session=self.sid, state="busy")
        self.ev(t="exec", exec=eid, state="running")
        t0 = time.time()
        msg_id = self.kc.execute(code, store_history=True, allow_stdin=False, stop_on_error=True)
        status, count = "ok", None
        last_alive = time.time()
        while True:
            if gen != self.gen:               # restarted underneath us
                status = "aborted"
                break
            try:
                msg = self.kc.get_iopub_msg(timeout=0.5)
            except queue.Empty:
                if time.time() - last_alive > 5:
                    last_alive = time.time()
                    if not self.kernel_ok():
                        status = "error"
                        self.ev(t="out", exec=eid, output={"output_type": "error", "ename": "KernelDied",
                                                           "evalue": "The kernel died (out of memory?).",
                                                           "traceback": ["The kernel died (out of memory?)."]})
                        break
                continue
            if msg.get("parent_header", {}).get("msg_id") != msg_id:
                continue
            t, c = msg["msg_type"], msg["content"]
            if t == "status" and c.get("execution_state") == "idle":
                break
            if t == "execute_input":
                count = c.get("execution_count")
            elif t == "stream":
                self.ev(t="out", exec=eid, output={"output_type": "stream", "name": c.get("name"), "text": c.get("text", "")})
            elif t in ("display_data", "execute_result", "update_display_data"):
                o = {"output_type": "execute_result" if t == "execute_result" else "display_data",
                     "data": c.get("data", {}), "metadata": c.get("metadata", {})}
                if t == "execute_result":
                    o["execution_count"] = c.get("execution_count")
                did = (c.get("transient") or {}).get("display_id")
                self.ev(t="out", exec=eid, output=o, display_id=did, update=(t == "update_display_data"))
            elif t == "error":
                status = "error"
                self.ev(t="out", exec=eid, output={"output_type": "error", "ename": c.get("ename", ""),
                                                   "evalue": c.get("evalue", ""), "traceback": c.get("traceback", [])})
            elif t == "clear_output":
                self.ev(t="clear", exec=eid, wait=bool(c.get("wait")))
        if status != "aborted":
            try:
                reply = self.kc.get_shell_msg(timeout=5)
                if reply.get("parent_header", {}).get("msg_id") == msg_id:
                    count = reply["content"].get("execution_count", count)
                    if reply["content"].get("status") == "error":
                        status = "error"
                    elif reply["content"].get("status") == "aborted":
                        status = "aborted"
            except queue.Empty:
                pass
        self.ev(t="exec", exec=eid, state=status, count=count, seconds=round(time.time() - t0, 3))
        self.busy = False
        self.ev(t="session", session=self.sid, state="idle")
        return status

    def batch(self, cmd: dict) -> None:
        cells = cmd.get("cells", [])
        self.ev(t="batch", session=self.sid, run=self.run, state="running", cell=0, cells=len(cells))
        self.start_kernel()
        state, error = "succeeded", None
        for i, c in enumerate(cells):
            if self.cancelled:
                state = "cancelled"
                self.ev(t="exec", exec=c["exec"], state="aborted")
                continue
            if state == "failed":
                self.ev(t="exec", exec=c["exec"], state="aborted")
                continue
            self.ev(t="batch", session=self.sid, run=self.run, state="running", cell=i, cells=len(cells))
            st = self.execute(c["exec"], c.get("code", ""))
            if st in ("error", "aborted") and self.cancelled:
                state = "cancelled"
            elif st == "error" and cmd.get("stop_on_error", True):
                state, error = "failed", f"Cell {i + 1} raised an error."
            elif st == "aborted":
                state, error = "failed", f"Cell {i + 1} was aborted (kernel restarted or died)."
        self.alive = False
        try:
            if self.kc:
                self.kc.stop_channels()
            if self.km:
                self.km.shutdown_kernel(now=True)
        except Exception:  # noqa: BLE001
            pass
        self.sync.scan(final=True)
        self.w.events.flush()
        self.ev(t="batch", session=self.sid, run=self.run, state=state, error=error)

    def sync_loop(self) -> None:
        while self.alive and not STOP.is_set():
            time.sleep(4)
            try:
                self.sync.scan()
            except Exception as e:  # noqa: BLE001
                say(f"sync: {e}")

    # --- direct (not queued) controls

    def interrupt(self) -> None:
        if self.km:
            self.km.interrupt_kernel()

    def restart(self) -> None:
        if self.km:
            self.gen += 1
            self.ev(t="session", session=self.sid, state="starting")
            self.km.restart_kernel(now=True)
            self.kc.wait_for_ready(timeout=120)
            self.busy = False
            self.ev(t="session", session=self.sid, state="idle")

    def complete(self, req: str, code: str, cursor: int) -> None:
        if self.busy or not self.kc:
            self.ev(t="reply", req=req, data={"matches": [], "busy": True})
            return
        # a second client so we never read the main shell channel from two threads
        kc = self.km.client()
        try:
            kc.start_channels()
            mid = kc.complete(code, cursor)
            end = time.time() + 4
            reply = None
            while time.time() < end:
                m = kc.get_shell_msg(timeout=max(0.1, end - time.time()))
                if m.get("parent_header", {}).get("msg_id") == mid:
                    reply = m
                    break
            c = reply["content"] if reply else {}
            self.ev(t="reply", req=req, data={"matches": c.get("matches", [])[:200], "start": c.get("cursor_start"),
                                              "end": c.get("cursor_end")})
        except Exception:  # noqa: BLE001
            self.ev(t="reply", req=req, data={"matches": []})
        finally:
            kc.stop_channels()

    VARS_CODE = (
        "def __sl_vars():\n"
        "    import json, sys\n"
        "    out = []\n"
        "    g = globals()\n"
        "    for k, v in list(g.items()):\n"
        "        if k.startswith('_') or k in ('In', 'Out', 'exit', 'quit', 'get_ipython') or type(v).__name__ in ('module', 'function', 'type', 'builtin_function_or_method'):\n"
        "            continue\n"
        "        shape = getattr(v, 'shape', None)\n"
        "        try: shape = list(shape) if shape is not None else (len(v) if hasattr(v, '__len__') and not isinstance(v, str) else None)\n"
        "        except Exception: shape = None\n"
        "        try: r = repr(v)\n"
        "        except Exception: r = '?'\n"
        "        out.append({'name': k, 'type': type(v).__name__, 'shape': shape, 'dtype': str(getattr(v, 'dtype', '')) or None,\n"
        "                    'device': str(getattr(v, 'device', '')) or None, 'value': r[:160]})\n"
        "    print('\\x00SLVARS' + json.dumps(out[:300], default=str))\n"
        "__sl_vars(); del __sl_vars\n")

    def variables(self, req: str) -> None:
        if self.busy or not self.kc:
            self.ev(t="reply", req=req, data={"busy": True, "vars": []})
            return
        kc = self.km.client()
        found = []
        try:
            kc.start_channels()
            mid = kc.execute(self.VARS_CODE, silent=True, store_history=False)
            end = time.time() + 6
            buf = ""
            while time.time() < end:
                try:
                    m = kc.get_iopub_msg(timeout=0.5)
                except queue.Empty:
                    continue
                if m.get("parent_header", {}).get("msg_id") != mid:
                    continue
                if m["msg_type"] == "stream":
                    buf += m["content"].get("text", "")
                if m["msg_type"] == "status" and m["content"].get("execution_state") == "idle":
                    break
            if "\x00SLVARS" in buf:
                found = json.loads(buf.split("\x00SLVARS", 1)[1].strip().splitlines()[0])
        except Exception:  # noqa: BLE001
            pass
        finally:
            kc.stop_channels()
        self.ev(t="reply", req=req, data={"vars": found})


# ----------------------------------------------------------------------------- worker

class Worker:
    def __init__(self, api: Api, python: str, root: str, label: str):
        self.api, self.python, self.root, self.label = api, python, root, label
        self.events = Events(api)
        self.sessions: dict = {}
        self.helper = helper_dir()
        os.makedirs(root, exist_ok=True)

    def forget(self, sid: str) -> None:
        self.sessions.pop(sid, None)

    def hello(self) -> None:
        info = facts(self.python, self.label)
        r = self.api.call("POST", "/api/v1/worker/hello", {"info": info, "sessions": list(self.sessions)}, timeout=30)
        rt = r.get("runtime", {})
        gpu = ", ".join(g["name"] for g in info["gpus"]) or "no GPU"
        say(f"Connected to Smart Lab as runtime “{rt.get('name')}” ({gpu}).")

    def stats_loop(self) -> None:
        while not STOP.is_set():
            try:
                self.events.put({"t": "stats", "stats": stats()})
            except Exception:  # noqa: BLE001
                pass
            STOP.wait(10)

    def dispatch(self, cmd: dict) -> None:
        op, sid = cmd.get("op"), cmd.get("session")
        s = self.sessions.get(sid)
        if op in ("start", "batch"):
            if s is None:
                s = KSession(self, sid, int(cmd.get("run") or 0), cmd.get("env") or {}, cmd.get("dir") or "")
                self.sessions[sid] = s
            s.q.put(cmd)
        elif op == "exec":
            if s is None:
                self.events.put({"t": "exec", "exec": cmd.get("exec"), "state": "error"})
                self.events.put({"t": "session", "session": sid, "state": "dead", "error": "Unknown session."})
                return
            s.q.put(cmd)
        elif s is None:
            if cmd.get("req"):
                self.events.put({"t": "reply", "req": cmd["req"], "data": {}})
            return
        elif op == "interrupt":
            s.interrupt()
        elif op == "restart":
            threading.Thread(target=s.restart, daemon=True).start()
        elif op in ("stop", "cancel"):
            s.cancelled = True
            s.interrupt()
            threading.Thread(target=s.stop, daemon=True).start()
            self.forget(sid)
        elif op == "complete":
            threading.Thread(target=s.complete, args=(cmd["req"], cmd.get("code", ""), int(cmd.get("cursor", 0))),
                             daemon=True).start()
        elif op == "vars":
            threading.Thread(target=s.variables, args=(cmd["req"],), daemon=True).start()

    def run(self) -> None:
        threading.Thread(target=self.stats_loop, daemon=True).start()
        backoff = 1.0
        need_hello = True
        while not STOP.is_set():
            try:
                if need_hello:
                    self.hello()
                    need_hello = False
                cmds = self.api.call("GET", "/api/v1/worker/poll?wait=25", timeout=40) or []
                backoff = 1.0
                for c in cmds:
                    try:
                        self.dispatch(c)
                    except Exception as e:  # noqa: BLE001
                        say(f"command {c.get('op')}: {e}")
            except urllib.error.HTTPError as e:
                if e.code in (401, 403):
                    say("Smart Lab refused this worker's token (it was replaced or the runtime was removed).")
                    STOP.wait(30)
                else:
                    say(f"server said {e.code}; retrying")
                    STOP.wait(backoff)
                need_hello = True
                backoff = min(backoff * 2, 30)
            except Exception as e:  # noqa: BLE001
                say(f"can't reach Smart Lab ({e}); retrying in {int(backoff)} s")
                STOP.wait(backoff)
                need_hello = True
                backoff = min(backoff * 2, 30)


def main() -> None:
    ap = argparse.ArgumentParser(description="Run Smart Lab notebooks on this machine.")
    ap.add_argument("--server", help="Smart Lab address, e.g. http://my-server:8900")
    ap.add_argument("--token", help="the runtime's slw_ worker token (Runtimes → this runtime)")
    ap.add_argument("--python", help="Python for kernels (default: this one); e.g. ~/ml/.venv/bin/python")
    ap.add_argument("--workdir", default=os.path.join(HOME, "work"), help="where runs keep their files")
    ap.add_argument("--label", default="", help="a name for this machine in Smart Lab")
    ap.add_argument("--save", action="store_true", help=f"remember these settings in {CONFIG}")
    ap.add_argument("--no-install", action="store_true", help="never pip install anything")
    a = ap.parse_args()
    saved = {}
    if os.path.exists(CONFIG):
        with open(CONFIG) as f:
            saved = json.load(f)
    server = a.server or os.environ.get("SMARTLAB_SERVER") or saved.get("server")
    token = a.token or os.environ.get("SMARTLAB_WORKER_TOKEN") or saved.get("token")
    python = os.path.expanduser(a.python or saved.get("python") or sys.executable)
    if not server or not token:
        ap.error("give --server and --token (or run once with --save)")
    if a.save:
        os.makedirs(os.path.dirname(CONFIG), exist_ok=True)
        with open(CONFIG, "w") as f:
            json.dump({"server": server, "token": token, "python": python}, f)
        os.chmod(CONFIG, 0o600)
    ensure_jupyter_client(a.no_install)
    ensure_ipykernel(python, a.no_install)
    say(f"smartlab-worker {VERSION}: kernels use {python}")
    w = Worker(Api(server, token), python, os.path.expanduser(a.workdir), a.label)
    try:
        w.run()
    except KeyboardInterrupt:
        STOP.set()
        for s in list(w.sessions.values()):
            s.stop()


if __name__ == "__main__":
    main()
