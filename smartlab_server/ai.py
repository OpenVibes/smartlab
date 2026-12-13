"""AI that runs at home: the server's Ollama explains errors and drafts cells. Free per request, so it's
offered next to every error and in the cell toolbar. Nothing leaves the machine."""

from __future__ import annotations

import re
from typing import Any

import httpx

from .db import Unavailable

EXPLAIN = """You are a senior ML engineer helping in a Jupyter notebook.
The cell below raised an error. Explain in 2-4 short sentences what went wrong, then give the fix.
If code needs to change, end with ONE fenced ```python block containing the corrected cell, nothing after it.

Earlier cells (context):
{context}

Cell:
```python
{code}
```

Error:
```
{error}
```"""

WRITE = """You write code cells for a Jupyter notebook used for ML research (Python).
Write ONE cell that does this: {ask}
Use what earlier cells defined. Keep it short and runnable. To record metrics use
`import smartlab as lab; lab.log(step=..., name=value)`; to keep a file `lab.save(path)`; to register a
model `lab.save_model(model, "name")`. Reply with only a fenced ```python block.

Earlier cells:
{context}"""


class AI:
    def __init__(self, enabled: bool, ollama: str, model: str, client: httpx.AsyncClient | None = None):
        self.enabled, self.ollama, self.model = enabled, ollama, model
        self.client = client or httpx.AsyncClient(timeout=180)

    async def status(self) -> dict[str, Any]:
        if not self.enabled:
            return {"enabled": False}
        try:
            r = await self.client.get(f"{self.ollama}/api/tags", timeout=3)
            names = [m.get("name") for m in r.json().get("models", [])]
            return {"enabled": True, "model": self.model, "ready": self.model in names or
                    any(n and n.split(":")[0] == self.model.split(":")[0] for n in names)}
        except Exception:  # noqa: BLE001
            return {"enabled": True, "model": self.model, "ready": False}

    async def _gen(self, prompt: str) -> str:
        if not self.enabled:
            raise Unavailable("AI is turned off on this server (SMARTLAB_AI=off).")
        try:
            r = await self.client.post(f"{self.ollama}/api/generate", json={
                "model": self.model, "prompt": prompt, "stream": False, "keep_alive": "2m",
                "options": {"temperature": 0.2, "num_ctx": 8192}})
            r.raise_for_status()
            return (r.json().get("response") or "").strip()
        except httpx.HTTPError as e:
            raise Unavailable(f"The local model isn't answering ({self.model} on Ollama).") from e

    @staticmethod
    def _context(cells: list[str], limit: int = 5000) -> str:
        s = "\n\n".join(f"```python\n{c}\n```" for c in cells if c.strip())
        return s[-limit:] if s else "(none)"

    async def explain(self, code: str, error: str, context: list[str]) -> dict[str, Any]:
        error = re.sub(r"\x1b\[[0-9;]*[A-Za-z]", "", error)[-4000:]
        text = await self._gen(EXPLAIN.format(code=code[-4000:], error=error, context=self._context(context)))
        fix = None
        m = re.search(r"```(?:python)?\n(.*?)```\s*$", text, re.S)
        if m:
            fix = m.group(1).rstrip()
            text = text[: m.start()].rstrip()
        return {"explanation": text, "fix": fix, "model": self.model}

    async def write(self, ask: str, context: list[str]) -> dict[str, Any]:
        text = await self._gen(WRITE.format(ask=ask[:2000], context=self._context(context)))
        m = re.search(r"```(?:python)?\n(.*?)```", text, re.S)
        return {"code": (m.group(1) if m else text).rstrip(), "model": self.model}

    async def aclose(self) -> None:
        await self.client.aclose()
