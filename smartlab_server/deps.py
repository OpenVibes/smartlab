"""Request dependencies: who is calling, and whether their key may change things."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from fastapi import Request

from .db import Forbidden, Unauthorized
from .lab import Actor

COOKIE = "sls"
CSRF_HEADER = "x-smartlab"


@dataclass(frozen=True)
class Ctx:
    user: dict[str, Any]
    token: dict[str, Any]

    @property
    def uid(self) -> int:
        return self.user["id"]

    @property
    def scope(self) -> str:
        return self.token["scope"] if self.token["kind"] == "key" else "full"

    @property
    def actor(self) -> Actor:
        if self.token["kind"] == "key":
            return Actor(self.token["name"] or "API key", "api")
        return Actor(self.user.get("name") or self.user["email"].split("@")[0], "web")


def bearer(request: Request) -> str | None:
    h = request.headers.get("authorization") or ""
    if h.lower().startswith("bearer "):
        return h[7:].strip()
    return request.cookies.get(COOKIE)


def current(request: Request) -> Ctx:
    cached = getattr(request.state, "ctx", None)
    if cached:
        return cached
    got = request.app.state.auth.check(bearer(request))
    if not got:
        raise Unauthorized("Sign in first.")
    request.state.ctx = Ctx(*got)
    return request.state.ctx


def need_full(request: Request) -> Ctx:
    c = current(request)
    if c.scope != "full":
        raise Forbidden("This API key is read-only.")
    return c


def need_owner(request: Request) -> Ctx:
    c = need_full(request)
    if c.user["role"] != "owner":
        raise Forbidden("Only the lab's owner can do that.")
    return c
