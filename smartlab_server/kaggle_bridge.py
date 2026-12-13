"""Talks to Kaggle with the official `kaggle` package, in its own process so each runtime's token stays in
that process's environment. Reads one JSON request on stdin, prints one JSON answer.

    {"op": "whoami"} | {"op": "push", "folder": …, "acc": …} | {"op": "status", "kernel": "owner/slug"}
    {"op": "output", "kernel": …, "path": …, "pattern": …} | {"op": "logs", "kernel": …}
"""

from __future__ import annotations

import contextlib
import io
import json
import sys


def main() -> None:
    req = json.load(sys.stdin)
    noise = io.StringIO()
    try:
        with contextlib.redirect_stdout(noise):
            from kaggle.api.kaggle_api_extended import KaggleApi  # noqa: PLC0415

            api = KaggleApi()
            api.authenticate()
            out = handle(api, req)
    except BaseException as e:  # noqa: BLE001 - SystemExit from failed auth too
        msg = str(e) or type(e).__name__
        if "401" in msg or "Unauthorized" in msg or "credentials" in msg.lower():
            msg = "Kaggle refused the token. Make a new one at kaggle.com/settings (API → Generate New Token)."
        out = {"error": msg[:2000], "log": noise.getvalue()[-2000:]}
    sys.stdout.write(json.dumps(out, default=str))


def handle(api, req: dict) -> dict:  # type: ignore[no-untyped-def]
    op = req.get("op")
    if op == "whoami":
        return {"username": api.config_values.get("username") or ""}
    if op == "push":
        r = api.kernels_push(req["folder"], acc=req.get("acc") or None)
        if r is None:
            return {"error": "Kaggle didn't accept the push."}
        if getattr(r, "error", None):
            return {"error": r.error}
        return {"ref": getattr(r, "ref", ""), "url": getattr(r, "url", ""),
                "version": getattr(r, "version_number", None) or getattr(r, "versionNumber", None)}
    if op == "status":
        r = api.kernels_status(req["kernel"])
        return {"status": str(getattr(r, "status", "")), "failure": getattr(r, "failure_message", "") or ""}
    if op == "output":
        # it follows next-page tokens itself and also writes <slug>.log next to the files
        got = api.kernels_output(req["kernel"], req["path"], file_pattern=req.get("pattern") or None,
                                 force=True, quiet=True, page_size=200)
        files = got[0] if isinstance(got, tuple) else got
        return {"files": list(files or [])}
    if op == "logs":
        return {"log": api.kernels_logs(req["kernel"]) or ""}
    return {"error": f"unknown op {op!r}"}


if __name__ == "__main__":
    main()
