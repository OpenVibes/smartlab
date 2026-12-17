"""Google Colab through Google's own Colab CLI: no cell to paste, no tailnet to join.

You sign in with Google once (Runtimes → Colab → Sign in with Google): Smart Lab opens Google's consent page,
you paste back the code Google shows, and the resulting refresh token is sealed in the vault. Each batch run
then:

  1. asks Colab for a fresh runtime (`colab new --gpu t4`, or the accelerator you picked),
  2. uploads one script that holds the notebook and the `smartlab` helper, and starts it in the background,
  3. checks on it every poll (a tiny `colab exec`, which also keeps the runtime alive), pulling the executed
     notebook and metrics now and then so the run page fills in while it runs,
  4. packs /content/smartlab/out when it ends, downloads it in pieces, files everything like any other run,
  5. releases the runtime (`colab stop`).

The CLI runs in its own process for every call, with a HOME of its own per runtime (its session list lives
there) and Application Default Credentials made from the sealed token in a temporary file.
"""

from __future__ import annotations

import asyncio
import base64
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
from pathlib import Path
from typing import Any

from . import nb as nbf
from .db import Invalid, jload
from .lab import TERMINAL, Lab

HELPER = Path(__file__).parent / "agent" / "smartlab.py"
META = "smartlab_meta"
EXECUTED = "smartlab_executed.ipynb"
ROOT = "/content/smartlab"            # on the Colab machine
PART = 200 * 1024 * 1024              # outputs come home in pieces of this size

# what `colab new` takes for each accelerator Smart Lab offers
ACCELERATORS: dict[str, list[str]] = {
    "cpu": [],
    "gpu-t4": ["--gpu", "t4"],
    "gpu-l4": ["--gpu", "l4"],
    "gpu-g4": ["--gpu", "g4"],
    "gpu-a100": ["--gpu", "a100"],
    "gpu-h100": ["--gpu", "h100"],
    "tpu-v5e1": ["--tpu", "v5e1"],
    "tpu-v6e1": ["--tpu", "v6e1"],
}

# Google sign-in: the same public "installed app" client and copy-paste landing page the Colab CLI uses.
SCOPES = ["openid", "https://www.googleapis.com/auth/userinfo.email", "https://www.googleapis.com/auth/colaboratory"]
REDIRECT = "https://sdk.cloud.google.com/applicationdefaultauthcode.html"
SIGNIN_TTL = 15 * 60

RUNNER = r'''# Smart Lab runner for Google Colab: executes the notebook below with nbclient, keeping the executed copy.
import base64, json, os, subprocess, sys, time
ROOT = os.environ.get("SMARTLAB_ROOT", "/content/smartlab")
NB = json.loads(base64.b64decode("__NB__").decode())
HELPER = base64.b64decode("__HELPER__").decode()
LIB = os.path.join(ROOT, "lib")
os.makedirs(LIB, exist_ok=True)
open(os.path.join(LIB, "smartlab.py"), "w").write(HELPER)
WORK = os.path.join(ROOT, "out")
META = os.path.join(WORK, "__META__")
os.makedirs(META, exist_ok=True)
os.environ.update({"SMARTLAB_OUT": WORK, "SMARTLAB_META": META, "SMARTLAB_RUN": "__RUN__",
                   "SMARTLAB_PARAMS": __PARAMS__, "SMARTLAB_RUNTIME": "Colab",
                   "PYTHONPATH": LIB + os.pathsep + os.environ.get("PYTHONPATH", "")})
def progress(i, n, state):
    with open(os.path.join(META, "progress.json"), "w") as f:
        json.dump({"cell": i, "cells": n, "state": state, "t": time.time()}, f)
progress(0, 0, "running")
try:
    import nbclient, nbformat  # noqa
except ImportError:
    subprocess.run([sys.executable, "-m", "pip", "install", "-q", "nbclient", "nbformat", "ipykernel"])
import nbformat
from nbclient import NotebookClient
nb = nbformat.reads(json.dumps(NB), as_version=4)
OUT = os.path.join(WORK, "__EXECUTED__")
def save():
    try:
        nbformat.write(nb, OUT)
    except Exception:
        pass
code = [i for i, c in enumerate(nb.cells) if c.cell_type == "code"]
def on_start(cell=None, cell_index=0, **kw):
    progress(code.index(cell_index) if cell_index in code else 0, len(code), "running")
def on_done(cell=None, cell_index=0, **kw):
    save()
    print("[smartlab] cell %d/%d done" % ((code.index(cell_index) + 1) if cell_index in code else 0, len(code)), flush=True)
client = NotebookClient(nb, timeout=None, kernel_name="python3", allow_errors=__ALLOW__,
                        resources={"metadata": {"path": WORK}})
client.on_cell_start = on_start
client.on_cell_executed = on_done
ok = True
try:
    client.execute()
except Exception as e:
    ok = False
    print("[smartlab] the notebook stopped with an error:", type(e).__name__, flush=True)
    print(str(e)[-4000:], flush=True)
finally:
    save()
    progress(len(code), len(code), "succeeded" if ok else "failed")
sys.exit(0 if ok else 1)
'''

START = r'''import os, subprocess, sys
R = "__ROOT__"
os.makedirs(R + "/out", exist_ok=True)
_sl_env = dict(os.environ, SMARTLAB_ROOT=R)
_sl_proc = subprocess.Popen([sys.executable, R + "/run.py"], stdout=open(R + "/run.log", "w"), stderr=subprocess.STDOUT,
                            stdin=subprocess.DEVNULL, start_new_session=True, cwd=R + "/out", env=_sl_env)
open(R + "/pid", "w").write(str(_sl_proc.pid))
print("SMARTLAB_STARTED", _sl_proc.pid)
'''

STATUS = r'''import json, os
R = "__ROOT__"
_st = {"alive": False}
try:
    _st["progress"] = json.load(open(R + "/out/__META__/progress.json"))
except Exception:
    pass
try:
    _pid = int(open(R + "/pid").read())
    if os.path.isdir("/proc/%d" % _pid):
        _state = open("/proc/%d/stat" % _pid).read().rsplit(")", 1)[1].split()[0]
        _st["alive"] = _state not in ("Z", "X")       # a finished child of the kernel stays a zombie
    elif not os.path.isdir("/proc/self"):
        os.kill(_pid, 0)                              # no /proc (only in tests on a Mac)
        _st["alive"] = True
    if not _st["alive"] and "_sl_proc" in globals():
        _st["code"] = _sl_proc.poll()
except Exception:
    pass
try:
    _st["log"] = open(R + "/run.log", errors="replace").read()[-3000:]
except Exception:
    pass
print("SMARTLAB_STATUS " + json.dumps(_st))
'''

PACK = r'''import glob, json, os, subprocess, tarfile
R = "__ROOT__"
for _f in glob.glob(R + "/pack.tgz*"):
    os.remove(_f)
with tarfile.open(R + "/pack.tgz", "w:gz") as _t:
    if __PARTIAL__:
        for _n in ("out/__EXECUTED__", "out/__META__"):
            if os.path.exists(os.path.join(R, _n)):
                _t.add(os.path.join(R, _n), arcname=_n)
    else:
        _t.add(R + "/out", arcname="out")
        if os.path.exists(R + "/run.log"):
            _t.add(R + "/run.log", arcname="run.log")
_size = os.path.getsize(R + "/pack.tgz")
_parts = []
with open(R + "/pack.tgz", "rb") as _src:
    _i = 0
    while True:
        _chunk = _src.read(__PART__)
        if not _chunk and _i:
            break
        _name = "pack.tgz.%03d" % _i
        open(os.path.join(R, _name), "wb").write(_chunk)
        _parts.append(_name)
        _i += 1
        if len(_chunk) < __PART__:
            break
os.remove(R + "/pack.tgz")
print("SMARTLAB_PACKED " + json.dumps({"size": _size, "parts": _parts}))
'''

PREPARE = r'''import os
os.makedirs("__ROOT__/out", exist_ok=True)
print("SMARTLAB_READY")
'''

KILL = r'''import os, signal
try:
    os.killpg(int(open("__ROOT__/pid").read()), signal.SIGTERM)
    print("SMARTLAB_KILLED")
except Exception as e:
    print("SMARTLAB_KILLED", e)
'''


def _fill(template: str, **kw: Any) -> str:
    out = template.replace("__ROOT__", ROOT).replace("__META__", META).replace("__EXECUTED__", EXECUTED)
    for k, v in kw.items():
        out = out.replace(f"__{k}__", str(v))
    return out


def _marker(text: str, name: str) -> dict[str, Any] | None:
    for line in reversed(text.splitlines()):
        if line.startswith(name + " "):
            try:
                return json.loads(line[len(name) + 1:])
            except ValueError:
                return None
    return None


def _clean_error(text: str) -> str:
    """The CLI's own words, without update notices and tracebacks' noise."""
    text = re.sub(r"(token|key|code)=[^&\s'\"]+", r"\1=…", text, flags=re.I)     # never show Colab's access tokens
    text = re.sub(r"(https?://[^\s?'\"]+)\?[^\s'\"]*", r"\1", text)                # nor query strings
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    keep = [ln for ln in lines if not re.search(r"new version|pip install|uv tool|colab update", ln, re.I)]
    msgs = [ln.removeprefix("[colab] ").strip() for ln in keep if ln.startswith("[colab]") or "Error" in ln]
    return " ".join((msgs or keep)[-3:])[:600] or "the Colab CLI failed without saying why"


# ---------------------------------------------------------------------------- sign-in


class SignIn:
    """Google's copy-paste OAuth flow, one pending flow per runtime."""

    def __init__(self) -> None:
        self.flows: dict[int, tuple[Any, float]] = {}

    @staticmethod
    def client_config() -> dict[str, Any]:
        try:
            from importlib import resources  # noqa: PLC0415

            return json.loads(resources.files("colab_cli").joinpath("oauth_config.json").read_text())
        except Exception as e:  # noqa: BLE001
            raise Invalid(f"The Colab CLI isn't installed on this server ({e}). Install google-colab-cli.") from e

    def start(self, rid: int) -> str:
        from google_auth_oauthlib.flow import Flow  # noqa: PLC0415

        flow = Flow.from_client_config(self.client_config(), SCOPES, redirect_uri=REDIRECT)
        url, _ = flow.authorization_url(prompt="consent", token_usage="remote", access_type="offline")
        now = time.time()
        self.flows = {k: v for k, v in self.flows.items() if now - v[1] < SIGNIN_TTL}
        self.flows[rid] = (flow, now)
        return url

    def finish(self, rid: int, code: str) -> dict[str, Any]:
        got = self.flows.get(rid)
        if not got or time.time() - got[1] > SIGNIN_TTL:
            raise Invalid("That sign-in expired. Press Sign in with Google again.")
        code = (code or "").strip()
        if not code or len(code) > 512 or any(ch.isspace() for ch in code):
            raise Invalid("Paste the code Google showed you after you allowed access.")
        flow = got[0]
        flow.oauth2session.scope = None          # accept whatever subset the user granted
        try:
            token = flow.fetch_token(code=code)
        except Exception as e:  # noqa: BLE001
            raise Invalid(f"Google didn't accept that code ({str(e)[:200]}). Sign in again for a fresh one.") from e
        granted = set(token.get("scope") or [])
        if isinstance(token.get("scope"), str):
            granted = set(token["scope"].split())
        if granted and "https://www.googleapis.com/auth/colaboratory" not in granted:
            raise Invalid("Smart Lab needs the Colab permission. Sign in again and leave it ticked.")
        creds = flow.credentials
        if not creds.refresh_token:
            raise Invalid("Google didn't hand out a lasting token. Sign in again.")
        self.flows.pop(rid, None)
        return {"type": "authorized_user", "client_id": creds.client_id, "client_secret": creds.client_secret,
                "refresh_token": creds.refresh_token, "account": _email(token.get("id_token"))}


def _email(id_token: str | None) -> str:
    """The id_token came straight from Google's token endpoint over TLS; only its email is read."""
    try:
        payload = id_token.split(".")[1]  # type: ignore[union-attr]
        return json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4))).get("email", "")
    except Exception:  # noqa: BLE001
        return ""


# ---------------------------------------------------------------------------- runs


class ColabRunner:
    def __init__(self, lab: Lab, hub, data: Path, cmd: list[str] | None = None, poll: float = 60.0):  # type: ignore[no-untyped-def]
        self.lab, self.hub, self.poll = lab, hub, poll
        self.data = data / "colab"
        self.data.mkdir(parents=True, exist_ok=True)
        self.cmd = cmd or [sys.executable, "-c", "from colab_cli.cli import main; main()"]
        self.tasks: dict[int, asyncio.Task] = {}
        self.cancelled: set[int] = set()
        self.signin = SignIn()

    # ------------------------------------------------------------------ the CLI

    def home(self, rid: int) -> Path:
        h = self.data / str(rid)
        h.mkdir(parents=True, exist_ok=True)
        os.chmod(h, 0o700)
        return h

    def cli(self, runtime: dict[str, Any], args: list[str], stdin: str | None = None, timeout: float = 300) -> str:
        """Runs one `colab …` command; returns stdout, raises Invalid with the CLI's message on failure."""
        cfg = self.hub.config(runtime, secrets_=True)
        raw = cfg.get("google")
        if not raw:
            raise Invalid(f"Sign in with Google on {runtime['name']} first (Runtimes → {runtime['name']} → Sign in).")
        creds = json.loads(raw)
        creds.pop("account", None)
        home = self.home(runtime["id"])
        fd, path = tempfile.mkstemp(prefix="adc-", suffix=".json", dir=home)
        try:
            with os.fdopen(fd, "w") as f:
                json.dump(creds, f)
            env = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "HOME": str(home), "LANG": "C.UTF-8",
                   "PYTHONPATH": os.environ.get("PYTHONPATH", ""), "GOOGLE_APPLICATION_CREDENTIALS": path,
                   "COLUMNS": "200", "NO_COLOR": "1", "PYTHONUNBUFFERED": "1"}
            try:
                p = subprocess.run([*self.cmd, "--auth", "adc", *args], input=stdin, capture_output=True, text=True,
                                   env=env, timeout=timeout)
            except subprocess.TimeoutExpired as e:
                raise Invalid(f"Colab didn't answer within {int(timeout)} s ({args[0]}).") from e
        finally:
            try:
                os.remove(path)
            except OSError:
                pass
        if p.returncode != 0:
            raise Invalid(_clean_error((p.stdout or "") + "\n" + (p.stderr or "")))
        return p.stdout or ""

    def exec(self, runtime: dict[str, Any], session: str, code: str, timeout: float = 300) -> str:
        return self.cli(runtime, ["exec", "-s", session], stdin=code, timeout=timeout)

    # ------------------------------------------------------------------ account

    def check(self, runtime_ref: Any) -> dict[str, Any]:
        r = self.hub.row(runtime_ref)
        out = self.cli(r, ["sessions"], timeout=120)
        cfg = self.hub.config(r, secrets_=True)
        account = (json.loads(cfg["google"]).get("account") if cfg.get("google") else "") or ""
        busy = [ln for ln in out.splitlines() if ln.startswith("[")]
        return {"ok": True, "account": account, "sessions": len(busy)}

    def finish_signin(self, rid: int, code: str, actor) -> dict[str, Any]:  # type: ignore[no-untyped-def]
        info = self.signin.finish(rid, code)
        r = self.hub.row(rid)
        cfg = jload(r["config"], {}) or {}
        cfg["google"] = self.hub.vault.seal(json.dumps(info))
        cfg["account"] = info.get("account", "")
        self.lab.db.x("UPDATE runtimes SET config=? WHERE id=?", (json.dumps(cfg), rid))
        self.lab.log(actor, "runtime.update", f"{r['name']}: signed in to Google as {cfg['account'] or 'someone'}")
        self.lab.emit("runtimes")
        return self.hub.out(self.hub.row(rid))

    def forget(self, rid: int, actor) -> dict[str, Any]:  # type: ignore[no-untyped-def]
        r = self.hub.row(rid)
        cfg = jload(r["config"], {}) or {}
        cfg.pop("google", None)
        cfg.pop("account", None)
        self.lab.db.x("UPDATE runtimes SET config=? WHERE id=?", (json.dumps(cfg), rid))
        self.lab.log(actor, "runtime.update", f"{r['name']}: signed out of Google")
        self.lab.emit("runtimes")
        return self.hub.out(self.hub.row(rid))

    # ------------------------------------------------------------------ runs

    def start(self, run_id: int, resume: bool = False) -> None:
        if run_id in self.tasks and not self.tasks[run_id].done():
            return
        self.tasks[run_id] = asyncio.ensure_future(self._run(run_id, resume))

    def cancel(self, run_id: int) -> None:
        self.cancelled.add(run_id)
        t = self.tasks.get(run_id)
        if t and not t.done():
            t.cancel()
        run = self.lab.run_row(run_id)
        ext = jload(run["external"], {}) or {}
        if ext.get("session"):
            runtime = self.hub.row(run["runtime_id"])
            asyncio.ensure_future(asyncio.to_thread(self._teardown, runtime, ext["session"], True))

    def _teardown(self, runtime: dict[str, Any], session: str, kill: bool) -> None:
        if kill:
            try:
                self.exec(runtime, session, _fill(KILL), 120)
            except Invalid:
                pass
        try:
            self.cli(runtime, ["stop", "-s", session], timeout=180)
        except Invalid:
            pass

    def build(self, run: dict[str, Any]) -> Path:
        rd = self.lab.store / run["dir"]
        doc = nbf.parse((rd / "source.ipynb").read_bytes())
        opts = jload(run["options"], {}) or {}
        nb_json = json.dumps(json.loads(nbf.to_disk(doc)))
        script = _fill(RUNNER, NB=base64.b64encode(nb_json.encode()).decode(),
                       HELPER=base64.b64encode(HELPER.read_bytes()).decode(), RUN=run["id"],
                       PARAMS=json.dumps(run["params"] or "{}"), ALLOW=bool(opts.get("continue_on_error")))
        folder = self.data / "work" / str(run["id"])
        shutil.rmtree(folder, ignore_errors=True)
        folder.mkdir(parents=True)
        (folder / "run.py").write_text(script)
        return folder / "run.py"

    async def _run(self, run_id: int, resume: bool) -> None:
        finished = False
        runtime: dict[str, Any] | None = None
        session = ""
        try:
            run = self.lab.run_row(run_id)
            runtime = self.hub.row(run["runtime_id"])
            ext = jload(run["external"], {}) or {}
            session = ext.get("session") or f"smartlab-{run_id}"
            if not resume or not ext.get("started"):
                opts = jload(run["options"], {}) or {}
                acc = opts.get("accelerator") or "gpu-t4"
                self.lab.set_run(run_id, "starting")
                ext = {"session": session, "accelerator": acc}
                self.lab.set_run(run_id, external=ext)
                await asyncio.to_thread(self.cli, runtime, ["new", "-s", session, *ACCELERATORS.get(acc, [])], None, 900)
                ready = await asyncio.to_thread(self.exec, runtime, session, _fill(PREPARE), 300)
                if "SMARTLAB_READY" not in ready:
                    raise Invalid("the Colab machine didn't answer: " + ready[-300:])
                script = await asyncio.to_thread(self.build, run)
                await asyncio.to_thread(self.cli, runtime, ["upload", "-s", session, str(script), ROOT.lstrip("/") + "/run.py"],
                                        None, 600)
                out = await asyncio.to_thread(self.exec, runtime, session, _fill(START), 180)
                if "SMARTLAB_STARTED" not in out:
                    raise Invalid("the notebook didn't start on Colab: " + out[-500:])
                ext = {**ext, "started": time.time()}
                self.lab.set_run(run_id, "running", external=ext)
            last_pull = time.time()
            fails = 0
            while True:
                await asyncio.sleep(self.poll)
                try:
                    out = await asyncio.to_thread(self.exec, runtime, session, _fill(STATUS), 180)
                    st = _marker(out, "SMARTLAB_STATUS") or {}
                    fails = 0
                except Invalid as e:
                    fails += 1
                    if fails >= 6:
                        raise Invalid(f"lost the Colab runtime ({e})") from e
                    self.lab.set_run(run_id, error=f"Colab didn't answer ({e}); still trying.")
                    continue
                prog = st.get("progress") or {}
                state = prog.get("state")
                if state == "running" and st.get("alive"):
                    cur = self.lab.run_row(run_id)
                    if cur["error"]:
                        self.lab.set_run(run_id, error="")
                    if prog.get("cells"):
                        self.lab.set_run(run_id, progress={"cell": prog.get("cell", 0), "cells": prog["cells"]})
                    if time.time() - last_pull > max(180.0, self.poll * 3):
                        last_pull = time.time()
                        try:
                            await asyncio.to_thread(self.pull, run_id, runtime, session, True)
                        except Invalid:
                            pass
                    continue
                if st.get("alive"):          # started but hasn't written progress yet
                    continue
                await asyncio.to_thread(self.pull, run_id, runtime, session, False)
                ok = state == "succeeded"
                err = None
                if not ok:
                    tail = (st.get("log") or "").strip()[-1500:]
                    err = ("The notebook failed on Colab." if state == "failed"
                           else "The notebook stopped on Colab before it finished.") + (
                        " End of the log:\n" + tail if tail else "")
                self.lab.set_run(run_id, "succeeded" if ok else "failed", error=err)
                finished = True
                return
        except asyncio.CancelledError:
            return                            # server shutting down (resume later) or cancel() (it tears down)
        except Exception as e:  # noqa: BLE001
            finished = True
            if run_id not in self.cancelled:
                self.lab.set_run(run_id, "failed", error=f"Colab: {e}")
        finally:
            if finished and runtime is not None and session:
                await asyncio.to_thread(self._teardown, runtime, session, False)
            if finished:
                shutil.rmtree(self.data / "work" / str(run_id), ignore_errors=True)

    def pull(self, run_id: int, runtime: dict[str, Any], session: str, partial: bool) -> None:
        run = self.lab.run_row(run_id)
        rd = self.lab.store / run["dir"]
        out = self.exec(runtime, session, _fill(PACK, PARTIAL=bool(partial), PART=PART), 1800)
        packed = _marker(out, "SMARTLAB_PACKED")
        if not packed:
            raise Invalid("couldn't pack the outputs on Colab: " + out[-300:])
        work = self.data / "work"
        work.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=work, prefix=f"out-{run_id}-") as tmp:
            base = Path(tmp)
            tgz = base / "pack.tgz"
            with open(tgz, "wb") as whole:
                for name in packed["parts"]:
                    piece = base / name
                    self.cli(runtime, ["download", "-s", session, ROOT.lstrip("/") + "/" + name, str(piece)], None, 3600)
                    with open(piece, "rb") as f:
                        shutil.copyfileobj(f, whole)
                    piece.unlink()
            files = base / "files"
            files.mkdir()
            with tarfile.open(tgz) as t:
                t.extractall(files, filter="data")
            tgz.unlink()
            self._file(run_id, rd, files, partial)

    def _file(self, run_id: int, rd: Path, files: Path, partial: bool) -> None:
        """Same filing as a Kaggle run: executed notebook, metrics and models, then every output file."""
        for f in sorted(files.rglob("*")):
            if not f.is_file():
                continue
            rel = str(f.relative_to(files))
            if rel == "run.log":
                shutil.move(str(f), rd / "kaggle.txt")      # the run page's log reads kaggle.txt
                continue
            if not rel.startswith("out/"):
                continue
            rel = rel[4:]
            if rel == EXECUTED:
                shutil.move(str(f), rd / "executed.ipynb")
                self.hub.kaggle._progress_from_executed(run_id)
            elif rel.startswith(META + "/"):
                name = rel.split("/", 1)[1]
                if name == "progress.json":
                    p = jload(f.read_text(), {}) or {}
                    if p.get("cells") and (not partial or p.get("state") == "running"):
                        self.lab.set_run(run_id, progress={"cell": p.get("cell", 0), "cells": p.get("cells")})
                    continue
                self.lab.put_file(run_id, f".smartlab/{name}", f)
            elif not partial:
                self.lab.put_file(run_id, rel, f)
