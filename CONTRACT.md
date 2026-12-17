# Smart Lab API contract (v1)

Frozen for clients (web, Android, iOS): fields may be **added**, never renamed or removed. All JSON. Times are
ISO 8601 UTC strings (`2026-12-13T10:00:00Z`). Errors: HTTP status + `{"detail": "human sentence"}`.

## Auth

- `GET /api/v1/auth/state` → `{needs_owner, registration_open}` (no auth).
- `POST /api/v1/auth/register {email, password, name?}` / `POST /api/v1/auth/login {email, password, device?}` →
  `{token: "sls_…", user: {id, email, name, role}}`. Also sets cookie `sls`.
- Clients send `Authorization: Bearer <sls_… or slk_…>`. Cookie auth (the web app) must add `X-SmartLab: 1` on writes.
- `POST /api/v1/auth/logout`, `GET /api/v1/auth/me`, `GET/POST/DELETE /api/v1/keys` (`{name, scope: full|read}` → `{token}` once).
- Health (no auth): `GET /api/v1/health` → `{app: "smartlab", version, ok}`.

## Objects

**Project** `{id, slug, name, description, notebooks, runs, models, folder, created_at, updated_at}`

**Notebook** `{id, slug, name, rev, project: {id, slug, name}, runtime_id, updated_at, updated_by, file,
last_run: {id, number, status, provider, runtime, at} | null}`

**Doc** (a Jupyter nbformat 4.5 notebook, sources as one string):
`{cells: [{id, cell_type: code|markdown|raw, source, metadata, outputs?, execution_count?}], metadata, nbformat, nbformat_minor}`.
Outputs are standard Jupyter outputs: `stream {name, text}`, `display_data|execute_result {data: {mime: value}, metadata}`,
`error {ename, evalue, traceback[]}` (traceback has ANSI colour codes).

**Runtime** `{id, slug, name, kind: machine|ssh|colab|kaggle, state: ready|busy|offline|waiting|connecting|failed|needs key,
online, interactive, config, info: {hostname, platform, python, gpus: [{name, mem_mb}], cpu, ram_gb, packages: {pkg: ver}, cuda},
stats: {gpu_util, gpu_mem_used, gpu_mem_total, gpu_temp, cpu, ram_used, ram_total, load, disk_free}, last_seen, sessions, active_runs, enabled, error?}` (`error`: why an SSH runtime is offline).
Secrets in `config` come back as `null` with a `<field>_hint` (`"…abcd"`).

**Run** `{id, number, title, project: {id, slug, name}, notebook: {id, name, rev} | null, runtime: {id, name, kind},
mode: batch|interactive, status: queued|starting|running|succeeded|failed|cancelled|ended, error, params, options,
summary: {metric: last value}, progress: {cell, cells}, external: {kernel, url, version} | null, notes, tags, starred,
created_by, created_at, started_at, finished_at, duration_s, folder}`.
`GET /runs/{id}` adds `artifacts: [Artifact]`, `metric_keys: []`, `logged_params: {}`, `models: [{name, version, id, model_id}]`.

**Artifact** `{id, path, size, mime, updated_at, model_version_id, file}`

**Exec** (one cell execution; `id` is a string) `{id, cell_id, index, code, outputs, status: queued|running|ok|error|aborted, count, started_at, finished_at, seconds}`

**Model** `{id, name, description, project: {id, slug, name}, versions, size, updated_at, latest: Version}`; `GET /models/{ref}` adds `all_versions`.
**Version** `{id, version, run_id, run: {number, runtime, kind}, size, files: [{path, size}], metrics, framework, note,
stage: ""|candidate|best|archived, created_at, folder}`

## Endpoints (all under `/api/v1`)

| | |
|---|---|
| `GET /overview` | `{counts: {projects, notebooks, runs, active, models, bytes}, disk, ai, runtimes, recent_runs, server}` |
| `GET/POST /projects`, `PATCH /projects/{ref}` | `{projects}` / `{project}` |
| `GET /notebooks?project=&trashed=` | `{notebooks}` |
| `POST /notebooks {project, name, cells?|notebook?|script?}` | `{notebook}` |
| `POST /notebooks/import` (multipart `project`, `file` .ipynb/.py) | `{notebook}` |
| `GET /notebooks/{ref}` | `{notebook, doc, sessions: [Session], live: {cell_id: Exec}}` |
| `PUT /notebooks/{ref} {cells, rev}` | `{rev, changed}`; 409 when `rev` is stale. Cells without `outputs` keep the server's. |
| `PATCH /notebooks/{ref} {name?, runtime_id?}`, `DELETE` (trash), `POST /notebooks/{id}/restore` | |
| `GET /notebooks/{ref}/download` | the .ipynb |
| `GET /notebooks/{ref}/checkpoints`, `…/checkpoints/{rev}`, `POST …/checkpoints/{rev}/restore` | |
| `POST /notebooks/{ref}/exec {runtime, code, cell_id?}` | `{exec, session}` (starts a kernel if needed) |
| `POST /notebooks/{ref}/session {runtime, op: start|interrupt|restart|stop}` | `{session}` |
| `POST /notebooks/{ref}/complete {runtime, code, cursor}` | `{matches, start, end}` |
| `GET /notebooks/{ref}/vars?runtime=` | `{vars: [{name, type, shape, dtype, device, value}]}` |
| `POST /notebooks/{ref}/runs {runtime, params?, options?: {accelerator, datasets, internet, continue_on_error}, title?}` | `{run}` |
| `GET /runs?project=&notebook=&status=(active|…)&runtime=&mode=&q=&limit=&starred=` | `{runs}` |
| `GET /runs/{id}`, `PATCH {notes?, tags?, starred?, title?}`, `DELETE`, `POST /runs/{id}/cancel`, `POST /runs/{id}/rerun {runtime?, params?}` | `{run}` |
| `GET /runs/{id}/execs` | `{execs}` |
| `GET /runs/{id}/notebook` | `{doc}` (executed copy) |
| `GET /runs/{id}/metrics?keys=a,b` | `{metrics: {key: [[step, value], …]}}` |
| `GET /runs/{id}/files/{path}?download=1` | the file |
| `GET /runs/{id}/log` | text (Kaggle log or session journal) |
| `GET /compare?runs=1,2,3` | `{runs, metric_keys, best: {metric: run_id}, param_keys, series: {run_id: metrics}}` |
| `GET /models?project=`, `GET /models/{ref}`, `PATCH /models/versions/{id} {stage?, note?}` | `{models}` / `{model}` / `{version}` |
| `GET /models/versions/{id}/download` (zip), `…/files/{path}` | |
| `GET /runtimes` | `{runtimes, accelerators, colab_accelerators, server}` |
| `POST /runtimes {name, kind, config}` (owner) | `{runtime}` (+ `worker_token` once, `public_key` for ssh) |
| `PATCH/DELETE /runtimes/{ref}`, `POST …/token`, `…/connect`, `…/disconnect`, `…/test`, `…/colab-cell`, `GET …/log`, `GET /ssh-key` | |
| `POST /runtimes/{ref}/google/start` (owner, Colab in mode `api`) | `{url}`: Google's consent page; it shows a code |
| `POST /runtimes/{ref}/google/finish {code}`, `POST …/google/forget` (owner) | `{runtime}` |
| `GET /ai`, `POST /ai/explain {code, error, context[]}` → `{explanation, fix}`, `POST /ai/write {ask, context[]}` → `{code}` | |
| `GET /activity?limit=&before=`, `POST /activity/{id}/undo` | |
| `GET /stream` | Server-Sent Events, below |

**Session** `{id, runtime_id, run_id, notebook_id, mode, state: starting|idle|busy|dead, running: [Exec without outputs]}`

## Live events (`GET /api/v1/stream`, SSE `data: {json}`)

`{type: "run", run}` · `{type: "exec", exec}` (no outputs) · `{type: "output", exec, cell_id, notebook_id, run, outputs, total}`
(the cell's outputs so far; the last 50 when longer) · `{type: "session", session}` · `{type: "metrics", run, rows: [{key, step, value}]}`
· `{type: "stats", runtime, stats}` · `{type: "notebook", id, rev, by, via}` (sources changed elsewhere) · `{type: "runtimes"}` ·
`{type: "notebooks", project}` · `{type: "projects"}` · `{type: "models"}` · `{type: "artifact", run, path}` · `{type: "activity", …}` ·
`{type: "run_deleted", id}` · `{type: "execs", run}`.

## Colab through Google's API

A `colab` runtime has `config.mode`: `cell` (the bootstrap cell, interactive, the default for older runtimes) or `api`
(jobs only, `interactive: false`). In mode `api`, `config` adds `accelerator` (default for jobs), `account` (the Google
email) and `google: null` + `google_hint: "signed in"` once signed in; `state` is `needs key` until then. A run's
`options.accelerator` is one of `cpu`, `gpu-t4`, `gpu-l4`, `gpu-g4`, `gpu-a100`, `gpu-h100`, `tpu-v5e1`, `tpu-v6e1`, and
its `external` is `{session, accelerator, started}`. `GET /runs/{id}/log` gives the runner's log.

## Kaggle accelerators

`cpu`, `gpu-t4` (Kaggle's GPU, NvidiaTeslaT4), `tpu-v5e` (TpuV5E8).
