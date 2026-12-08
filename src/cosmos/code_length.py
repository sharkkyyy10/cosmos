"""The MDL code: the single source of truth for "bits" in Cosmos (BUILD_PLAN section 7.1).

For a module map ``A`` with ``k`` modules and ``N`` files, module ``m`` holding ``n_m`` files:

* ``L(A) = gamma(k) + N log2 k``
* ``L(F | A) = gamma(|M|) + log2 C(k, |M|) + sum_{m in M} [gamma(f_m) + log2 C(n_m, f_m)]``
* ``L(Delta | A) = sum over commits of L(F | A)``

``gamma(x) = 2 floor(log2 x) + 1`` is the Elias gamma length. This is a valid prefix-free two-part
code (its Kraft sum is below 1), so it never under-counts.
"""

from __future__ import annotations

import math
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from functools import lru_cache


def gamma(x: int) -> int:
    """Elias gamma code length of a positive integer."""
    if x < 1:
        raise ValueError("gamma is defined for x >= 1")
    return 2 * (x.bit_length() - 1) + 1


@lru_cache(maxsize=1 << 16)
def log2_comb(n: int, r: int) -> float:
    if r < 0 or r > n:
        raise ValueError(f"C({n}, {r}) undefined")
    if r == 0 or r == n:
        return 0.0
    return (math.lgamma(n + 1) - math.lgamma(r + 1) - math.lgamma(n - r + 1)) / math.log(2)


def module_sizes(assign: Mapping[str, str]) -> dict[str, int]:
    return dict(Counter(assign.values()))


def map_length(assign: Mapping[str, str]) -> float:
    """``L(A)`` in bits."""
    k = len(set(assign.values()))
    if k == 0:
        return 0.0
    return gamma(k) + len(assign) * math.log2(k)


def commit_length_counts(k: int, touched: Iterable[tuple[int, int]]) -> float:
    """``L(F | A)`` from ``(n_m, f_m)`` pairs of the touched modules."""
    pairs = list(touched)
    s = len(pairs)
    if s == 0:
        raise ValueError("a commit touches at least one file")
    bits = gamma(s) + log2_comb(k, s)
    for n_m, f_m in pairs:
        bits += gamma(f_m) + log2_comb(n_m, f_m)
    return bits


def commit_parts_counts(k: int, touched: Iterable[tuple[int, int]]) -> tuple[float, float]:
    """``L(F | A)`` split into gravity (which modules: ``gamma(|M|) + log2 C(k, |M|)``) and cohesion
    (which files inside them: ``sum gamma(f_m) + log2 C(n_m, f_m)``)."""
    pairs = list(touched)
    s = len(pairs)
    if s == 0:
        raise ValueError("a commit touches at least one file")
    gravity = gamma(s) + log2_comb(k, s)
    cohesion = sum(gamma(f_m) + log2_comb(n_m, f_m) for n_m, f_m in pairs)
    return gravity, cohesion


def commit_parts(
    files: Iterable[str], assign: Mapping[str, str], sizes: Mapping[str, int] | None = None
) -> tuple[float, float]:
    sizes = module_sizes(assign) if sizes is None else sizes
    per: Counter[str] = Counter(assign[f] for f in files)
    return commit_parts_counts(len(sizes), ((sizes[m], f) for m, f in per.items()))


def commit_length(
    files: Iterable[str], assign: Mapping[str, str], sizes: Mapping[str, int] | None = None
) -> float:
    """``L(F | A)`` in bits; files outside ``assign`` are not allowed."""
    sizes = module_sizes(assign) if sizes is None else sizes
    per: Counter[str] = Counter(assign[f] for f in files)
    return commit_length_counts(len(sizes), ((sizes[m], f) for m, f in per.items()))


def stream_length(commits: Iterable[Sequence[str]], assign: Mapping[str, str]) -> float:
    """``L(Delta | A)``: total bits of a change stream given as file lists."""
    sizes = module_sizes(assign)
    return sum(commit_length(c, assign, sizes) for c in commits)


def total_length(commits: Iterable[Sequence[str]], assign: Mapping[str, str]) -> float:
    """``L(A) + L(Delta | A)``."""
    return map_length(assign) + stream_length(commits, assign)
