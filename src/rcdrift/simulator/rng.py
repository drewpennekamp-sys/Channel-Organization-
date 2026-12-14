"""Named, independent, reproducible random streams.

``stream(seed, "noise")`` always returns the same sequence for the same seed and name,
and adding a new named stream never changes existing ones. No global RNG is used.
"""

from __future__ import annotations

import hashlib

import numpy as np


def _name_key(name: str) -> int:
    return int.from_bytes(hashlib.sha256(name.encode("utf-8")).digest()[:8], "little")


def stream(seed: int, name: str) -> np.random.Generator:
    if not isinstance(seed, int) or isinstance(seed, bool) or seed < 0:
        raise ValueError(f"seed must be a non-negative integer, got {seed!r}")
    if not name:
        raise ValueError("stream name must be non-empty")
    ss = np.random.SeedSequence(entropy=seed, spawn_key=(_name_key(name),))
    return np.random.Generator(np.random.PCG64(ss))
