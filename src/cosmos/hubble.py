"""Hubble: at which scales does this code have real structure?

Renormalisation by diffusion (Markov stability): for diffusion times ``tau`` on a log grid, heat spreads
over the forecast co-change graph as ``exp(-tau L_norm)``. The flow between two co-changing files,
``sqrt(d_u) [exp(-tau L_norm)]_uv sqrt(d_v)``, weights the co-change edges and seeded Louvain partitions
them. Small ``tau`` sees fine modules; large ``tau`` sees subsystems.

* The **Hubble diagram** is the number of modules against ``log tau``.
* A **plateau** is a run of consecutive scales whose partitions differ by normalised variation of
  information below 0.05, lasting at least ``MIN_PLATEAU`` scales; each plateau is a natural scale.
* **Boundary persistence** of an as-built boundary is the fraction of scales at which most file pairs
  across it fall in different modules. Boundaries below 0.2 are **cosmetic**.
"""

from __future__ import annotations

import math
from collections import Counter
from collections.abc import Mapping, Sequence
from itertools import pairwise
from typing import Any

import networkx as nx
import numpy as np

SCALES = 32
VI_PLATEAU = 0.05
MIN_PLATEAU = 6  # about a fifth of the log-tau range; transitional runs between levels last <= 5 scales
COSMETIC = 0.2
MAX_FILES = 600


def variation_of_information(a: Sequence[int], b: Sequence[int]) -> float:
    """Variation of information normalised by ``log n`` (0 = identical, 1 = maximal)."""
    n = len(a)
    if n <= 1:
        return 0.0

    def h(c: Counter[Any]) -> float:
        return -sum(v / n * math.log(v / n) for v in c.values())

    return (2 * h(Counter(zip(a, b, strict=True))) - h(Counter(a)) - h(Counter(b))) / math.log(n)


def normalized_laplacian(w: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    d = w.sum(axis=1)
    inv = 1.0 / np.sqrt(d)
    lap: np.ndarray = np.eye(w.shape[0]) - inv[:, None] * w * inv[None, :]
    return lap, d


def scale_grid(lap: np.ndarray) -> np.ndarray:
    ev = np.sort(np.linalg.eigvalsh(lap))
    lam2 = float(ev[1]) if ev.shape[0] > 1 and ev[1] > 1e-12 else 1e-3
    grid: np.ndarray = np.logspace(math.log10(0.1 / float(ev[-1])), math.log10(20.0 / lam2), SCALES)
    return grid


def partitions(w: np.ndarray, seed: int) -> tuple[np.ndarray, list[list[int]]]:
    lap, d = normalized_laplacian(w)
    taus = scale_grid(lap)
    edges = list(zip(*np.nonzero(np.triu(w, 1)), strict=True))
    root = np.sqrt(d)
    out: list[list[int]] = []
    # exp(-tau L) for every scale from one eigendecomposition of the symmetric normalised Laplacian:
    # the same operator expm_multiply would apply, without its cost growing with tau * ||L||.
    lam, vec = np.linalg.eigh(lap)
    for tau in taus:
        heat = (vec * np.exp(-float(tau) * lam)) @ vec.T
        flow = root[:, None] * heat * root[None, :]
        g: nx.Graph[int] = nx.Graph()
        g.add_nodes_from(range(w.shape[0]))
        for i, j in edges:
            g.add_edge(int(i), int(j), weight=max(float(flow[i, j]), 1e-12))
        lab = [0] * w.shape[0]
        comms = nx.community.louvain_communities(g, weight="weight", seed=seed)
        for c, members in enumerate(sorted(comms, key=min)):
            for x in members:
                lab[x] = c
        out.append(lab)
    return taus, out


def plateaus(parts: Sequence[Sequence[int]]) -> list[tuple[int, int]]:
    """Maximal runs ``[start, end]`` (inclusive) of consecutive partitions with VI below the threshold."""
    runs: list[tuple[int, int]] = []
    start = 0
    for i in range(1, len(parts) + 1):
        if i < len(parts) and variation_of_information(parts[i - 1], parts[i]) < VI_PLATEAU:
            continue
        if i - start >= MIN_PLATEAU:
            runs.append((start, i - 1))
        start = i
    return runs


def boundary_persistence(
    files: Sequence[str], assign: Mapping[str, str], w: np.ndarray, parts: Sequence[Sequence[int]]
) -> list[dict[str, Any]]:
    mods = sorted({assign[f] for f in files})
    members = {m: [i for i, f in enumerate(files) if assign[f] == m] for m in mods}
    out = []
    for a, b in ((a, b) for i, a in enumerate(mods) for b in mods[i + 1 :]):
        cross = float(w[np.ix_(members[a], members[b])].sum())
        if cross <= 0:
            continue
        alive = 0
        for lab in parts:
            pairs = [(u, v) for u in members[a] for v in members[b]]
            split = sum(1 for u, v in pairs if lab[u] != lab[v])
            alive += split * 2 > len(pairs)
        p = alive / len(parts)
        out.append({"a": a, "b": b, "coupling": cross, "persistence": p, "cosmetic": p < COSMETIC})
    return sorted(out, key=lambda r: (r["persistence"], r["a"], r["b"]))


def run(
    w: np.ndarray, files: Sequence[str], assign: Mapping[str, str], seed: int
) -> tuple[dict[str, Any], list[list[int]]]:
    keep = [i for i in range(len(files)) if w[i].sum() > 0]
    if len(keep) > MAX_FILES:
        keep = sorted(keep, key=lambda i: (-w[i].sum(), files[i]))[:MAX_FILES]
        keep.sort()
    w = w[np.ix_(keep, keep)]
    files = [files[i] for i in keep]
    taus, parts = partitions(w, seed)
    runs = plateaus(parts)
    result = {
        "files": len(files),
        "restriction": f"files with forecast co-change (at most {MAX_FILES}, most coupled first)",
        "taus": [float(t) for t in taus],
        "modules": [len(set(p)) for p in parts],
        "plateaus": [
            {
                "from_tau": float(taus[s]),
                "to_tau": float(taus[e]),
                "scales": e - s + 1,
                "modules": len(set(parts[s])),
            }
            for s, e in runs
        ],
        "consecutive_vi": [variation_of_information(a, b) for a, b in pairwise(parts)],
        "boundaries": boundary_persistence(files, assign, w, parts),
    }
    result["files_list"] = list(files)
    return result, parts
