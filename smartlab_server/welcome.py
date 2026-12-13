"""The first project a new lab gets: one notebook that tries every part of Smart Lab in under a minute."""

from __future__ import annotations

from typing import Any

from . import nb as nbf
from .lab import SYSTEM

INTRO = """# Welcome to Smart Lab

Pick **where to run** in the toolbar: a machine running the worker (like this server's GPU), a rented GPU box
over SSH, a Google Colab runtime, or Kaggle. Run cells one by one with **Shift + Enter**, or press **Run as job**
to run the whole notebook as a recorded run.

Whatever a run records with `import smartlab as lab` ends up organised on your server:
`lab.log()` → live charts · `lab.param()` → the run's settings · `lab.save()` / `lab.figure()` → files ·
`lab.save_model()` → a new version in **Models**."""

ENV = """import platform, sys
print("Python", sys.version.split()[0], "·", platform.platform(terse=True))
try:
    import torch
    gpu = torch.cuda.get_device_name(0) if torch.cuda.is_available() else "no CUDA GPU"
    print("torch", torch.__version__, "·", gpu)
except ImportError:
    print("torch isn't installed in this runtime (numpy is enough for this notebook)")"""

PARAMS = """# parameters: "Run as job" can override these
epochs = 60
lr = 1.0"""

TRAIN = """import numpy as np
import smartlab as lab

rng = np.random.default_rng(0)
X = rng.normal(size=(2000, 2))
y = ((X[:, 0] ** 2 + X[:, 1] ** 2) < 1.2).astype(float)          # points inside a circle

def feats(X):
    return np.c_[X, X ** 2, X[:, :1] * X[:, 1:], np.ones(len(X))]

F, w = feats(X), np.zeros(6)
lab.param(epochs=epochs, lr=lr, model="logistic on quadratic features")
for epoch in range(epochs):
    p = 1 / (1 + np.exp(-F @ w))
    w -= lr * F.T @ (p - y) / len(y)
    loss = -np.mean(y * np.log(p + 1e-9) + (1 - y) * np.log(1 - p + 1e-9))
    acc = np.mean((p > 0.5) == y)
    lab.log(step=epoch, loss=loss, acc=acc)
print(f"loss {loss:.3f} · accuracy {acc:.1%}")"""

PLOT = """import matplotlib.pyplot as plt

xx, yy = np.meshgrid(np.linspace(-3, 3, 200), np.linspace(-3, 3, 200))
zz = (1 / (1 + np.exp(-feats(np.c_[xx.ravel(), yy.ravel()]) @ w))).reshape(xx.shape)
fig, ax = plt.subplots(figsize=(4.5, 4.5))
ax.contourf(xx, yy, zz, levels=20, cmap="Oranges")
ax.scatter(X[:400, 0], X[:400, 1], c=y[:400], s=5, cmap="Greys", edgecolors="none")
ax.set_title("What the model learned")
lab.figure(fig, "boundary.png")
plt.show()"""

SAVE = """lab.save_model({"w": w.tolist(), "features": "x, y, x², y², xy, 1"}, "circle-classifier",
               metrics={"acc": acc, "loss": loss})
lab.note(f"welcome run: {acc:.1%} accuracy after {epochs} epochs")
print("Saved. Open Runs and Models to see this run's charts, files and the new model version.")"""


def welcome_doc() -> dict[str, Any]:
    cells = [nbf.new_cell("markdown", INTRO), nbf.new_cell("code", ENV)]
    p = nbf.new_cell("code", PARAMS)
    p["metadata"] = {"tags": ["parameters"]}
    cells += [p, nbf.new_cell("code", TRAIN), nbf.new_cell("code", PLOT), nbf.new_cell("code", SAVE)]
    return nbf.normalize({"cells": cells})


def seed(app: Any) -> None:
    lab = app.state.lab
    if lab.db.val("SELECT COUNT(*) FROM projects", default=0):
        return
    lab.create_project("Getting started", "A first notebook that tries every part of Smart Lab.", SYSTEM)
    lab.create_nb("getting-started", "Welcome to Smart Lab", welcome_doc(), SYSTEM)
