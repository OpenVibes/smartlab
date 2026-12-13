"""smartlab: record what a notebook does, from any runtime (your PC, a rented GPU, Colab, Kaggle).

    import smartlab as lab

    lab.param(lr=3e-4, batch_size=64)            # hyper-parameters of this run
    for step in range(100):
        lab.log(step=step, loss=loss, acc=acc)   # metrics: charted live in Smart Lab
    lab.save("confusion.png")                    # any file or folder → the run's outputs
    lab.figure(fig, "curves.png")                # a matplotlib figure
    lab.save_model(model, "resnet18-cifar")      # torch / sklearn / keras / a path → the model registry
    lab.note("cosine schedule helped")

Everything goes to $SMARTLAB_OUT (./outputs when you run the notebook outside Smart Lab), and Smart Lab
collects it. Only the standard library is needed; nothing here talks to the network.
"""

from __future__ import annotations

import json
import math
import os
import pickle
import shutil
import threading
import time

__all__ = ["log", "param", "save", "figure", "save_model", "note", "path", "params", "run_id", "out_dir"]

out_dir = os.path.abspath(os.environ.get("SMARTLAB_OUT") or "outputs")
run_id = os.environ.get("SMARTLAB_RUN", "")
runtime = os.environ.get("SMARTLAB_RUNTIME", "")
try:
    params = json.loads(os.environ.get("SMARTLAB_PARAMS") or "{}")
except ValueError:
    params = {}

_meta = os.environ.get("SMARTLAB_META") or os.path.join(out_dir, ".smartlab")
_lock = threading.Lock()
_steps: dict = {}


def _append(name: str, obj: dict) -> None:
    os.makedirs(_meta, exist_ok=True)
    with _lock, open(os.path.join(_meta, name), "a", encoding="utf-8") as f:
        f.write(json.dumps(obj, default=str) + "\n")


def _num(v):
    if hasattr(v, "item"):            # torch / numpy scalars
        try:
            v = v.item()
        except Exception:  # noqa: BLE001
            pass
    if isinstance(v, bool):
        return float(v)
    if isinstance(v, (int, float)):
        return float(v) if math.isfinite(float(v)) else None
    try:
        f = float(v)
        return f if math.isfinite(f) else None
    except (TypeError, ValueError):
        return None


def log(step=None, **metrics) -> None:
    """Log numbers for this run, e.g. lab.log(step=epoch, loss=0.42, val_acc=0.91)."""
    row = {}
    for k, v in metrics.items():
        n = _num(v)
        if n is not None:
            row[str(k)] = n
    if not row:
        return
    if step is None:
        key = tuple(sorted(row))
        step = _steps.get(key, 0)
        _steps[key] = step + 1
    row["_step"] = _num(step)
    row["_t"] = time.time()
    _append("metrics.jsonl", row)


def param(**values) -> None:
    """Record hyper-parameters, e.g. lab.param(lr=1e-3, model="resnet18")."""
    _append("params.jsonl", values)


def note(text: str) -> None:
    """A line for the run's notes."""
    _append("notes.jsonl", {"text": str(text), "t": time.time()})


def path(name: str) -> str:
    """A path inside the outputs folder to write to directly: open(lab.path("preds.csv"), "w")."""
    p = os.path.join(out_dir, name)
    os.makedirs(os.path.dirname(p) or out_dir, exist_ok=True)
    return p


def save(src: str, name: str | None = None) -> str:
    """Copy a file or folder into the run's outputs (no copy when it is already there)."""
    src = os.path.abspath(src)
    if src == out_dir or src.startswith(out_dir + os.sep):
        return src
    dst = path(name or os.path.basename(src.rstrip(os.sep)))
    if os.path.isdir(src):
        shutil.copytree(src, dst, dirs_exist_ok=True)
    else:
        shutil.copy2(src, dst)
    return dst


def figure(fig=None, name: str = "figure.png", dpi: int = 144) -> str:
    """Save a matplotlib figure (the current one by default) as an output."""
    if fig is None:
        import matplotlib.pyplot as plt  # noqa: PLC0415

        fig = plt.gcf()
    dst = path(name)
    fig.savefig(dst, dpi=dpi, bbox_inches="tight")
    return dst


def save_model(model, name: str, metrics: dict | None = None, note: str = "", framework: str = "") -> str:
    """Save a model as a new version in Smart Lab's registry.

    `model` can be a path (file or folder), a torch module (state_dict is saved), a Keras model, a Hugging
    Face model/pipeline (save_pretrained), or any picklable object (scikit-learn, xgboost…)."""
    safe = "".join(ch if ch.isalnum() or ch in "-_." else "-" for ch in str(name)).strip("-.") or "model"
    folder = os.path.join(out_dir, "models", safe)
    os.makedirs(folder, exist_ok=True)
    fw = framework
    if isinstance(model, (str, os.PathLike)):
        src = os.fspath(model)
        if os.path.isdir(src):
            shutil.copytree(src, folder, dirs_exist_ok=True)
        else:
            shutil.copy2(src, os.path.join(folder, os.path.basename(src)))
        fw = fw or "files"
    elif hasattr(model, "save_pretrained"):
        model.save_pretrained(folder)
        fw = fw or "transformers"
    elif hasattr(model, "state_dict") and "torch" in type(model).__module__ + str(type(model).__mro__):
        import torch  # noqa: PLC0415

        torch.save(model.state_dict(), os.path.join(folder, "model.pt"))
        fw = fw or "torch"
    elif hasattr(model, "save") and "keras" in type(model).__module__:
        model.save(os.path.join(folder, "model.keras"))
        fw = fw or "keras"
    else:
        try:
            import joblib  # noqa: PLC0415

            joblib.dump(model, os.path.join(folder, "model.joblib"))
            fw = fw or "joblib"
        except ImportError:
            with open(os.path.join(folder, "model.pkl"), "wb") as f:
                pickle.dump(model, f)
            fw = fw or "pickle"
    clean = {}
    for k, v in (metrics or {}).items():
        n = _num(v)
        if n is not None:
            clean[str(k)] = n
    _append("models.jsonl", {"name": safe, "dir": f"models/{safe}", "metrics": clean, "note": note,
                             "framework": fw, "t": time.time()})
    return folder


def _banner() -> str:
    where = f" on {runtime}" if runtime else ""
    return f"Smart Lab run {run_id}{where}: outputs go to {out_dir}" if run_id else f"outputs go to {out_dir}"
