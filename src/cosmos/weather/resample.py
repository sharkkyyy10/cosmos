"""The ``resample`` fallback: an empirical bootstrap of the training window's commits."""

from __future__ import annotations

from collections.abc import Sequence

import numpy as np


def sample(
    footprints: Sequence[tuple[str, ...]], span_days: float, horizon_days: float, gen: np.random.Generator
) -> list[tuple[float, tuple[str, ...]]]:
    """Commits at the training rate, each a uniform draw (with replacement) from the training commits."""
    if not footprints or span_days <= 0:
        return []
    n = int(gen.poisson(len(footprints) * horizon_days / span_days))
    times = np.sort(gen.uniform(0.0, horizon_days, size=n))
    picks = gen.integers(0, len(footprints), size=n)
    return [(float(t), footprints[int(k)]) for t, k in zip(times, picks, strict=True)]
