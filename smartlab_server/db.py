"""SQLite storage: one file in the data volume, WAL mode, a connection per thread, a schema version row.

The database holds the index (projects, notebooks, runs, metrics, artifacts, models, runtimes, accounts).
The files themselves (notebooks, executed copies, outputs, model weights) live in the store folder, laid out
so a person can browse it: see store.py.
"""

from __future__ import annotations

import json
import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

SCHEMA_VERSION = 1

SCHEMA = """
CREATE TABLE IF NOT EXISTS schema_version(version INTEGER NOT NULL);

CREATE TABLE IF NOT EXISTS users(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  email TEXT UNIQUE NOT NULL,
  name TEXT NOT NULL DEFAULT '',
  password TEXT,
  role TEXT NOT NULL DEFAULT 'member',            -- owner | member
  created_at REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS tokens(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  kind TEXT NOT NULL,                             -- session | key
  name TEXT NOT NULL DEFAULT '',
  prefix TEXT NOT NULL,
  hash TEXT UNIQUE NOT NULL,
  scope TEXT NOT NULL DEFAULT 'full',             -- full | read
  created_at REAL NOT NULL, last_used_at REAL, expires_at REAL
);

CREATE TABLE IF NOT EXISTS projects(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  slug TEXT UNIQUE NOT NULL,
  name TEXT NOT NULL,
  description TEXT NOT NULL DEFAULT '',
  created_at REAL NOT NULL,
  updated_at REAL NOT NULL,
  archived INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS notebooks(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
  slug TEXT NOT NULL,
  name TEXT NOT NULL,
  rev INTEGER NOT NULL DEFAULT 1,
  runtime_id INTEGER,                             -- last runtime picked for it
  created_at REAL NOT NULL,
  updated_at REAL NOT NULL,
  updated_by TEXT NOT NULL DEFAULT '',
  trashed_at REAL,
  UNIQUE(project_id, slug)
);

CREATE TABLE IF NOT EXISTS runtimes(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  slug TEXT UNIQUE NOT NULL,
  name TEXT NOT NULL,
  kind TEXT NOT NULL,                             -- machine | ssh | colab | kaggle
  config TEXT NOT NULL DEFAULT '{}',              -- JSON; secrets inside are encrypted
  token_hash TEXT,                                -- slw_ worker token (machine, ssh, colab)
  info TEXT NOT NULL DEFAULT '{}',                -- what the worker reported: gpu, python, platform
  last_seen REAL,
  created_at REAL NOT NULL,
  enabled INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE IF NOT EXISTS runs(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  number INTEGER NOT NULL,                        -- per project: #1, #2…
  project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
  notebook_id INTEGER,
  notebook_rev INTEGER,
  runtime_id INTEGER,
  runtime_name TEXT NOT NULL DEFAULT '',
  provider TEXT NOT NULL,                         -- machine | ssh | colab | kaggle
  mode TEXT NOT NULL,                             -- batch | interactive
  status TEXT NOT NULL,                           -- queued | starting | running | succeeded | failed | cancelled | ended
  title TEXT NOT NULL DEFAULT '',
  params TEXT NOT NULL DEFAULT '{}',
  options TEXT NOT NULL DEFAULT '{}',             -- accelerator, datasets, timeout…
  dir TEXT NOT NULL,                              -- relative to the store
  error TEXT,
  external TEXT,                                  -- e.g. the Kaggle kernel ref and URL (JSON)
  progress TEXT NOT NULL DEFAULT '{}',            -- {"cell": i, "cells": n}
  summary TEXT NOT NULL DEFAULT '{}',             -- last value of each metric
  notes TEXT NOT NULL DEFAULT '',
  tags TEXT NOT NULL DEFAULT '[]',
  starred INTEGER NOT NULL DEFAULT 0,
  created_by TEXT NOT NULL DEFAULT '',
  created_at REAL NOT NULL,
  started_at REAL,
  finished_at REAL,
  metric_lines INTEGER NOT NULL DEFAULT 0,        -- lines of metrics.jsonl already read
  UNIQUE(project_id, number)
);
CREATE INDEX IF NOT EXISTS runs_nb ON runs(notebook_id, created_at);
CREATE INDEX IF NOT EXISTS runs_status ON runs(status);

CREATE TABLE IF NOT EXISTS execs(
  id TEXT PRIMARY KEY,                            -- e<run>-<n>
  run_id INTEGER NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
  cell_id TEXT,
  idx INTEGER,                                    -- cell position for batch runs
  code TEXT NOT NULL,
  outputs TEXT NOT NULL DEFAULT '[]',
  status TEXT NOT NULL,                           -- queued | running | ok | error | aborted
  count INTEGER,
  started_at REAL, finished_at REAL,
  created_by TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS execs_run ON execs(run_id);

CREATE TABLE IF NOT EXISTS metrics(
  run_id INTEGER NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
  key TEXT NOT NULL,
  step REAL,
  value REAL,
  t REAL
);
CREATE INDEX IF NOT EXISTS metrics_run ON metrics(run_id, key);

CREATE TABLE IF NOT EXISTS params(
  run_id INTEGER NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
  key TEXT NOT NULL,
  value TEXT,
  PRIMARY KEY(run_id, key)
);

CREATE TABLE IF NOT EXISTS artifacts(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  run_id INTEGER NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
  path TEXT NOT NULL,                             -- relative to the run's outputs folder
  stored TEXT NOT NULL,                           -- relative to the store
  size INTEGER NOT NULL DEFAULT 0,
  mime TEXT NOT NULL DEFAULT '',
  model_version_id INTEGER,
  updated_at REAL NOT NULL,
  UNIQUE(run_id, path)
);

CREATE TABLE IF NOT EXISTS models(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
  name TEXT NOT NULL,
  description TEXT NOT NULL DEFAULT '',
  created_at REAL NOT NULL,
  updated_at REAL NOT NULL,
  UNIQUE(project_id, name)
);

CREATE TABLE IF NOT EXISTS model_versions(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  model_id INTEGER NOT NULL REFERENCES models(id) ON DELETE CASCADE,
  version INTEGER NOT NULL,
  run_id INTEGER,
  dir TEXT NOT NULL,                              -- relative to the store
  size INTEGER NOT NULL DEFAULT 0,
  files TEXT NOT NULL DEFAULT '[]',
  metrics TEXT NOT NULL DEFAULT '{}',
  framework TEXT NOT NULL DEFAULT '',
  note TEXT NOT NULL DEFAULT '',
  stage TEXT NOT NULL DEFAULT '',                 -- '' | candidate | best | archived
  created_at REAL NOT NULL,
  UNIQUE(model_id, version)
);

CREATE TABLE IF NOT EXISTS activity(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  t REAL NOT NULL,
  who TEXT NOT NULL,
  via TEXT NOT NULL,                              -- web | api | mcp | worker | system
  action TEXT NOT NULL,
  target TEXT NOT NULL DEFAULT '',
  detail TEXT NOT NULL DEFAULT '{}',
  undo TEXT                                       -- JSON recipe, NULL when it can't be undone
);
CREATE INDEX IF NOT EXISTS activity_t ON activity(t);

CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY, value TEXT);
"""


class LabError(Exception):
    status = 400

    def __init__(self, detail: str = ""):
        super().__init__(detail)
        self.detail = detail


class Invalid(LabError):
    status = 400


class Unauthorized(LabError):
    status = 401


class Forbidden(LabError):
    status = 403


class NotFound(LabError):
    status = 404


class Conflict(LabError):
    status = 409


class TooLarge(LabError):
    status = 413


class TooMany(LabError):
    status = 429


class Unavailable(LabError):
    status = 503


def iso(ts: float | None) -> str | None:
    if ts is None:
        return None
    return datetime.fromtimestamp(ts, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def jload(v: Any, default: Any = None) -> Any:
    if v is None or v == "":
        return default
    try:
        return json.loads(v)
    except (TypeError, ValueError):
        return default


def jdump(v: Any) -> str:
    return json.dumps(v, ensure_ascii=False, separators=(",", ":"))


class DB:
    def __init__(self, path: Path | str):
        self.path = str(path)
        self._local = threading.local()
        c = sqlite3.connect(self.path, timeout=30)
        c.execute("PRAGMA journal_mode=WAL")
        c.executescript(SCHEMA)
        if c.execute("SELECT version FROM schema_version").fetchone() is None:
            c.execute("INSERT INTO schema_version(version) VALUES(?)", (SCHEMA_VERSION,))
        c.commit()
        c.close()

    def conn(self) -> sqlite3.Connection:
        c = getattr(self._local, "c", None)
        if c is None:
            c = sqlite3.connect(self.path, timeout=30, isolation_level=None, check_same_thread=False)
            c.row_factory = sqlite3.Row
            c.execute("PRAGMA foreign_keys=ON")
            c.execute("PRAGMA synchronous=NORMAL")
            c.execute("PRAGMA busy_timeout=30000")
            self._local.c = c
        return c

    def q(self, sql: str, args: tuple | list | dict = ()) -> list[dict[str, Any]]:
        return [dict(r) for r in self.conn().execute(sql, args).fetchall()]

    def one(self, sql: str, args: tuple | list | dict = ()) -> dict[str, Any] | None:
        r = self.conn().execute(sql, args).fetchone()
        return dict(r) if r else None

    def val(self, sql: str, args: tuple | list | dict = (), default: Any = None) -> Any:
        r = self.conn().execute(sql, args).fetchone()
        return r[0] if r and r[0] is not None else default

    def x(self, sql: str, args: tuple | list | dict = ()) -> sqlite3.Cursor:
        return self.conn().execute(sql, args)

    def many(self, sql: str, rows: list) -> None:
        self.conn().executemany(sql, rows)

    @contextmanager
    def tx(self) -> Iterator[sqlite3.Connection]:
        c = self.conn()
        if c.in_transaction:
            yield c
            return
        c.execute("BEGIN IMMEDIATE")
        try:
            yield c
            c.execute("COMMIT")
        except BaseException:
            c.execute("ROLLBACK")
            raise

    def meta(self, key: str, default: Any = None) -> Any:
        return jload(self.val("SELECT value FROM meta WHERE key=?", (key,)), default)

    def set_meta(self, key: str, value: Any) -> None:
        self.x("INSERT INTO meta(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
               (key, jdump(value)))
