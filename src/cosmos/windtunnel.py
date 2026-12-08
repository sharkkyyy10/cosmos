"""Wind Tunnel: module boundaries the *future* rewards, with a time-split certificate.

Candidates:

1. ``as-built``: directories (the mining module map);
2. ``co-change``: seeded Louvain on the training window's co-change graph (files that never co-changed
   keep their directory module, so the baseline is not penalised for singletons);
3. ``windtunnel``: local search from (2), moving one file at a time to a neighbouring module or a new
   one whenever that lowers ``L(A) + mean L(Delta_future | A)`` over sampled futures.

The certificate scores all three on the **real** commits of the year after the split, which no
candidate saw.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

import networkx as nx
import numpy as np

from cosmos.code_length import commit_length_counts, gamma, map_length
from cosmos.horizon import bootstrap_ci
from cosmos.mining import Commit, as_built_map
from cosmos.rng import rng

MAX_PASSES = 50
MAX_MOVABLE = 800


class Objective:
    """``L(A) + sum_f w_f L(f | A)`` with incremental updates for single-file moves."""

    def __init__(
        self,
        files: Sequence[str],
        footprints: Sequence[tuple[Sequence[str], float]],
        assign: Mapping[str, str],
    ):
        self.files = list(files)
        index = {f: i for i, f in enumerate(self.files)}
        names = sorted(set(assign[f] for f in self.files))
        self.label = np.asarray([names.index(assign[f]) for f in self.files], dtype=np.int64)
        self.next_label = len(names)
        self.fp_files: list[list[int]] = []
        self.weights: list[float] = []
        for fs, w in footprints:
            idx = sorted({index[f] for f in fs if f in index})
            if idx:
                self.fp_files.append(idx)
                self.weights.append(float(w))
        self.by_file: list[list[int]] = [[] for _ in self.files]
        for j, idx in enumerate(self.fp_files):
            for i in idx:
                self.by_file[i].append(j)
        self.rebuild()

    def rebuild(self) -> None:
        self.size: Counter[int] = Counter(int(x) for x in self.label)
        self.fp_counts: list[Counter[int]] = [
            Counter(int(self.label[i]) for i in idx) for idx in self.fp_files
        ]
        self.by_module: dict[int, set[int]] = defaultdict(set)
        for j, c in enumerate(self.fp_counts):
            for m in c:
                self.by_module[m].add(j)
        self.fp_len = [self._len(c, self.size, len(self.size)) for c in self.fp_counts]
        self.stream = float(sum(w * x for w, x in zip(self.weights, self.fp_len, strict=True)))

    @staticmethod
    def _len(counts: Mapping[int, int], size: Mapping[int, int], k: int) -> float:
        return commit_length_counts(k, ((size[m], f) for m, f in counts.items()))

    def map_bits(self) -> float:
        k = len(self.size)
        return gamma(k) + len(self.files) * float(np.log2(k)) if k else 0.0

    def total(self) -> float:
        return self.map_bits() + self.stream

    def delta(self, i: int, b: int) -> float:
        """Change in the objective if file ``i`` moves to module ``b`` (``b`` may be a new label)."""
        a = int(self.label[i])
        if a == b:
            return 0.0
        size = Counter(self.size)
        size[a] -= 1
        size[b] += 1
        if size[a] == 0:
            del size[a]
        k_new = len(size)
        k_old = len(self.size)
        n = len(self.files)
        map_new = gamma(k_new) + n * float(np.log2(k_new))
        if k_new != k_old:
            stream = 0.0
            for j, c in enumerate(self.fp_counts):
                c2 = self._moved(c, i, j, a, b)
                stream += self.weights[j] * self._len(c2, size, k_new)
            return map_new + stream - self.total()
        affected = self.by_module.get(a, set()) | self.by_module.get(b, set())
        d = 0.0
        for j in affected:
            c2 = self._moved(self.fp_counts[j], i, j, a, b)
            d += self.weights[j] * (self._len(c2, size, k_new) - self.fp_len[j])
        return d

    def _moved(self, c: Counter[int], i: int, j: int, a: int, b: int) -> Counter[int]:
        if i not in self.fp_files[j]:
            return c
        c2 = Counter(c)
        c2[a] -= 1
        if c2[a] == 0:
            del c2[a]
        c2[b] += 1
        return c2

    def move(self, i: int, b: int) -> None:
        self.label[i] = b
        if b >= self.next_label:
            self.next_label = b + 1
        self.rebuild()

    def assignment(self) -> dict[str, str]:
        return {f: f"m{int(self.label[i])}" for i, f in enumerate(self.files)}


def louvain_map(
    files: Sequence[str], footprints: Sequence[Sequence[str]], fallback: Mapping[str, str], seed: int
) -> dict[str, str]:
    g: nx.Graph[str] = nx.Graph()
    g.add_nodes_from(files)
    universe = set(files)
    for fs in footprints:
        fs = sorted(set(fs) & universe)
        if len(fs) < 2:
            continue
        w = 1.0 / (len(fs) - 1)
        for x in range(len(fs)):
            for y in range(x + 1, len(fs)):
                prev = g.get_edge_data(fs[x], fs[y], {"weight": 0.0})["weight"]
                g.add_edge(fs[x], fs[y], weight=prev + w)
    out: dict[str, str] = {}
    comms = nx.community.louvain_communities(g, weight="weight", seed=seed)
    for n, comm in enumerate(sorted(comms, key=lambda c: sorted(c)[0])):
        for f in comm:
            out[f] = f"c{n}" if g.degree(f) > 0 else f"dir:{fallback[f]}"
    return out


def local_search(obj: Objective, gen: np.random.Generator, movable: Sequence[int] | None = None) -> int:
    """Greedy single-file moves until a local minimum (or ``MAX_PASSES``); returns passes used."""
    order = list(movable) if movable is not None else list(range(len(obj.files)))
    for p in range(1, MAX_PASSES + 1):
        improved = False
        for i in [order[int(x)] for x in gen.permutation(len(order))]:
            neigh = {int(obj.label[x]) for j in obj.by_file[i] for x in obj.fp_files[j]}
            neigh.discard(int(obj.label[i]))
            cands = [*sorted(neigh), obj.next_label]
            best_d, best_b = -1e-9, None
            for b in cands:
                d = obj.delta(i, b)
                if d < best_d:
                    best_d, best_b = d, b
            if best_b is not None:
                obj.move(i, best_b)
                improved = True
        if not improved:
            return p
    return MAX_PASSES


@dataclass
class Scores:
    bits_per_commit: list[float]
    one_module: list[float]
    modules_touched: list[float]
    map_bits: float
    k: int


def evaluate(assign: Mapping[str, str], test: Sequence[Sequence[str]]) -> Scores:
    sizes = Counter(assign.values())
    k = len(sizes)
    bits, one, touched = [], [], []
    for fs in test:
        per = Counter(assign[f] for f in fs if f in assign)
        if not per:
            continue
        bits.append(commit_length_counts(k, ((sizes[m], c) for m, c in per.items())))
        one.append(1.0 if len(per) == 1 else 0.0)
        touched.append(float(len(per)))
    return Scores(bits, one, touched, map_length(dict(assign)), k)


def adjusted_rand_index(a: Sequence[str], b: Sequence[str]) -> float:
    def c2(x: float) -> float:
        return x * (x - 1) / 2.0

    table = Counter(zip(a, b, strict=True))
    sa, sb = Counter(a), Counter(b)
    index = sum(c2(v) for v in table.values())
    ea, eb = sum(c2(v) for v in sa.values()), sum(c2(v) for v in sb.values())
    expected = ea * eb / c2(len(a)) if len(a) > 1 else 0.0
    top = (ea + eb) / 2.0
    return 1.0 if top == expected else (index - expected) / (top - expected)


def summarize(name: str, s: Scores, seed: int) -> dict[str, Any]:
    def stat(xs: list[float], tag: str) -> dict[str, float]:
        lo, hi = bootstrap_ci(xs, rng(seed, "wt-ci", name, tag))
        return {"mean": float(np.mean(xs)) if xs else 0.0, "ci_low": lo, "ci_high": hi}

    return {
        "candidate": name,
        "modules": s.k,
        "map_bits": s.map_bits,
        "bits_per_commit": stat(s.bits_per_commit, "bits"),
        "locality": stat(s.one_module, "one"),
        "modules_per_commit": stat(s.modules_touched, "touched"),
        "test_commits": len(s.bits_per_commit),
    }


def run(
    commits: Sequence[Commit],
    split: int,
    seed: int,
    samples: int = 200,
    truth: Mapping[str, str] | None = None,
) -> tuple[dict[str, Any], dict[str, dict[str, str]], list[tuple[tuple[str, ...], float]]]:
    from cosmos.weather.forecast import YEAR_DAYS, fit, pooled

    train = [c for c in commits if c.t < split]
    test = [c for c in commits if split <= c.t < split + int(YEAR_DAYS * 86_400)]
    files = sorted({f for c in train for f in c.files})
    as_built = as_built_map(files)
    weather = fit(train + test, split, assign=as_built)
    futures = weather.futures(samples, YEAR_DAYS, seed)
    pool = pooled(futures)
    co = louvain_map(files, [c.files for c in train], as_built, seed)
    obj = Objective(files, pool, co)
    activity = Counter(f for c in train for f in c.files)
    movable = sorted(range(len(files)), key=lambda i: (-activity[files[i]], files[i]))[:MAX_MOVABLE]
    passes = local_search(obj, rng(seed, "windtunnel"), movable)
    proposal = obj.assignment()
    maps = {"as-built": as_built, "co-change": co, "windtunnel": proposal}
    test_fps = [c.files for c in test]
    cands = [summarize(n, evaluate(m, test_fps), seed) for n, m in maps.items()]
    objective = {n: Objective(files, pool, m).total() for n, m in maps.items()}
    result: dict[str, Any] = {
        "split_unix": split,
        "train_commits": len(train),
        "files": len(files),
        "movable_files": len(movable),
        "weather": weather.kind,
        "future_samples": samples,
        "passes": passes,
        "forecast_objective_bits": objective,
        "candidates": cands,
    }
    if truth is not None:
        known = [f for f in files if f in truth]
        result["ari_vs_planted"] = {
            n: adjusted_rand_index([m[f] for f in known], [truth[f] for f in known]) for n, m in maps.items()
        }
    return result, maps, pool
