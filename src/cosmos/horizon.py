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


class BM25:
    def __init__(self, docs: Mapping[str, str], k1: float = 1.2, b: float = 0.75) -> None:
        self.k1, self.b = k1, b
        self.tf: dict[str, Counter[str]] = {}
        self.len: dict[str, int] = {}
        df: Counter[str] = Counter()
        for name, text in docs.items():
            toks = tokenize(name) + tokenize(text)
            c = Counter(toks)
            self.tf[name] = c
            self.len[name] = len(toks)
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


def baseline_bm25(task: Task, budget: int, blobs: BlobReader) -> Pack:
    docs = {p: blobs.read(b).decode("utf-8", errors="replace") for p, b in task.tree.items()}
    s = BM25(docs).scores(task.commit.msg)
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
