"""The unified energy core: the Bits Ledger (BUILD_PLAN section 8).

``E`` is always reported as a table of named terms, each with its own interval, never only a total.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from cosmos.code_length import map_length, module_sizes, stream_length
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
