"""The only source of randomness in Cosmos.

Every random draw goes through :func:`rng`, so a run is fully determined by its seed and the
named stream it asks for. Streams are derived with :class:`numpy.random.SeedSequence`, which keeps
independent streams statistically independent.
"""

from __future__ import annotations

import hashlib

import numpy as np


def _token(part: int | str) -> int:
    if isinstance(part, int):
        return part & 0xFFFFFFFF
    return int.from_bytes(hashlib.sha256(part.encode()).digest()[:4], "little")


def rng(seed: int, *stream: int | str) -> np.random.Generator:
    """Return a generator for ``seed`` and an optional named sub-stream."""
    key = tuple(_token(p) for p in stream)
    return np.random.Generator(np.random.PCG64(np.random.SeedSequence(seed, spawn_key=key)))
