"""Stands in for smartlab_server.kaggle_bridge in tests: no network, canned Kaggle answers."""
import json
import os
import sys
from pathlib import Path

STATE = Path(sys.argv[1])


def main():
    req = json.load(sys.stdin)
    st = json.loads(STATE.read_text()) if STATE.exists() else {"polls": 0}
    op = req["op"]
    if os.environ.get("KAGGLE_API_TOKEN") != "KGAT_test":
        out = {"error": "Kaggle refused the token."}
    elif op == "whoami":
        out = {"username": "tester"}
    elif op == "push":
        meta = json.loads((Path(req["folder"]) / "kernel-metadata.json").read_text())
        st["meta"] = meta
        st["script"] = (Path(req["folder"]) / meta["code_file"]).read_text()
        out = {"ref": meta["id"], "url": "https://www.kaggle.com/code/" + meta["id"], "version": 3}
    elif op == "status":
        st["polls"] += 1
        out = {"status": "KernelWorkerStatus.RUNNING" if st["polls"] < 3 else "KernelWorkerStatus.COMPLETE", "failure": ""}
    elif op == "output":
        p = Path(req["path"])
        (p / "smartlab_meta").mkdir(parents=True, exist_ok=True)
        (p / "smartlab_meta" / "metrics.jsonl").write_text('{"loss": 0.5, "_step": 0}\n{"loss": 0.25, "_step": 1}\n')
        (p / "smartlab_meta" / "progress.json").write_text('{"cell": 1, "cells": 2, "state": "running"}')
        nb = {"cells": [{"id": "c1", "cell_type": "code", "source": "print(1)", "metadata": {}, "execution_count": 1,
                         "outputs": [{"output_type": "stream", "name": "stdout", "text": "1\n"}]}],
              "metadata": {}, "nbformat": 4, "nbformat_minor": 5}
        (p / "smartlab_executed.ipynb").write_text(json.dumps(nb))
        if not req.get("pattern"):
            (p / "submission.csv").write_text("id,y\n1,0\n")
            (p / "models" / "kg").mkdir(parents=True)
            (p / "models" / "kg" / "w.bin").write_bytes(b"\x00" * 10)
            (p / "smartlab_meta" / "models.jsonl").write_text('{"name": "kg", "dir": "models/kg", "framework": "files"}\n')
            (p / "tester-kernel.log").write_text(json.dumps([{"stream_name": "stdout", "data": "[smartlab] cell 1/1 done\n"}]))
        out = {"files": [str(x) for x in p.rglob("*") if x.is_file()]}
    else:
        out = {"error": "?"}
    STATE.write_text(json.dumps(st))
    print(json.dumps(out))


main()
