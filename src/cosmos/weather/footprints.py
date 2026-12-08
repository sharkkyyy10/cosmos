"""Footprints (marks): which files an event on a module touches."""

from __future__ import annotations

import math
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field

import numpy as np

from cosmos.code_length import commit_length, module_sizes

EPSILON = 0.02  # sampler: chance of swapping one file for a uniform draw from the module
ETA = 0.1  # probability model: weight of the section 7.1 escape code


def primary_module(files: Iterable[str], assign: Mapping[str, str], order: Mapping[str, int]) -> str:
    """The module holding most of the files; ties go to the lowest module id."""
    counts = Counter(assign[f] for f in files if f in assign)
    return min(counts, key=lambda m: (-counts[m], order[m]))


@dataclass
class FootprintModel:
    assign: dict[str, str]
    modules: list[str]
    counts: list[Counter[tuple[str, ...]]] = field(default_factory=list)
    totals: list[int] = field(default_factory=list)

    def __post_init__(self) -> None:
        self.order = {m: i for i, m in enumerate(self.modules)}
        if not self.counts:
            self.counts = [Counter() for _ in self.modules]
            self.totals = [0 for _ in self.modules]
        self.members = [sorted(f for f, m in self.assign.items() if m == mod) for mod in self.modules]
        self.sizes = module_sizes(self.assign)
        self._lists: list[tuple[list[tuple[str, ...]], np.ndarray]] | None = None

    def key(self, files: Iterable[str]) -> tuple[str, ...]:
        return tuple(sorted({f for f in files if f in self.assign}))

    def primary(self, files: Iterable[str]) -> int:
        return self.order[primary_module(files, self.assign, self.order)]

    def observe(self, files: Iterable[str]) -> None:
        fp = self.key(files)
        if not fp:
            return
        i = self.primary(fp)
        self.counts[i][fp] += 1
        self.totals[i] += 1
        self._lists = None

    def fit(self, footprints: Iterable[Sequence[str]]) -> FootprintModel:
        for fp in footprints:
            self.observe(fp)
        return self

    def escape_bits(self, fp: tuple[str, ...]) -> float:
        return commit_length(fp, self.assign, self.sizes)

    def prob_given(self, fp: tuple[str, ...], i: int) -> float:
        esc: float = 2.0 ** (-self.escape_bits(fp))
        n = self.totals[i]
        if n == 0:
            return esc
        return float((1.0 - ETA) * self.counts[i][fp] / n + ETA * esc)

    def surprise_bits(self, files: Iterable[str], weights: np.ndarray) -> float:
        """``-log2 P(F)`` under the mixture over modules with weights ``pi``."""
        fp = self.key(files)
        live = (i for i in range(len(self.modules)) if weights[i] > 0)
        p = sum(float(weights[i]) * self.prob_given(fp, i) for i in live)
        return -math.log2(max(p, 1e-300))

    def _tables(self) -> list[tuple[list[tuple[str, ...]], np.ndarray]]:
        if self._lists is None:
            self._lists = []
            for c in self.counts:
                keys = sorted(c)
                w = np.asarray([c[k] for k in keys], dtype=np.float64)
                self._lists.append((keys, w / w.sum() if w.size else w))
        return self._lists

    def sample(self, i: int, gen: np.random.Generator) -> tuple[str, ...]:
        keys, w = self._tables()[i]
        if not keys:
            members = self.members[i]
            return (members[int(gen.integers(len(members)))],)
        fp = list(keys[int(gen.choice(len(keys), p=w))])
        members = self.members[i]
        if gen.random() < EPSILON and members:
            fp[int(gen.integers(len(fp)))] = members[int(gen.integers(len(members)))]
        return tuple(sorted(set(fp)))
