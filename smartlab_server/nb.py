"""Jupyter notebook (nbformat 4.5) helpers without the nbformat package.

In the API a cell's `source` is one string; on disk it is a list of lines like Jupyter writes it, so notebooks
diff well and open in any Jupyter.
"""

from __future__ import annotations

import json
import re
import secrets
from typing import Any

from .db import Invalid

CELL_TYPES = ("code", "markdown", "raw")
MAX_NOTEBOOK = 64 << 20


def cell_id() -> str:
    return secrets.token_hex(4)


def text(v: Any) -> str:
    if isinstance(v, list):
        return "".join(str(x) for x in v)
    return "" if v is None else str(v)


def lines(s: str) -> list[str]:
    return s.splitlines(keepends=True)


def new_cell(cell_type: str = "code", source: str = "", cid: str | None = None) -> dict[str, Any]:
    if cell_type not in CELL_TYPES:
        raise Invalid("cell_type must be code, markdown or raw.")
    c: dict[str, Any] = {"id": cid or cell_id(), "cell_type": cell_type, "metadata": {}, "source": source}
    if cell_type == "code":
        c["outputs"] = []
        c["execution_count"] = None
    return c


def empty(name: str = "") -> dict[str, Any]:
    return normalize({"cells": [new_cell()], "metadata": {"title": name}})


ID_OK = re.compile(r"^[A-Za-z0-9_-]{1,64}$")


def normalize_output(o: Any) -> dict[str, Any] | None:
    if not isinstance(o, dict) or o.get("output_type") not in ("stream", "display_data", "execute_result", "error"):
        return None
    t = o["output_type"]
    if t == "stream":
        return {"output_type": "stream", "name": o.get("name") if o.get("name") in ("stdout", "stderr") else "stdout",
                "text": text(o.get("text"))}
    if t == "error":
        return {"output_type": "error", "ename": str(o.get("ename", "")), "evalue": str(o.get("evalue", "")),
                "traceback": [str(x) for x in (o.get("traceback") or [])]}
    data = o.get("data") if isinstance(o.get("data"), dict) else {}
    data = {k: (text(v) if isinstance(v, (list, str)) else v) for k, v in data.items()}
    out = {"output_type": t, "data": data, "metadata": o.get("metadata") if isinstance(o.get("metadata"), dict) else {}}
    if t == "execute_result":
        out["execution_count"] = o.get("execution_count")
    return out


def normalize(nb: Any) -> dict[str, Any]:
    """A clean nbformat 4.5 notebook in API form (string sources). Raises Invalid on garbage."""
    if not isinstance(nb, dict) or not isinstance(nb.get("cells", []), list):
        raise Invalid("That isn't a Jupyter notebook.")
    if nb.get("nbformat", 4) < 4:
        raise Invalid("Only nbformat 4 notebooks are supported (open and re-save it in Jupyter first).")
    meta = nb.get("metadata") if isinstance(nb.get("metadata"), dict) else {}
    meta.setdefault("kernelspec", {"name": "python3", "display_name": "Python 3", "language": "python"})
    meta.setdefault("language_info", {"name": "python"})
    seen: set[str] = set()
    cells = []
    for c in nb.get("cells", []):
        if not isinstance(c, dict):
            continue
        ct = c.get("cell_type") if c.get("cell_type") in CELL_TYPES else "code"
        cid = str(c.get("id") or "")
        if not ID_OK.match(cid) or cid in seen:
            cid = cell_id()
        seen.add(cid)
        cell = new_cell(ct, text(c.get("source")), cid)
        cell["metadata"] = c.get("metadata") if isinstance(c.get("metadata"), dict) else {}
        if ct == "code":
            cell["outputs"] = [x for x in (normalize_output(o) for o in (c.get("outputs") or [])) if x]
            ec = c.get("execution_count")
            cell["execution_count"] = ec if isinstance(ec, int) else None
        elif isinstance(c.get("attachments"), dict):
            cell["attachments"] = c["attachments"]
        cells.append(cell)
    return {"cells": cells, "metadata": meta, "nbformat": 4, "nbformat_minor": 5}


def to_disk(nb: dict[str, Any]) -> str:
    out = json.loads(json.dumps(nb))
    for c in out["cells"]:
        c["source"] = lines(text(c.get("source")))
        for o in c.get("outputs", []):
            if o.get("output_type") == "stream":
                o["text"] = lines(text(o.get("text")))
            elif "data" in o:
                o["data"] = {k: (lines(v) if isinstance(v, str) and (k.startswith("text/") or k == "image/svg+xml") else v)
                             for k, v in o["data"].items()}
    return json.dumps(out, ensure_ascii=False, indent=1) + "\n"


def parse(raw: bytes | str) -> dict[str, Any]:
    if len(raw) > MAX_NOTEBOOK:
        raise Invalid("That notebook is larger than 64 MB.")
    try:
        return normalize(json.loads(raw))
    except (ValueError, TypeError) as e:
        raise Invalid("That file isn't valid notebook JSON.") from e


def from_script(code: str) -> dict[str, Any]:
    """A .py file to cells: `# %%` markers (Jupytext percent format) split cells; `# %% [markdown]` makes markdown."""
    cells: list[dict[str, Any]] = []
    cur: list[str] = []
    kind = "code"
    tags: list[str] = []

    def flush() -> None:
        body = "".join(cur).strip("\n")
        if body:
            if kind == "markdown":
                body = "\n".join(re.sub(r"^# ?", "", ln) for ln in body.split("\n"))
            cell = new_cell(kind, body)
            if tags:
                cell["metadata"] = {"tags": tags}
            cells.append(cell)

    for ln in code.splitlines(keepends=True):
        if ln.startswith("# %%"):
            flush()
            cur = []
            kind = "markdown" if "[markdown]" in ln else "code"
            m = re.search(r"tags=\[([^\]]*)\]", ln)
            tags = [t.strip().strip("'\"") for t in m.group(1).split(",") if t.strip()] if m else []
            continue
        cur.append(ln)
    flush()
    return normalize({"cells": cells or [new_cell()]})


def outline(nb: dict[str, Any], max_out: int = 1500) -> list[dict[str, Any]]:
    """Cells for an agent: source in full, outputs as short text."""
    res = []
    for i, c in enumerate(nb["cells"]):
        item: dict[str, Any] = {"index": i, "id": c["id"], "type": c["cell_type"], "source": c["source"]}
        if c["cell_type"] == "code":
            item["execution_count"] = c.get("execution_count")
            item["outputs"] = outputs_text(c.get("outputs", []), max_out)
        res.append(item)
    return res


ANSI = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")


def outputs_text(outputs: list[dict[str, Any]], limit: int = 4000) -> str:
    parts = []
    for o in outputs:
        t = o.get("output_type")
        if t == "stream":
            parts.append(collapse_cr(text(o.get("text"))))
        elif t == "error":
            parts.append(ANSI.sub("", "\n".join(o.get("traceback") or [f"{o.get('ename')}: {o.get('evalue')}"])))
        else:
            d = o.get("data", {})
            if "text/plain" in d:
                parts.append(text(d["text/plain"]))
            for k in d:
                if k.startswith("image/"):
                    parts.append(f"[{k} image]")
                elif k == "text/html" and "text/plain" not in d:
                    parts.append("[html output]")
    s = "\n".join(p.rstrip("\n") for p in parts if p)
    if len(s) > limit:
        s = s[: limit // 3] + f"\n… [{len(s) - limit} characters cut] …\n" + s[-(limit * 2 // 3):]
    return s


def collapse_cr(s: str) -> str:
    """Progress bars rewrite their line with \\r: keep only what's left on screen."""
    if "\r" not in s:
        return s
    out = []
    for ln in s.replace("\r\n", "\n").split("\n"):
        out.append(ln.rsplit("\r", 1)[-1] if "\r" in ln else ln)
    return "\n".join(out)


def merge_stream(outputs: list[dict[str, Any]], o: dict[str, Any]) -> None:
    """Append an output, joining consecutive stream chunks of the same name like Jupyter does."""
    if o.get("output_type") == "stream" and outputs and outputs[-1].get("output_type") == "stream" \
            and outputs[-1].get("name") == o.get("name"):
        outputs[-1]["text"] = collapse_cr(text(outputs[-1]["text"]) + text(o.get("text")))
        if len(outputs[-1]["text"]) > 2_000_000:
            outputs[-1]["text"] = "… [earlier output cut]\n" + outputs[-1]["text"][-1_000_000:]
        return
    outputs.append(o)
