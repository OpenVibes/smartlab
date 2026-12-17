"""Runs the script Smart Lab pushes to Kaggle, for real, on a notebook as it is stored on disk
(cell sources as lists of lines). nbclient needs strings: `nbformat.from_dict` left them as lists and
every Kaggle run failed with "'list' object has no attribute 'strip'"."""

import base64
import json
import os
import subprocess
import sys

import pytest

from smartlab_server import kaggle


def test_runner_executes_a_notebook_with_list_sources(tmp_path):
    pytest.importorskip("nbclient")
    pytest.importorskip("nbformat")
    pytest.importorskip("ipykernel")
    nb = {"nbformat": 4, "nbformat_minor": 5, "metadata": {},
          "cells": [{"cell_type": "code", "id": "a", "metadata": {}, "execution_count": None, "outputs": [],
                     "source": ["x = 6 * 7\n", "print(x)\n"]},
                    {"cell_type": "markdown", "id": "b", "metadata": {}, "source": ["# done\n"]}]}
    script = (kaggle.RUNNER.replace("__NB__", base64.b64encode(json.dumps(nb).encode()).decode())
              .replace("__HELPER__", base64.b64encode(b"").decode())
              .replace("__META__", kaggle.META).replace("__EXECUTED__", kaggle.EXECUTED)
              .replace("__RUN__", "1").replace("__PARAMS__", json.dumps("{}")))
    (tmp_path / "run.py").write_text(script)
    p = subprocess.run([sys.executable, "run.py"], cwd=tmp_path, capture_output=True, text=True, timeout=180,
                       env=dict(os.environ, HOME=str(tmp_path)))
    assert p.returncode == 0, p.stdout[-2000:] + p.stderr[-2000:]
    out = json.loads((tmp_path / kaggle.EXECUTED).read_text())
    texts = "".join("".join(o.get("text", "")) for o in out["cells"][0]["outputs"])
    assert "42" in texts
    prog = json.loads((tmp_path / kaggle.META / "progress.json").read_text())
    assert prog["state"] == "succeeded"
