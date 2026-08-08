from __future__ import annotations

import hashlib


def sha256_text(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def stable_id(prefix: str, *parts: str, length: int = 32) -> str:
    payload = "\x1f".join(parts)
    return f"{prefix}_{sha256_text(payload)[:length]}"

