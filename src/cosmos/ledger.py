"""The unified energy core: the Bits Ledger (BUILD_PLAN section 8).

``E`` is always reported as a table of named terms, each with its own interval, never only a total.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

import numpy as np

from cosmos.code_length import commit_parts, map_length, module_sizes, stream_length
from cosmos.mining import Commit, as_built_map

PENDING = "not computed yet"


def term(name: str, mean: float | None, lo: float | None, hi: float | None, note: str) -> dict[str, Any]:
    def r(x: float | None) -> float | None:
        return None if x is None else round(float(x), 3)

    return {"name": name, "mean": r(mean), "ci_low": r(lo), "ci_high": r(hi), "unit": "bits", "note": note}


def history_entry(repo: str, commits: Sequence[Commit]) -> dict[str, Any]:
    """Architecture terms over the observed history (before Weather forecasts are available)."""
    assign = as_built_map(f for c in commits for f in c.files)
    la = map_length(assign)
    ld = stream_length([c.files for c in commits], assign)
    return {
        "repo": repo,
        "note": f"as-built map ({len(module_sizes(assign))} modules); "
        f"observed history, {len(commits)} commits",
        "terms": [
            term("map L(A)", la, la, la, "bits to name every file's module"),
            term("gravity + cohesion L(history | A)", ld, ld, ld, "observed commits, not a forecast"),
            term("storage (Strata)", None, None, None, PENDING),
            term("context (Event Horizon packs)", None, None, None, PENDING),
            term("transmutation (placement barriers)", None, None, None, PENDING),
            term("redshift (stale memories)", None, None, None, PENDING),
        ],
    }


def forecast_entry(
    repo: str,
    commits: Sequence[Commit],
    seed: int = 7,
    samples: int = 200,
    split: int | None = None,
    extra: dict[str, tuple[float | None, str]] | None = None,
) -> dict[str, Any]:
    """Architecture terms of ``E`` over sampled forecast years, with 95% intervals across samples.
    ``extra`` replaces the storage, context, transmutation and redshift terms when they were measured."""
    from cosmos.weather.forecast import YEAR_DAYS, auto_split, fit

    split = auto_split(commits) if split is None else split
    train = [c for c in commits if c.t < split]
    assign = as_built_map(f for c in train for f in c.files)
    weather = fit(commits, split, assign=assign)
    sizes = module_sizes(assign)
    grav, coh, lengths = [], [], []
    for future in weather.futures(samples, YEAR_DAYS, seed):
        lengths.append(len(future))
        g = c = 0.0
        for _, fp in future:
            a, b = commit_parts(fp, assign, sizes)
            g += a
            c += b
        grav.append(g)
        coh.append(c)
    la = map_length(assign)

    def iv(xs: list[float]) -> tuple[float, float, float]:
        arr = np.asarray(xs, dtype=np.float64)
        return float(arr.mean()), float(np.percentile(arr, 2.5)), float(np.percentile(arr, 97.5))

    terms = [
        term("map L(A)", la, la, la, "bits to name every file's module"),
        term("gravity", *iv(grav), "which modules each forecast commit touches"),
        term("cohesion", *iv(coh), "which files inside the touched modules"),
    ]
    for name in (
        "storage (Strata)",
        "context (Event Horizon packs)",
        "transmutation (placement barriers)",
        "redshift (stale memories)",
    ):
        value, note = (extra or {}).get(name, (None, PENDING))
        terms.append(term(name, value, value, value, note))
    return {
        "repo": repo,
        "note": f"as-built map ({len(sizes)} modules); {weather.kind} forecast of the year after the split; "
        f"{float(np.mean(lengths)):.1f} forecast commits per year",
        "samples": samples,
        "horizon_days": YEAR_DAYS,
        "terms": terms,
    }
