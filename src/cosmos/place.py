"""Liquid Topology: how should this codebase be deployed this week?

Units are the connected components of a graph whose edges join modules that must stay together:
their weekly change streams share at least ``theta_mi`` bits of mutual information, **or** they call
each other at least ``theta_calls`` times per second, **or** the edge between them has no granted
Visa. Every edge that ends up crossing units is therefore Remote *and* certified.
"""

from __future__ import annotations

import json
import math
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

from cosmos.rng import rng

THETA_MI = 0.05  # bits per week
THETA_CALLS = 50.0  # calls per second


def mutual_information(x: np.ndarray, y: np.ndarray) -> float:
    """Mutual information in bits between two binary indicator series."""
    n = x.shape[0]
    if n == 0:
        return 0.0
    mi = 0.0
    for a in (0, 1):
        for b in (0, 1):
            pab = float(np.sum((x == a) & (y == b))) / n
            pa = float(np.sum(x == a)) / n
            pb = float(np.sum(y == b)) / n
            if pab > 0:
                mi += pab * math.log2(pab / (pa * pb))
    return max(mi, 0.0)


class _UnionFind:
    def __init__(self, items: Iterable[str]) -> None:
        self.parent = {i: i for i in items}

    def find(self, x: str) -> str:
        while self.parent[x] != x:
            self.parent[x] = self.parent[self.parent[x]]
            x = self.parent[x]
        return x

    def union(self, a: str, b: str) -> None:
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            lo, hi = sorted((ra, rb))
            self.parent[hi] = lo


@dataclass
class Evidence:
    mi: dict[tuple[str, str], float]
    calls: dict[tuple[str, str], float]


def visa_summary(visa: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "verdict": visa["verdict"],
        "caller_assembly_sha256": visa["caller_assembly_sha256"],
        "callee_assembly_sha256": visa["callee_assembly_sha256"],
        "scenario_suite_sha256": visa["scenario_suite_sha256"],
        "seed": visa["seed"],
    }


def load_visas(directory: Path | None) -> list[dict[str, Any]]:
    if directory is None or not directory.is_dir():
        return []
    return [json.loads(p.read_text()) for p in sorted(directory.glob("*.json"))]


def units_from(
    components: Sequence[str],
    edges: Sequence[tuple[str, str]],
    evidence: Evidence,
    visas: Mapping[tuple[str, str], Mapping[str, Any]],
    theta_mi: float = THETA_MI,
    theta_calls: float = THETA_CALLS,
) -> tuple[list[list[str]], dict[str, str]]:
    uf = _UnionFind(components)
    reasons: dict[str, str] = {}
    pairs = set(evidence.mi) | set(evidence.calls) | set(edges)
    for a, b in sorted(pairs):
        if a not in uf.parent or b not in uf.parent:
            continue
        key = f"{a}->{b}"
        mi = max(evidence.mi.get((a, b), 0.0), evidence.mi.get((b, a), 0.0))
        calls = evidence.calls.get((a, b), 0.0) + evidence.calls.get((b, a), 0.0)
        visa = visas.get((a, b))
        is_edge = (a, b) in set(edges)
        if mi >= theta_mi:
            uf.union(a, b)
            reasons[key] = f"change streams share {mi:.3f} bits/week"
        elif calls >= theta_calls:
            uf.union(a, b)
            reasons[key] = f"{calls:.1f} calls/s"
        elif is_edge and (visa is None or visa.get("verdict") != "granted"):
            uf.union(a, b)
            reasons[key] = "no granted Visa"
    groups: dict[str, list[str]] = {}
    for c in components:
        groups.setdefault(uf.find(c), []).append(c)
    return sorted(sorted(g) for g in groups.values()), reasons


def placement(
    components: Sequence[str],
    edges: Sequence[tuple[str, str]],
    evidence: Evidence,
    visas: Mapping[tuple[str, str], Mapping[str, Any]],
    generated_by: str,
) -> dict[str, Any]:
    units, reasons = units_from(components, edges, evidence, visas)
    unit_of = {c: i for i, g in enumerate(units) for c in g}
    out_edges = []
    for a, b in edges:
        remote = unit_of[a] != unit_of[b]
        visa = visas.get((a, b))
        out_edges.append(
            {
                "caller": a,
                "callee": b,
                "mode": "Remote" if remote else "Local",
                "visa": visa_summary(visa) if visa is not None else None,
            }
        )
    return {
        "placement_version": 1,
        "units": [{"name": f"unit-{i}", "components": g} for i, g in enumerate(units)],
        "edges": out_edges,
        "evidence": {
            "theta_mi_bits": THETA_MI,
            "theta_calls_per_s": THETA_CALLS,
            "kept_together": reasons,
            "mi_bits": {f"{a}|{b}": round(v, 6) for (a, b), v in sorted(evidence.mi.items())},
            "calls_per_s": {f"{a}->{b}": round(v, 6) for (a, b), v in sorted(evidence.calls.items())},
        },
        "generated_by": generated_by,
    }


def synthetic(seed: int, visas: Sequence[Mapping[str, Any]], weeks: int = 104) -> dict[str, Any]:
    """Synthetic change streams and telemetry for the components named by the Visas."""
    edges = sorted({(str(v["caller"]), str(v["callee"])) for v in visas})
    components = sorted({c for e in edges for c in e})
    g = rng(seed, "place-synthetic")
    base = {c: 0.15 + 0.25 * float(g.random()) for c in components}
    series: dict[str, np.ndarray] = {}
    shared = g.random(weeks) < 0.2
    for i, c in enumerate(components):
        own = g.random(weeks) < base[c]
        # The first two components share a release train, so their change streams are coupled.
        series[c] = (own | shared) if i < 2 else own
    mi = {(a, b): mutual_information(series[a], series[b]) for a in components for b in components if a < b}
    calls = {(a, b): float(g.uniform(0.5, 20.0)) for a, b in edges}
    vmap = {(str(v["caller"]), str(v["callee"])): v for v in visas}
    cmd = f"cosmos place --synthetic --seed {seed}"
    return placement(components, edges, Evidence(mi, calls), vmap, cmd)
