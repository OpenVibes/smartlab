"""A throwaway demo lab with made-up projects, runs, metrics and models, for screenshots and layout checks.

    smartlab demo --port 8901       # sign in as demo@example.com / demo-password-1

Nothing in it is real: the runtimes are fake (one of them pretends to be online with a moving GPU load).
"""

from __future__ import annotations

import asyncio
import json
import math
import random
import tempfile
import time
from pathlib import Path
from typing import Any

from . import nb as nbf
from .lab import SYSTEM, Actor
from .welcome import welcome_doc

EMAIL, PASSWORD = "demo@example.com", "demo-password-1"


def _curve(n: int, start: float, end: float, noise: float, seed: int) -> list[float]:
    rnd = random.Random(seed)
    return [end + (start - end) * math.exp(-4 * i / n) + rnd.uniform(-noise, noise) for i in range(n)]


def _run(app: Any, nb_id: int, runtime: dict, status: str, params: dict, epochs: int, seed: int,
         ago_h: float, minutes: float, acc_end: float, model: str | None = None, error: str | None = None,
         title: str = "", notes: str = "") -> int:
    lab, hub = app.state.lab, app.state.hub
    n, doc = lab.read_nb(nb_id)
    run = lab.create_run(project_id=n["project_id"], notebook_id=n["id"], notebook_rev=n["rev"],
                         runtime={"id": runtime["id"], "name": runtime["name"], "kind": runtime["kind"],
                                  "slug": runtime["slug"]}, mode="batch", actor=Actor("demo", "web"),
                         params=params, options={"accelerator": "gpu-t4"} if runtime["kind"] == "kaggle" else {},
                         title=title, source=doc)
    rid = run["id"]
    out = lab.out_dir(rid)
    meta = out / ".smartlab"
    meta.mkdir(parents=True, exist_ok=True)
    done = epochs if status != "running" else epochs // 2
    loss = _curve(epochs, 2.3, 0.18 + (1 - acc_end), 0.04, seed)
    vloss = _curve(epochs, 2.4, 0.3 + (1 - acc_end) * 1.3, 0.06, seed + 1)
    acc = [1 - x / 2.6 for x in _curve(epochs, 2.3, 2.6 * (1 - acc_end), 0.03, seed + 2)]
    t0 = time.time() - ago_h * 3600
    with (meta / "metrics.jsonl").open("w") as f:
        for i in range(done):
            f.write(json.dumps({"loss": loss[i], "val_loss": vloss[i], "val_acc": acc[i], "lr": params.get("lr", 0.001) *
                                (0.5 * (1 + math.cos(math.pi * i / epochs))), "_step": i, "_t": t0 + i * 30}) + "\n")
    (meta / "params.jsonl").write_text(json.dumps({**params, "optimizer": "adamw", "seed": seed}) + "\n")
    (out / "predictions.csv").write_text("id,label,pred,confidence\n" + "".join(
        f"{i},{i % 10},{(i * 7) % 10 if i % 9 == 0 else i % 10},{0.6 + (i % 40) / 100:.2f}\n" for i in range(400)))
    (out / "report.md").write_text(f"# Run summary\n\nvalidation accuracy **{acc[done - 1]:.3f}** after {done} epochs.\n")
    if model and status == "succeeded":
        mdir = out / "models" / model
        mdir.mkdir(parents=True, exist_ok=True)
        (mdir / "model.pt").write_bytes(random.Random(seed).randbytes(180_000 + seed * 1000))
        (mdir / "config.json").write_text(json.dumps({"arch": params.get("arch", "resnet18"), "classes": 10}))
        (meta / "models.jsonl").write_text(json.dumps({"name": model, "dir": f"models/{model}", "framework": "torch",
                                                       "metrics": {"val_acc": acc[-1], "val_loss": vloss[-1]}}) + "\n")
    for f in sorted(out.rglob("*")):
        if f.is_file() and not f.is_relative_to(meta) and "models" not in f.parts:
            lab.index_artifact(rid, str(f.relative_to(out)))
    lab.ingest_meta(rid, ".smartlab/metrics.jsonl")
    lab.ingest_meta(rid, ".smartlab/params.jsonl")
    # executed copy with plausible outputs
    cells = {}
    for i, c in enumerate([c for c in doc["cells"] if c["cell_type"] == "code"]):
        text = ["Python 3.12.3 · Linux-6.8-x86_64\ntorch 2.7.0 · Tesla T4\n", "",
                "".join(f"epoch {e:3d}  loss {loss[e]:.3f}  val_acc {acc[e]:.3f}\n" for e in range(0, done, max(1, done // 8)))]
        outs = [{"output_type": "stream", "name": "stdout", "text": text[i % len(text)]}] if text[i % len(text)] else []
        cells[c["id"]] = (outs, i + 1)
        lab.add_exec(rid, f"r{rid}-c{i}", c["source"], c["id"], i, SYSTEM)
        lab.finish_exec(f"r{rid}-c{i}", "error" if error and i == 2 else "ok", outs, i + 1, t0, t0 + minutes * 60 / 5)
    lab.write_executed(rid, cells)
    lab.set_run(rid, "running", progress={"cell": 2, "cells": 5})
    if status != "running":
        lab.set_run(rid, status, error=error, progress={"cell": 5, "cells": 5})
    lab.db.x("UPDATE runs SET created_at=?, started_at=?, finished_at=?, notes=? WHERE id=?",
             (t0 - 40, t0, None if status == "running" else t0 + minutes * 60, notes, rid))
    if runtime["kind"] == "kaggle":
        lab.set_run(rid, external={"kernel": "you/smartlab-vision-resnet", "url": "https://www.kaggle.com/code/you/smartlab-vision-resnet"})
    return rid


def build(app: Any) -> None:
    lab, hub, auth = app.state.lab, app.state.hub, app.state.auth
    auth.register(EMAIL, PASSWORD, "Sam")
    from .welcome import seed  # noqa: PLC0415

    seed(app)
    a = Actor("Sam", "web")
    ws = hub.create("Workstation", "machine", {"description": "RTX 4090 under the desk"}, a)
    box = hub.create("A100 box", "ssh", {"host": "gpu-box.example.com", "user": "ubuntu", "python": "python3"}, a)
    hub.create("Colab", "colab", {}, a)
    kg = hub.create("Kaggle", "kaggle", {"token": "KGAT_demo_not_a_real_token", "accelerator": "gpu-t4"}, a)
    lab.db.x("UPDATE runtimes SET info=? WHERE id=?", (json.dumps({
        "hostname": "workstation", "platform": "Linux 6.8 x86_64", "python": "3.12.3", "kernel_python": "Python 3.12.3",
        "gpus": [{"name": "NVIDIA GeForce RTX 4090", "mem_mb": 24564}], "cpu": 32, "ram_gb": 64,
        "packages": {"torch": "2.7.0", "numpy": "2.2.1", "pandas": "2.2.3", "scikit-learn": "1.6.0",
                     "transformers": "4.52.0"}, "cuda": "12.8", "worker": "0.1.0"}), ws["id"]))
    lab.db.x("UPDATE runtimes SET info=?, last_seen=? WHERE id=?", (json.dumps({
        "hostname": "gpu-box", "gpus": [{"name": "NVIDIA A100-SXM4-80GB", "mem_mb": 81920}], "cpu": 30, "ram_gb": 200,
        "python": "3.11.9", "packages": {"torch": "2.6.0"}}), time.time() - 7200, box["id"]))
    lab.db.x("UPDATE runtimes SET config=json_set(config,'$.username','you') WHERE id=?", (kg["id"],))

    vis = lab.create_project("Vision baselines", "ResNet and ViT baselines on CIFAR-10 before the paper runs.", a)
    nb1 = lab.create_nb(vis["slug"], "resnet-cifar10", nbf.from_script(RESNET), a)
    nb2 = lab.create_nb(vis["slug"], "augmentation-sweep", nbf.from_script(AUG), a)
    tab = lab.create_project("Churn model", "Gradient boosting on the subscription data.", a)
    nb3 = lab.create_nb(tab["slug"], "xgboost-tuning", nbf.from_script(XGB), a)
    lab.create_nb(tab["slug"], "feature-importance", welcome_doc(), a)

    wsr = hub.row(ws["id"])
    kgr = hub.row(kg["id"])
    boxr = hub.row(box["id"])
    _run(app, nb1["id"], kgr, "succeeded", {"arch": "resnet18", "lr": 0.001, "epochs": 30}, 30, 1, 30, 41, 0.912,
         "resnet18-cifar10", title="baseline", notes="- clean baseline, no aug")
    _run(app, nb1["id"], boxr, "succeeded", {"arch": "resnet50", "lr": 0.0008, "epochs": 40}, 40, 2, 20, 26, 0.938,
         "resnet18-cifar10", title="resnet50, cosine")
    _run(app, nb2["id"], wsr, "failed", {"aug": "randaugment", "lr": 0.003, "epochs": 30}, 30, 3, 9, 6, 0.80,
         error="Cell 3 raised an error.", title="randaugment m=15")
    _run(app, nb2["id"], wsr, "succeeded", {"aug": "trivialaugment", "lr": 0.001, "epochs": 30}, 30, 4, 5, 18, 0.944,
         "resnet18-cifar10", title="trivialaugment", notes="- best so far; promote")
    _run(app, nb3["id"], wsr, "succeeded", {"max_depth": 6, "eta": 0.1, "rounds": 400}, 40, 5, 3, 4, 0.87,
         "churn-xgb", title="depth 6")
    _run(app, nb1["id"], wsr, "running", {"arch": "vit-small", "lr": 0.0005, "epochs": 60}, 60, 6, 0.4, 0, 0.95,
         title="ViT-S warm-up")
    m = lab.model("resnet18-cifar10")
    best = max(m["all_versions"], key=lambda v: v["metrics"].get("val_acc", 0))
    lab.update_version(best["id"], a, stage="best", note="trivialaugment run")
    app.state.demo_runtime = ws["id"]


async def tick(app: Any) -> None:
    hub = app.state.hub
    t = 0
    while True:
        rid = getattr(app.state, "demo_runtime", None)
        if rid:
            live = hub.L(rid)
            live.last_seen = time.time()
            t += 1
            live.stats = {"gpu_util": 62 + 30 * math.sin(t / 3), "gpu_mem_used": 14200 + 900 * math.sin(t / 5),
                          "gpu_mem_total": 24564, "gpu_temp": 64, "cpu": 23.0, "ram_used": 21.4, "ram_total": 62.7,
                          "load": 7.4, "disk_free": 812}
            hub.lab.emit("stats", runtime=rid, stats=live.stats)
        await asyncio.sleep(3)


def run_demo(host: str, port: int) -> int:
    import uvicorn

    from .app import create_app
    from .config import Settings

    tmp = Path(tempfile.mkdtemp(prefix="smartlab-demo-"))
    st = Settings(data=tmp, store=tmp / "store", port=port, registration="closed", demo=True, ai=False)
    app = create_app(st)
    build(app)
    print(f"Smart Lab demo on http://{host}:{port}/app/  ·  {EMAIL} / {PASSWORD}  ·  data in {tmp}")
    uvicorn.run(app, host=host, port=port, log_level="warning")
    return 0


RESNET = '''# %% [markdown]
# # ResNet on CIFAR-10
# Baseline before the augmentation study.
# %% tags=["parameters"]
arch = "resnet18"
lr = 1e-3
epochs = 30
# %%
import torch, torchvision
import smartlab as lab
device = "cuda" if torch.cuda.is_available() else "cpu"
print(torch.__version__, device)
# %%
model = getattr(torchvision.models, arch)(num_classes=10).to(device)
opt = torch.optim.AdamW(model.parameters(), lr=lr)
sched = torch.optim.lr_scheduler.CosineAnnealingLR(opt, epochs)
for epoch in range(epochs):
    loss = train_one_epoch(model, opt)
    val_loss, val_acc = evaluate(model)
    lab.log(step=epoch, loss=loss, val_loss=val_loss, val_acc=val_acc, lr=sched.get_last_lr()[0])
    sched.step()
# %%
lab.save_model(model, "resnet18-cifar10", metrics={"val_acc": val_acc})
'''

AUG = '''# %% [markdown]
# # Augmentation sweep
# %%
import smartlab as lab
policy = "trivialaugment"
# %%
train(policy)
'''

XGB = '''# %%
import pandas as pd, xgboost as xgb
import smartlab as lab
df = pd.read_parquet("/data/churn.parquet")
# %%
model = xgb.train({"max_depth": 6, "eta": 0.1}, dtrain, 400)
lab.save_model(model, "churn-xgb")
'''
