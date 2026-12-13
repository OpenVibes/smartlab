"""Encrypts provider secrets (Kaggle tokens, Tailscale auth keys) at rest with a key kept in the data volume."""

from __future__ import annotations

import os
from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken

PREFIX = "enc:"


class Vault:
    def __init__(self, data: Path):
        p = data / "secret.key"
        if not p.exists():
            p.write_bytes(Fernet.generate_key())
            os.chmod(p, 0o600)
        self.f = Fernet(p.read_bytes().strip())

    def seal(self, value: str) -> str:
        if not value:
            return ""
        return PREFIX + self.f.encrypt(value.encode()).decode()

    def open(self, value: str | None) -> str:
        if not value or not value.startswith(PREFIX):
            return value or ""
        try:
            return self.f.decrypt(value[len(PREFIX):].encode()).decode()
        except InvalidToken:
            return ""

    @staticmethod
    def hint(plain: str) -> str:
        return ("…" + plain[-4:]) if plain else ""
