"""Meaning Budget Benchmark (MBB) result documents."""

from __future__ import annotations

import platform
import sys
from collections.abc import Mapping, Sequence

import numpy as np

from cosmos import __version__
from cosmos.horizon import bootstrap_ci
from cosmos.rng import rng

BUDGETS = (1000, 2000, 4000, 8000, 16000)


def run_points(method: str, scores: Mapping[int, Sequence[float]], seed: int) -> dict[str, object]:
    points = []
    for budget in sorted(scores):
        vals = list(scores[budget])
        lo, hi = bootstrap_ci(vals, rng(seed, "bootstrap", method, budget))
        q = float(np.mean(vals)) if vals else 0.0
        points.append(
            {
                "budget": budget,
                "quality": round(q, 6),
                "ci_low": round(min(lo, q), 6),
                "ci_high": round(max(hi, q), 6),
                "n": len(vals),
            }
        )
    return {"method": method, "points": points}


def document(
    runs: Sequence[dict[str, object]], seed: int, generated_by: str, extra: Mapping[str, object] | None = None
) -> dict[str, object]:
    doc: dict[str, object] = {
        "mbb_version": 1,
        "protocol": "cosmos",
        "protocol_version": __version__,
        "task": "event-horizon-context-pack",
        "quality_metric": "support_recall",
        "budget_unit": "tokens",
        "runs": list(runs),
        "environment": {
            "python": platform.python_version(),
            "platform": f"{sys.platform}-{platform.machine()}",
            "seed": seed,
        },
        "generated_by": generated_by,
    }
    if extra:
        doc.update(extra)
    return doc
