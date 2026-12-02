"""Idempotency keys (golden rule 9)."""

from __future__ import annotations

import hashlib

from ers.state.repo import Repo


def make_key(*parts: object) -> str:
    return hashlib.sha256("|".join(map(str, parts)).encode()).hexdigest()[:32]


def once(repo: Repo, key: str, project_id: str | None = None) -> bool:
    return repo.once(key, project_id)
