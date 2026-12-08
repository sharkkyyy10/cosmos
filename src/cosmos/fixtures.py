"""Cross-language fixtures: the Python reference's answers that every port (Rust, TypeScript) must match."""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

import numpy as np

from cosmos.code_length import commit_length, map_length
from cosmos.holes.complex import Complex
from cosmos.holes.persistence import compute
from cosmos.limit import bound
from cosmos.rng import rng

FIXTURE_VERSION = 1


def _code_length_cases() -> list[dict[str, Any]]:
    out = []
    g = rng(1, "fixtures", "code-length")
    for case in range(25):
        n = int(g.integers(2, 40))
        k = int(g.integers(1, min(n, 8) + 1))
        labels = [int(x) for x in g.integers(0, k, size=n)]
        labels[:k] = list(range(k))
        modules = [f"m{x}" for x in labels]
        assign = {f"f{i}": modules[i] for i in range(n)}
        commits = []
        for _ in range(int(g.integers(1, 12))):
            size = int(g.integers(1, n + 1))
            commits.append(sorted(int(x) for x in g.choice(n, size, replace=False)))
        out.append(
            {
                "case": case,
                "modules": modules,
                "commits": commits,
                "map_bits": map_length(assign),
                "commit_bits": [commit_length([f"f{i}" for i in c], assign) for c in commits],
            }
        )
    return out


def _bound_cases() -> list[dict[str, Any]]:
    out = []
    g = rng(1, "fixtures", "bound")
    for case in range(20):
        n = int(g.integers(3, 60))
        w = np.zeros((n, n))
        for a in range(n):
            for b in range(a + 1, n):
                if g.random() < 0.3:
                    w[a, b] = w[b, a] = round(float(g.random()) * 5, 6)
        k = int(g.integers(1, min(n, 6) + 1))
        out.append({"case": case, "n": n, "k": k, "weights": w.tolist(), "bound": bound(w, k)})
    return out


def _persistence_cases() -> list[dict[str, Any]]:
    out = []
    g = rng(1, "fixtures", "persistence")
    for case in range(25):
        n = int(g.integers(4, 12))
        values: dict[tuple[int, ...], float] = {}
        for a in range(n):
            for b in range(a + 1, n):
                if g.random() < 0.5:
                    values[(a, b)] = round(float(g.random()), 6)
        for a in range(n):
            for b in range(a + 1, n):
                for c in range(b + 1, n):
                    es = [(a, b), (a, c), (b, c)]
                    if all(e in values for e in es) and g.random() < 0.3:
                        values[(a, b, c)] = round(max(values[e] for e in es) + float(g.random()) * 0.3, 6)
        for v in range(n):
            inc = [x for s, x in values.items() if len(s) == 2 and v in s]
            values[(v,)] = min(inc) if inc else 0.0
        bars = compute(Complex([str(i) for i in range(n)], values))
        out.append(
            {
                "case": case,
                "simplices": [
                    [list(s), x] for s, x in sorted(values.items(), key=lambda kv: (len(kv[0]), kv[0]))
                ],
                "bars": sorted(
                    [[b.dim, b.birth, None if math.isinf(b.death) else b.death] for b in bars],
                    key=lambda r: (r[0], r[1], math.inf if r[2] is None else r[2]),
                ),
            }
        )
    return out


def build() -> dict[str, Any]:
    return {
        "fixture_version": FIXTURE_VERSION,
        "code_length": _code_length_cases(),
        "ratio_cut_bound": _bound_cases(),
        "h1_persistence": _persistence_cases(),
    }


def write(directory: Path) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / "kernels.json"
    path.write_text(json.dumps(build(), indent=1, sort_keys=True) + "\n")
    return path
