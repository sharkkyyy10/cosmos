"""Persistent homology over Z/2 in dimensions 0 and 1: column reduction with clearing.

Dimension 2 (triangles) is reduced first; every pivot edge is positive (it creates the cycle the
triangle kills), so its column in the edge matrix is cleared without reduction. The edge matrix is then
reduced while tracking the combination of columns (``V``), which gives representative cycles of classes
that never die.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from cosmos.holes.complex import Complex


@dataclass(frozen=True)
class Bar:
    dim: int
    birth: float
    death: float  # math.inf for classes that never die
    cycle: tuple[tuple[int, int], ...] = ()  # edges of a representative cycle (dimension 1)

    @property
    def persistence(self) -> float:
        return (1.0 if math.isinf(self.death) else self.death) - self.birth


def _low(col: set[int]) -> int:
    return max(col) if col else -1


def compute(cx: Complex) -> list[Bar]:
    order = cx.simplices()
    pos = {s: i for i, s in enumerate(order)}
    value = [cx.values[s] for s in order]
    tris = [i for i, s in enumerate(order) if len(s) == 3]
    edges = [i for i, s in enumerate(order) if len(s) == 2]
    verts = [i for i, s in enumerate(order) if len(s) == 1]

    bars: list[Bar] = []
    # Dimension 2: triangles -> edges.
    pivot_of: dict[int, int] = {}
    reduced: dict[int, set[int]] = {}
    paired_edges: set[int] = set()
    for j in tris:
        a, b, c = order[j]
        col = {pos[(a, b)], pos[(a, c)], pos[(b, c)]}
        while col and _low(col) in pivot_of:
            col ^= reduced[pivot_of[_low(col)]]
        if col:
            low = _low(col)
            pivot_of[low] = j
            reduced[j] = col
            paired_edges.add(low)
            if value[j] > value[low]:
                bars.append(Bar(1, value[low], value[j], tuple(sorted(order[e] for e in col))))  # type: ignore[misc]
    # Dimension 1: edges -> vertices, clearing the edges paired above.
    pivot_v: dict[int, int] = {}
    reduced_e: dict[int, set[int]] = {}
    combo: dict[int, set[int]] = {}
    paired_verts: set[int] = set()
    for j in edges:
        if j in paired_edges:
            continue
        u, v = order[j]
        col = {pos[(u,)], pos[(v,)]}
        comb = {j}
        while col and _low(col) in pivot_v:
            k = pivot_v[_low(col)]
            col ^= reduced_e[k]
            comb ^= combo[k]
        if col:
            low = _low(col)
            pivot_v[low] = j
            reduced_e[j] = col
            combo[j] = comb
            paired_verts.add(low)
            if value[j] > value[low]:
                bars.append(Bar(0, value[low], value[j]))
        else:
            bars.append(Bar(1, value[j], math.inf, tuple(sorted(order[e] for e in comb))))  # type: ignore[misc]
    for i in verts:
        if i not in paired_verts:
            bars.append(Bar(0, value[i], math.inf))
    return sorted(bars, key=lambda b: (b.dim, -b.persistence, b.birth, b.cycle))
