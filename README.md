<p align="center">
  <img src="brand/smartlab-icon-1024.png" width="92" height="92" alt="Smart Lab icon">
</p>

<h1 align="center">Smart Lab</h1>

<p align="center">
  <strong>Notebooks that run anywhere. Results that come home.</strong><br>
  Self-hosted on Linux (Docker or Python 3.11+) with a web app, Android app, and MCP server.<br>
  No telemetry. Colab and Kaggle only when you choose them.
</p>

<p align="center">
  <a href="https://openvibes.github.io/smartlab/"><strong>Website</strong></a> ·
  <a href="https://github.com/OpenVibes/smartlab/releases/latest/download/SmartLab-android.apk">Download Android APK</a> ·
  <a href="https://github.com/OpenVibes/smartlab/releases/latest/download/SmartLab_demo.mp4">Watch the film</a> ·
  <a href="#quick-start">Quick start</a> ·
  <a href="#runtimes">Runtimes</a> ·
  <a href="#mcp-for-ai-agents">MCP</a> ·
  <a href="CONTRACT.md">API contract</a>
</p>

<p align="center">
  <img src="docs/shots/notebook-editor.png" alt="Smart Lab notebook editor showing a PyTorch CIFAR-10 ResNet notebook with a runtime picker, Run as job button, and project sidebar on a dark bench interface">
</p>

Experiments end up scattered everywhere: a script on a laptop, a rented GPU box that gets wiped an hour later, a Colab tab that disconnects overnight, a Kaggle kernel whose outputs stay buried in another tab. Smart Lab puts one research server on your own machine. You write and version notebooks once, send cells or batch jobs to whichever machine has the GPU, and every executed notebook, metric curve, output file, and model checkpoint comes back to plain folders on your disk.

## Features

**Notebooks and runs**

- **Versioned notebook editor.** CodeMirror editor in the browser with `Shift+Enter` cell execution, tab completion, a live variable inspector, inline rich outputs and ANSI tracebacks, and automatic checkpoints on every save so you can restore any previous revision.
- **Interactive kernels and batch jobs.** Run cells one at a time in a live Jupyter kernel, or click **Run as job** to execute the full notebook with overridden `parameters`-tagged cell values.
- **Live charts and side-by-side comparison.** Anything logged with `lab.log()` streams into live charts over Server-Sent Events (`/api/v1/stream`). Tick two or more runs to compare final metrics (with automatic best-value markers), parameters, and overlaid curves.
- **One stdlib-only helper.** `import smartlab as lab` inside any notebook gives you `lab.log()`, `lab.param()`, `lab.save()`, `lab.figure()`, `lab.save_model()`, and `lab.note()`. It writes only to `$SMARTLAB_OUT` (`./outputs` outside Smart Lab) and makes zero network calls.

**Runtimes**

- **Your own machines.** Run `smartlab-worker.py` on a laptop, desktop, or the server itself. It connects out over HTTP long-polling—nothing listens on the worker—and uses whichever Python environment you point `--python` at.
- **Rented GPU boxes over SSH.** Add Smart Lab's generated ed25519 public key to `~/.ssh/authorized_keys`. The server opens an `ssh -R` reverse tunnel and pipes `worker.py` over stdin, so the remote GPU box needs no route to your private network.
- **Google Colab, through Google's API.** Sign in with Google once (Runtimes → Colab → Sign in with Google: you paste back the code Google shows). For every batch job Smart Lab drives Google's own [Colab CLI](https://github.com/googlecolab/google-colab-cli): it asks for a fresh runtime (`cpu`, `gpu-t4`; `gpu-l4`, `gpu-a100`, `gpu-h100`, `gpu-g4`, `tpu-v5e1`, `tpu-v6e1` with Colab Pro or compute units), uploads the notebook, checks on it every minute, packs `/content/smartlab/out` when it ends, brings it home and releases the runtime. Nothing to paste into Colab, no tab to keep open, and no tailnet key. *Honest note:* jobs only (no interactive cells), it uses your account's Colab quota, and the refresh token (scopes: email + Colab) is kept encrypted on your server.
- **Google Colab, by pasting a cell.** For interactive cells, copy one bootstrap cell into Colab instead. It installs Tailscale in userspace mode (`--tun=userspace-networking`), joins your tailnet as an ephemeral node, and starts the worker. *Honest note:* this requires an ephemeral Tailscale auth key (pre-signed with `tailscale lock sign <key>` if Tailnet Lock is enabled) and keeping the Colab tab open.
- **Kaggle.** Batch jobs only (`cpu`, `gpu-t4`, `tpu-v5e`). Smart Lab pushes your notebook as a private Kaggle kernel (`<you>/smartlab-<project>-<notebook>`), pulls progress while it runs, and downloads `/kaggle/working` when it finishes. *Honest note:* jobs use your own Kaggle GPU/TPU quota, poll every 30 seconds by default, and cannot be cancelled through Kaggle's API (cancelling stops tracking and gives you the Kaggle link).

**Models and plain files**

- **Versioned model registry.** `lab.save_model(model, "name", metrics={...})` saves PyTorch `state_dict`, Hugging Face `save_pretrained`, Keras `.keras`, scikit-learn/XGBoost (`joblib`/`pickle`), or raw files as numbered versions (`v1`, `v2`, …) linked back to the run and runtime that produced them.
- **Stages and metric history.** Mark versions as `best`, `candidate`, or `archived`, view metric trends across versions, and download any version as a zip or individual file.
- **Ordinary folders on disk.** Everything lives under `projects/<project>/notebooks/`, `runs/<number>-<notebook>-<runtime>/`, and `models/<name>/v<N>/`. Back up or sync with any tool you already use.

**Local AI and agents**

- **Local Ollama helper.** Explain a failing traceback (with a suggested fixed cell) or draft a new code cell using a local Ollama model (`qwen2.5:7b` by default). Nothing leaves your machine; turn it off with `SMARTLAB_AI=off`.
- **24-tool MCP server.** Connect Claude Code, Codex, Gemini CLI, or any Streamable HTTP MCP client at `/mcp` using a scoped `slk_` key. Agents can inspect runtimes, edit notebooks, run cells or jobs, wait for runs, read artifacts, compare runs, and promote models. Every change lands in the Activity log, and notebook edits can be undone with one click.

**Clients**

- **Zero-build web app.** Vanilla ES modules served at `/app/`, with `⌘K` / `Ctrl+K` command palette, real-time GPU/CPU/RAM/temperature meters, and full settings.
- **Native Android companion.** Kotlin + Jetpack Compose app (`com.openvibes.smartlab`, Android 10+) for browsing notebooks, watching live metric charts, checking runtimes, and receiving run-finished notifications via WorkManager or an optional live SSE foreground service.

## Screens

<table>
  <tr>
    <td width="50%">
      <img src="docs/shots/run-detail.png" alt="Smart Lab run detail screen showing four metric curves (loss, val_loss, val_acc, lr) and saved model link"><br>
      <sub><strong>Run detail.</strong> Live metric curves, parameters, executed cells, artifacts, and registered models.</sub>
    </td>
    <td width="50%">
      <img src="docs/shots/compare-runs.png" alt="Smart Lab run comparison screen comparing three runs across final metrics, parameters, and overlaid curves"><br>
      <sub><strong>Compare runs.</strong> Final values with best-run checkmarks, parameter diffs, and overlaid series.</sub>
    </td>
  </tr>
  <tr>
    <td width="50%">
      <img src="docs/shots/runtimes.png" alt="Smart Lab runtimes dashboard showing Workstation RTX 4090 live GPU meters, A100 SSH box, Google Colab, and Kaggle"><br>
      <sub><strong>Runtimes.</strong> Live GPU, VRAM, CPU, and RAM meters alongside SSH, Colab, and Kaggle targets.</sub>
    </td>
    <td width="50%">
      <img src="docs/shots/models.png" alt="Smart Lab model registry page for resnet18-cifar10 showing accuracy and loss across versions v1 to v3"><br>
      <sub><strong>Model registry.</strong> Versioned checkpoints with metric history, stage badges, and zip downloads.</sub>
    </td>
  </tr>
</table>

<sub>Screenshots show a throwaway demo server (<code>smartlab demo</code>) with made-up projects, metrics, and models.</sub>

## Quick start

You need Docker with Compose v2 on a Linux host reachable over Tailscale or WireGuard (or Python 3.11+ to run without Docker).

1. Clone the repository:

```bash
git clone https://github.com/OpenVibes/smartlab.git
```

2. Enter the server folder and create an optional `.env` file:

```bash
cd smartlab/server && cp .env.example .env
```

3. Build and start the server:

```bash
docker compose up -d --build
```

4. Open `http://<server>:8900/app/` in your browser. Create the first account (password must be at least 10 characters); it becomes the owner and sign-up closes automatically.

### Try the throwaway demo locally

No Docker, no GPU, and no accounts required—everything runs in a temporary directory with made-up projects, runs, and models:

```bash
uv venv && uv pip install -e .
```

```bash
.venv/bin/smartlab demo --port 8901
```

Open `http://127.0.0.1:8901/app/` and sign in with `demo@example.com` / `demo-password-1`.

## Runtimes

| Runtime | Interactive cells | Batch jobs | How it connects | Limits to know |
|---|---|---|---|---|
| **Your machine** (`machine`) | Yes | Yes | `smartlab-worker.py` long-polls the server over HTTP | Must reach the server (for example over Tailscale); needs Python 3.9+ |
| **SSH box** (`ssh`) | Yes | Yes | Server opens `ssh -R` reverse tunnel and streams `worker.py` | Requires adding Smart Lab's ed25519 key to `~/.ssh/authorized_keys` |
| **Google Colab, API** (`colab`, mode `api`) | No | Yes | Google's Colab CLI on the server, signed in with your Google account | Uses your Colab quota or compute units; free accounts get CPU and T4 |
| **Google Colab, cell** (`colab`, mode `cell`) | Yes | Yes | One cell runs userspace `tailscaled` + `smartlab-worker.py` | Needs an ephemeral Tailscale auth key (pre-signed if Tailnet Lock is on) and an open Colab tab |
| **Kaggle** (`kaggle`) | No | Yes | Private Kaggle kernel via Kaggle API (`cpu`, `gpu-t4`, `tpu-v5e`) | Uses your own Kaggle GPU/TPU quota; polls every 30 s; no cancel API |

### Recording results inside a notebook

Smart Lab puts `smartlab.py` on `PYTHONPATH` automatically on every runtime:

```python
import smartlab as lab

lab.param(lr=1e-3, epochs=30, arch="resnet18")

for epoch in range(30):
    loss, val_acc = train_epoch()
    lab.log(step=epoch, loss=loss, val_acc=val_acc)

lab.figure(fig, "curves.png")
lab.save_model(model, "resnet18-cifar10", metrics={"val_acc": val_acc})
lab.note("cosine schedule improved final epoch")
```

## Settings

Put overrides in `server/.env` (never committed; `server/deploy.sh` leaves it untouched).

| Variable | Default | What it does |
|---|---|---|
| `SMARTLAB_PORT` | `8900` | HTTP port the server listens on |
| `SMARTLAB_BIND` | `0.0.0.0` | Interface to bind (firewall to your tailnet) |
| `SMARTLAB_DATA` | `/data` | SQLite database, `secret.key`, and SSH key |
| `SMARTLAB_STORE` | `$SMARTLAB_DATA/store` | Folder inside the container for notebooks, runs, and models |
| `SMARTLAB_STORE_DIR` | Docker volume `store` | Host path mounted at `/data/store` in `docker-compose.yml` |
| `SMARTLAB_PUBLIC_URL` | *(browser origin)* | Base URL printed in worker commands and the Colab cell (e.g. `http://100.64.0.1:8900`) |
| `SMARTLAB_REGISTRATION` | `closed` | Set to `open` to allow more accounts after the first owner |
| `SMARTLAB_SESSION_DAYS` | `30` | Sliding web session lifetime in days |
| `SMARTLAB_AI` | `on` | Enable local Ollama error explanations and cell drafting (`on` / `off`) |
| `SMARTLAB_OLLAMA` | `http://127.0.0.1:11434` | Ollama base URL (reachable via `network_mode: host`) |
| `SMARTLAB_MODEL` | `qwen2.5:7b` | Ollama model used for explain/write actions |
| `SMARTLAB_KAGGLE_POLL` | `30` | Seconds between Kaggle job status polls |
| `SMARTLAB_MAX_UPLOAD_GB` | `50` | Maximum single artifact upload size from workers in GB |

## How it works

```text
  Browser /app/  ·  Android app  ·  MCP agent (/mcp)
                        │
              HTTP + SSE over Tailscale
                        ▼
        ┌───────────────────────────────┐
        │   Smart Lab Server (:8900)    │
        │  FastAPI · SQLite · Vault     │────▶ Local Ollama (127.0.0.1:11434)
        │  /data/store (plain folders)  │
        └───────────────┬───────────────┘
                        │
     ┌──────────────────┼──────────────────┬───────────────────┐
     ▼                  ▼                  ▼                   ▼
Your machine        SSH GPU box       Google Colab          Kaggle
(worker long-poll)  (ssh -R tunnel)   (userspace tailnet)   (private kernel API)
     │                  │                  │                   │
     └──────────────────┴──────────────────┴───────────────────┘
            metrics, outputs, executed .ipynb & models come home
```

1. **One server owns the state.** FastAPI stores metadata in SQLite (`/data/smartlab.sqlite`) and writes notebooks, run folders, artifacts, and model versions directly to `/data/store`.
2. **Workers pull work out.** Local machines, SSH boxes (over a reverse tunnel), and Colab runtimes run the single-file `smartlab-worker.py` agent, long-polling `/api/v1/worker/poll` with a hashed `slw_` token so workers never open an inbound port.
3. **Kaggle runs as private batch kernels.** Smart Lab embeds the notebook and `smartlab.py` into a `nbclient` runner script, pushes a private kernel using your Kaggle token, pulls partial outputs while running, and downloads `/kaggle/working` at completion.
4. **Live updates fan out over SSE.** Browser tabs and the Android app subscribe to `/api/v1/stream` for real-time cell output, metric points, runtime GPU meters, and run status changes.

## Security and privacy

- **Plain HTTP, tailnet only.** Smart Lab serves plain HTTP on port `8900` by default. Keep it on a private WireGuard network such as Tailscale and block port `8900` from the internet and LAN. Use `tailscale serve` if you want tailnet HTTPS.
- **Passwords and tokens.** Passwords are at least 10 characters, hashed with `scrypt` (`n=32768, r=8, p=1`), and throttled to 5 failed attempts per 10 minutes. Sessions (`sls_`, 30-day sliding), API keys (`slk_`, `full` or `read`), and worker tokens (`slw_`) are stored only as SHA-256 hashes. Cookie-authenticated writes require the `X-SmartLab: 1` header.
- **Encrypted runtime secrets.** Kaggle tokens and Tailscale auth keys are encrypted at rest with Fernet (`secret.key`, `chmod 600`) and returned to clients only as `…last4` hints.
- **What leaves your server.** Zero telemetry, zero analytics, and zero third-party cloud storage. Code and data leave your box only when you explicitly run a notebook on an SSH host, Google Colab, or Kaggle.

## MCP for AI agents

Smart Lab exposes a Streamable HTTP MCP endpoint at `/mcp` authenticated with `Authorization: Bearer slk_…`. Create a key in **Settings → AI access** (or via `smartlab create-key --email you@example.com --name claude-code --scope full`).

- **Read-only keys (`read`, 12 tools):** `lab_overview`, `list_notebooks`, `get_notebook`, `list_runs`, `get_run`, `get_run_metrics`, `compare_runs`, `read_artifact`, `list_models`, `get_model`, `list_runtimes`, `recent_activity`.
- **Full keys (`full`, 24 tools):** adds `create_project`, `create_notebook`, `edit_notebook`, `run_cells`, `run_code`, `run_notebook`, `wait_for_run`, `cancel_run`, `annotate_run`, `session_control`, `set_model_stage`, and `undo`.

Connect Claude Code:

```bash
claude mcp add --transport http smartlab http://<server>:8900/mcp --header "Authorization: Bearer slk_your_key"
```

Every agent change is recorded in **Settings → Activity** with the key's name and an **Undo** button for notebook edits, creations, and trashing.

## Apps and CLI

| Client | Where to get it | Notes |
|---|---|---|
| **Web app** | Built into the server at `/app/` | Vanilla ES modules, zero build step, desktop and mobile browsers |
| **Android** | [`SmartLab-android.apk`](https://github.com/OpenVibes/smartlab/releases/latest/download/SmartLab-android.apk) | Kotlin + Jetpack Compose, Android 10+ (API 29). Signed with OpenVibes' release key; enable **Install unknown apps** to sideload. |
| **CLI** | Installed with the Python package (`smartlab`) | Subcommands: `serve`, `demo`, `worker`, `create-key`, `reset-password`, `add-runtime` |

### Roadmap

- Native iOS / iPad and macOS wrapper apps are not built yet; use the web app at `/app/` in Safari or any browser in the meantime.

## Development

No build step for the web UI—CodeMirror is pre-bundled in `smartlab_server/web/app/vendor/`.

```bash
uv venv && uv pip install -e ".[test]"
```

```bash
.venv/bin/pytest
```

### Project layout

```text
smartlab_server/    FastAPI server, SQLite DB, SSH/Colab/Kaggle runners, MCP, and web app (/web/)
  agent/            Single-file worker (worker.py) and notebook helper (smartlab.py)
android/            Native Kotlin + Jetpack Compose Android client (com.openvibes.smartlab)
server/             Dockerfile, docker-compose.yml, .env.example, and deploy.sh
brand/              Icon generator (make-brand.py) and canonical flask assets
site/               Static landing page deployed to GitHub Pages
tests/              End-to-end tests for notebooks, workers, Kaggle bridge, CLI, and MCP
CONTRACT.md         Frozen v1 HTTP and SSE API contract
```

## License

MIT — copyright OpenVibes. See [LICENSE](LICENSE).

<sub>Google Colab, Kaggle, Jupyter, PyTorch, Tailscale, WireGuard, Ollama, Android, Claude, and Codex are trademarks of their respective owners. Smart Lab is not affiliated with or endorsed by any of them.</sub>
