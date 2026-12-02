"""Deterministic randomness (golden rule 8)."""

from __future__ import annotations

import hashlib

import numpy as np


def make_rng(seed: int | np.random.Generator | None) -> np.random.Generator:
    if isinstance(seed, np.random.Generator):
        return seed
    return np.random.default_rng(0 if seed is None else int(seed))


def derive_seed(seed: int, *labels: object) -> int:
    """Stable child seed from a parent seed and labels (independent of Python's hash randomisation)."""
    h = hashlib.sha256(("|".join([str(seed), *map(str, labels)])).encode()).digest()
    return int.from_bytes(h[:8], "little") & 0x7FFF_FFFF_FFFF_FFFF


def child_rng(seed: int, *labels: object) -> np.random.Generator:
    return np.random.default_rng(derive_seed(seed, *labels))
