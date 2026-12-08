"""Event Horizon: context packs whose token cost scales with information, not repo size.

A task is a held-out commit: its message is the request and the tree before it is the code. A pack
is a list of items within a token budget (tokens are estimated as ``ceil(bytes / 4)``). Quality is
**support recall**: the share of the commit's pre-existing touched files whose full content, or at
least one exact cited span, is in the pack. Everything left out stays reachable through an exact
handle ``path@blob``, so nothing is lossy, just not loaded.
"""

from __future__ import annotations

import math
import re
from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from cosmos.gitio import BlobReader, ls_tree
from cosmos.mining import Commit

_SPLIT = re.compile(r"[A-Za-z][a-z]+|[A-Z]+(?![a-z])|[0-9]+")


def tokens_of(text: str) -> int:
    """Token estimate used everywhere in Cosmos: ``ceil(bytes / 4)``."""
    return math.ceil(len(text.encode("utf-8", errors="surrogateescape")) / 4)


def tokenize(text: str) -> list[str]:
    """Lowercase word pieces, splitting snake_case, camelCase and paths."""
    return [w.lower() for w in _SPLIT.findall(text) if len(w) > 1]


_TF_CACHE: dict[str, tuple[Counter[str], int]] = {}


def _term_counts(name: str, text: str, key: str | None) -> tuple[Counter[str], int]:
    if key is not None and key in _TF_CACHE:
        return _TF_CACHE[key]
    toks = tokenize(name) + tokenize(text)
    out = (Counter(toks), len(toks))
    if key is not None:
        if len(_TF_CACHE) > 200_000:
            _TF_CACHE.clear()
        _TF_CACHE[key] = out
    return out


class BM25:
    def __init__(
        self, docs: Mapping[str, str], k1: float = 1.2, b: float = 0.75, keys: Mapping[str, str] | None = None
    ) -> None:
        self.k1, self.b = k1, b
        self.tf: dict[str, Counter[str]] = {}
        self.len: dict[str, int] = {}
        df: Counter[str] = Counter()
        for name, text in docs.items():
            c, n = _term_counts(name, text, None if keys is None else f"{name}@{keys[name]}")
            self.tf[name] = c
            self.len[name] = n
            df.update(c.keys())
        n = max(len(docs), 1)
        self.avg = sum(self.len.values()) / n if docs else 1.0
        self.idf = {w: math.log(1.0 + (n - d + 0.5) / (d + 0.5)) for w, d in df.items()}

    def scores(self, query: str) -> dict[str, float]:
        q = tokenize(query)
        out: dict[str, float] = {}
        for name, tf in self.tf.items():
            s = 0.0
            norm = self.k1 * (1 - self.b + self.b * self.len[name] / max(self.avg, 1e-9))
            for w in q:
                f = tf.get(w, 0)
                if f:
                    s += self.idf.get(w, 0.0) * f * (self.k1 + 1) / (f + norm)
            out[name] = s
        return out


@dataclass
class Item:
    kind: str  # "file" | "span" | "summary"
    path: str
    text: str
    covers: tuple[str, ...] = ()

    @property
    def tokens(self) -> int:
        return tokens_of(self.text)


@dataclass
class Pack:
    budget: int
    items: list[Item] = field(default_factory=list)
    handles: dict[str, str] = field(default_factory=dict)  # path -> blob, for everything left out

    @property
    def used(self) -> int:
        return sum(i.tokens for i in self.items)

    def fits(self, item: Item) -> bool:
        return self.used + item.tokens <= self.budget

    def add(self, item: Item) -> bool:
        if not self.fits(item):
            return False
        self.items.append(item)
        return True

    def covered(self) -> set[str]:
        out: set[str] = set()
        for i in self.items:
            if i.kind in ("file", "span"):
                out.add(i.path)
            out.update(i.covers)
        return out


@dataclass
class Task:
    commit: Commit
    tree: dict[str, str]  # path -> blob before the commit
    targets: tuple[str, ...]  # touched paths that existed before the commit
    last_change: dict[str, int]  # path -> unix time of last change before the commit
    history: list[Commit]  # every commit before this one
    bm25: dict[str, float] | None = None


def build_tasks(repo: Path, commits: Sequence[Commit], start: int, limit: int | None = None) -> list[Task]:
    """Tasks for commits ``start..`` (each needs a parent and at least one pre-existing target)."""
    tasks: list[Task] = []
    last: dict[str, int] = {}
    for c in commits[:start]:
        for p in c.paths or c.files:
            last[p] = c.t
    for idx in range(start, len(commits)):
        c = commits[idx]
        try:
            tree = ls_tree(repo, f"{c.sha}^")
        except RuntimeError:
            tree = {}
        targets = tuple(p for p in (c.paths or c.files) if p in tree)
        if targets:
            tasks.append(Task(c, tree, targets, dict(last), list(commits[:idx])))
        for p in c.paths or c.files:
            last[p] = c.t
        if limit is not None and len(tasks) >= limit:
            break
    return tasks


def support_recall(task: Task, pack: Pack) -> float:
    cov = pack.covered()
    return sum(1 for p in task.targets if p in cov) / len(task.targets)


def greedy_files(task: Task, order: Sequence[str], budget: int, blobs: BlobReader) -> Pack:
    """Add whole files in ``order``, skipping any that does not fit, until nothing more fits."""
    pack = Pack(budget)
    for p in order:
        text = blobs.read(task.tree[p]).decode("utf-8", errors="replace")
        pack.add(Item("file", p, text))
    pack.handles = {p: b for p, b in task.tree.items() if p not in pack.covered()}
    return pack


def task_docs(task: Task, blobs: BlobReader) -> dict[str, str]:
    return {p: blobs.read(b).decode("utf-8", errors="replace") for p, b in task.tree.items()}


def task_bm25(task: Task, blobs: BlobReader) -> dict[str, float]:
    """BM25 scores of every file in the task's tree against its message (cached on the task)."""
    if task.bm25 is None:
        task.bm25 = BM25(task_docs(task, blobs), keys=task.tree).scores(task.commit.msg)
    return task.bm25


def baseline_bm25(task: Task, budget: int, blobs: BlobReader) -> Pack:
    s = task_bm25(task, blobs)
    order = sorted(task.tree, key=lambda p: (-s[p], p))
    return greedy_files(task, order, budget, blobs)


def baseline_recency(task: Task, budget: int, blobs: BlobReader) -> Pack:
    order = sorted(task.tree, key=lambda p: (-task.last_change.get(p, 0), p))
    return greedy_files(task, order, budget, blobs)


Method = Callable[[Task, int, BlobReader], Pack]


def bootstrap_ci(
    values: Sequence[float], seed_gen: np.random.Generator, n: int = 1000
) -> tuple[float, float]:
    arr = np.asarray(values, dtype=np.float64)
    if arr.size == 0:
        return 0.0, 0.0
    idx = seed_gen.integers(0, arr.size, size=(n, arr.size))
    means = arr[idx].mean(axis=1)
    return float(np.percentile(means, 2.5)), float(np.percentile(means, 97.5))


# --- ours: forecast-guided, boundary-recursive packing ---------------------------------------------

SUMMARY_SHARE = (
    0.4  # chosen on synthetic seeds 3 and 11, not on the benchmark repository (docs/DEVIATIONS.md)
)
TOP_HITS = 3


class Ours:
    """BM25 + Weather's conditional co-change, packed module by module along Wind Tunnel boundaries.

    Each module contributes its L2 Redshift summary (verbatim signature lines, each citing ``path:line``)
    before any whole file; whole files are loaded only for the highest-scoring files. Co-change counts
    are learned only from commits before the task.
    """

    def __init__(self, modules: Mapping[str, str], history: Sequence[Commit]) -> None:
        self.modules = dict(modules)
        self.pair: Counter[tuple[str, str]] = Counter()
        self.single: Counter[str] = Counter()
        self.seen = 0
        self.history = history
        self._facts: dict[str, list[tuple[int, str]]] = {}

    def _learn_until(self, n: int) -> None:
        for c in self.history[self.seen : n]:
            ps = sorted(set(c.paths or c.files))
            self.single.update(ps)
            if len(ps) <= 50:
                for a in range(len(ps)):
                    for b in range(a + 1, len(ps)):
                        self.pair[(ps[a], ps[b])] += 1
        self.seen = max(self.seen, n)

    def _signatures(self, path: str, blob: str, text: str) -> list[tuple[int, str]]:
        from cosmos.redshift.facts import extract

        key = f"{path}@{blob}"
        if key not in self._facts:
            if len(self._facts) > 20_000:
                self._facts.clear()
            sigs = [(f.start, f.value) for f in extract(path, text) if f.kind == "signature"]
            self._facts[key] = sorted(sigs)
        return self._facts[key]

    def __call__(self, task: Task, budget: int, blobs: BlobReader) -> Pack:
        self._learn_until(len(task.history))
        docs = task_docs(task, blobs)
        bm = task_bm25(task, blobs)
        top = max(bm.values(), default=0.0) or 1.0
        hits = sorted(docs, key=lambda p: (-bm[p], p))[:TOP_HITS]
        score: dict[str, float] = {}
        for p in docs:
            co = 0.0
            for h in hits:
                if h != p and self.single[h]:
                    co = max(co, self.pair[(min(p, h), max(p, h))] / self.single[h])
            score[p] = bm[p] / top + co
        mod_of = {p: self.modules.get(p, p.rsplit("/", 1)[0] if "/" in p else ".") for p in docs}
        by_mod: dict[str, list[str]] = {}
        for p in sorted(docs, key=lambda p: (-score[p], p)):
            by_mod.setdefault(mod_of[p], []).append(p)
        mod_order = sorted(by_mod, key=lambda m: (-score[by_mod[m][0]], m))
        pack = Pack(budget)
        summary_cap = int(budget * SUMMARY_SHARE)
        for m in mod_order:
            lines: list[str] = []
            covers: list[str] = []
            for p in by_mod[m]:
                sigs = self._signatures(p, task.tree[p], docs[p])
                if not sigs:
                    continue
                block = [f"{p}:{ln} {sig}" for ln, sig in sigs]
                text = "\n".join([*lines, *block])
                if pack.used + tokens_of(f"# module {m}\n{text}\n") > summary_cap:
                    break
                lines += block
                covers.append(p)
            if covers:
                pack.add(
                    Item("summary", f"module:{m}", f"# module {m}\n" + "\n".join(lines) + "\n", tuple(covers))
                )
            if pack.used >= summary_cap:
                break
        for p in sorted(docs, key=lambda p: (-score[p], p)):
            pack.add(Item("file", p, docs[p]))
        pack.handles = {p: b for p, b in task.tree.items() if p not in pack.covered()}
        return pack
