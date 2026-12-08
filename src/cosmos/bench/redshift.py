"""Redshift benchmark: replay history and ask the memory what the code looks like now.

At every ``EVERY``-th commit, ``QUESTIONS`` questions of the form "what is the signature of ``symbol`` in
``file`` now?" are drawn from the true tree at that commit. Every method starts from the same observation
of the tree; the cost is the tokens spent reading files or diffs (``ceil(bytes / 4)``). No model is used:
answers are exact strings, scored against the truth extracted from that commit's tree.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import numpy as np

from cosmos.gitio import BlobReader, git, ls_tree
from cosmos.horizon import bootstrap_ci, tokens_of
from cosmos.mining import Commit
from cosmos.redshift.facts import Fact, extract
from cosmos.redshift.store import Store
from cosmos.rng import rng

EVERY = 1  # the claim's rate: the memory is consulted at every commit
RATES = (1, 3, 10)  # the trade-off is reported at each of these rates
QUESTIONS = 4
AGE_TTL = 20
HUNK = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")
DIFF_HEADER_BYTES = 120  # 'diff --git', 'index', '---', '+++' lines
HUNK_BYTES = 30  # one '@@ -a,b +c,d @@' line per changed run
DEFLINE = re.compile(r"^\s*(?:async\s+def|def|class|fn|fun|func|function)\b")


class Replay:
    def __init__(self, repo: Path, commits: Sequence[Commit]) -> None:
        self.repo = repo
        self.commits = list(commits)
        self.blobs = BlobReader(repo)
        self._trees: dict[int, dict[str, str]] = {}

    def tree(self, idx: int) -> dict[str, str]:
        if idx not in self._trees:
            if len(self._trees) > 64:
                self._trees.clear()
            self._trees[idx] = ls_tree(self.repo, self.commits[idx].sha)
        return self._trees[idx]

    def text(self, idx: int, path: str) -> str | None:
        oid = self.tree(idx).get(path)
        return None if oid is None else self.blobs.read(oid).decode("utf-8", errors="replace")

    def facts(self, idx: int, path: str) -> list[Fact]:
        t = self.text(idx, path)
        return [] if t is None else extract(path, t)


def _signatures(facts: list[Fact]) -> dict[str, str]:
    return {f.symbol: f.value for f in facts if f.kind == "signature"}


class Method:
    name = "method"

    def __init__(self, replay: Replay, start: int, files: list[str]) -> None:
        self.r = replay
        self.tokens = 0
        self.seen: dict[str, int] = {}
        self.sigs: dict[str, dict[str, str]] = {}
        for f in files:
            self.sigs[f] = _signatures(replay.facts(start, f))
            self.seen[f] = start

    def read(self, f: str, idx: int) -> None:
        text = self.r.text(idx, f)
        self.tokens += tokens_of(text or "")
        self.sigs[f] = {} if text is None else _signatures(extract(f, text))
        self.seen[f] = idx

    def on_commit(self, idx: int, commit: Commit, bits: float) -> None:
        return None

    def answer(self, f: str, symbol: str, idx: int) -> str | None:
        return self.sigs.get(f, {}).get(symbol)


class AlwaysReread(Method):
    name = "baseline:always-reread"

    def answer(self, f: str, symbol: str, idx: int) -> str | None:
        self.read(f, idx)
        return super().answer(f, symbol, idx)


class NeverReread(Method):
    name = "baseline:never-reread"


class AgeTTL(Method):
    name = "baseline:age-ttl"

    def answer(self, f: str, symbol: str, idx: int) -> str | None:
        if f not in self.seen or idx - self.seen[f] > AGE_TTL:
            self.read(f, idx)
        return super().answer(f, symbol, idx)


class Ours(Method):
    """Redshift: re-observe only when ``z`` says the cited file moved; then read the diff, or the file when
    ``git diff --numstat`` says the diff would cost as much."""

    name = "ours"

    def __init__(self, replay: Replay, start: int, files: list[str], hot: set[str]) -> None:
        super().__init__(replay, start, files)
        self.store = Store()
        self.store.hot = hot
        for f in files:
            self.store.observe(f, replay.facts(start, f), replay.commits[start].sha, start)
        self.full_reads = 0
        self.diff_reads = 0

    def on_commit(self, idx: int, commit: Commit, bits: float) -> None:
        self.store.advance(list(commit.paths or commit.files), bits)

    def refresh(self, f: str, idx: int) -> None:
        old = self.seen.get(f)
        if old is None or f not in self.r.tree(old) or f not in self.r.tree(idx):
            self.full(f, idx)
            return
        a, b = self.r.commits[old].sha, self.r.commits[idx].sha
        numstat = git(self.r.repo, "diff", "--numstat", a, b, "--", f).decode("utf-8", errors="replace")
        self.tokens += tokens_of(numstat)
        changed = sum(int(x) for line in numstat.splitlines() for x in line.split("\t")[:2] if x.isdigit())
        text_now = self.r.text(idx, f) or ""
        lines_now = max(text_now.count("\n"), 1)
        estimate = DIFF_HEADER_BYTES + changed * (len(text_now) / lines_now + 1 + HUNK_BYTES / 2) + len(f) * 4
        if estimate >= len(text_now):
            self.full(f, idx)  # the diff would cost about as much as the file: read the file
            return
        diff = git(self.r.repo, "diff", "-U0", "--no-color", "--no-ext-diff", a, b, "--", f).decode(
            "utf-8", errors="replace"
        )
        self.tokens += tokens_of(diff)
        self.diff_reads += 1
        spans = [
            (s.fact.start, s.fact.end) for k in self.store.by_file.get(f, ()) for s in [self.store.facts[k]]
        ]
        shifts: list[tuple[int, int]] = []  # (old line after which, delta)
        for line in diff.splitlines():
            m = HUNK.match(line)
            if m:
                o_start, o_len = int(m.group(1)), int(m.group(2) or "1")
                n_len = int(m.group(4) or "1")
                lo, hi = o_start, o_start + max(o_len, 1) - 1
                if any(lo <= e and s <= hi for s, e in spans):
                    self.full(f, idx)
                    return
                shifts.append((o_start + o_len - 1 if o_len else o_start, n_len - o_len))
            elif (
                line.startswith(("+", "-"))
                and not line.startswith(("+++", "---"))
                and DEFLINE.match(line[1:])
            ):
                self.full(f, idx)
                return
        moved = []
        for k in self.store.by_file.get(f, ()):
            fact = self.store.facts[k].fact
            delta = sum(dl for at, dl in shifts if at < fact.start)
            moved.append(
                Fact(fact.kind, fact.file, fact.symbol, fact.value, fact.start + delta, fact.end + delta)
            )
        self.store.observe(f, moved, self.r.commits[idx].sha, idx)
        self.seen[f] = idx

    def full(self, f: str, idx: int) -> None:
        self.read(f, idx)
        self.full_reads += 1
        self.store.observe(f, self.r.facts(idx, f), self.r.commits[idx].sha, idx)

    def answer(self, f: str, symbol: str, idx: int) -> str | None:
        if self.store.stale(f, idx):
            self.refresh(f, idx)
        s = self.store.lookup("signature", f, symbol)
        return None if s is None else s.fact.value


def hot_files(commits: Sequence[Commit], horizon: int = 20) -> set[str]:
    """Files the forecast expects to change within ``horizon`` commits (per-commit touch rate)."""
    if not commits:
        return set()
    counts: dict[str, int] = {}
    for c in commits:
        for p in c.paths or c.files:
            counts[p] = counts.get(p, 0) + 1
    n = len(commits)
    return {p for p, k in counts.items() if 1 - (1 - k / n) ** horizon >= 0.5}


def run_once(
    repo: Path,
    commits: Sequence[Commit],
    bits: Sequence[float],
    seed: int,
    every: int,
    start: int | None = None,
) -> dict[str, Any]:
    replay = Replay(repo, commits)
    start = start if start is not None else max(1, len(commits) // 10)
    files = sorted(
        p
        for p in replay.tree(start)
        if extract(p, "") is not None and p.endswith((".py", ".rs", ".go", ".js", ".ts", ".rb", ".kt"))
    )
    hot = hot_files(commits[: start + 1])
    methods: list[Method] = [
        Ours(replay, start, files, hot),
        AlwaysReread(replay, start, files),
        AgeTTL(replay, start, files),
        NeverReread(replay, start, files),
    ]
    correct: dict[str, list[float]] = {m.name: [] for m in methods}
    g = rng(seed, "redshift-questions")
    for idx in range(start + 1, len(commits)):
        for m in methods:
            m.on_commit(idx, commits[idx], float(bits[idx]))
        if (idx - start) % every:
            continue
        candidates = [
            p for p in replay.tree(idx) if p.endswith((".py", ".rs", ".go", ".js", ".ts", ".rb", ".kt"))
        ]
        asked = 0
        for _ in range(QUESTIONS * 5):
            if asked >= QUESTIONS or not candidates:
                break
            f = candidates[int(g.integers(len(candidates)))]
            truth = _signatures(replay.facts(idx, f))
            if not truth:
                continue
            symbol = sorted(truth)[int(g.integers(len(truth)))]
            for m in methods:
                correct[m.name].append(1.0 if m.answer(f, symbol, idx) == truth[symbol] else 0.0)
            asked += 1
    replay.blobs.close()
    rows: list[dict[str, Any]] = []
    for m in methods:
        lo, hi = bootstrap_ci(correct[m.name], rng(seed, "redshift-ci", m.name))
        rows.append(
            {
                "method": m.name,
                "accuracy": float(np.mean(correct[m.name])),
                "ci_low": lo,
                "ci_high": hi,
                "tokens": m.tokens,
                "questions": len(correct[m.name]),
            }
        )
    ours = next(r for r in rows if r["method"] == "ours")
    always = next(r for r in rows if r["method"] == "baseline:always-reread")
    o = methods[0]
    assert isinstance(o, Ours)
    return {
        "start_index": start,
        "files": len(files),
        "every": every,
        "questions_per_step": QUESTIONS,
        "methods": rows,
        "accuracy_vs_always": ours["accuracy"] / max(always["accuracy"], 1e-12),
        "token_share_vs_always": ours["tokens"] / max(always["tokens"], 1),
        "ours_reads": {"full": o.full_reads, "diff": o.diff_reads},
        "store": o.store.stats(),
    }


def _run_rates(
    repo: Path, commits: Sequence[Commit], bits: Sequence[float], seed: int, start: int | None = None
) -> dict[str, Any]:
    """The claim at ``EVERY`` plus the accuracy/token trade-off at every rate in ``RATES``."""
    main = run_once(repo, commits, bits, seed, EVERY, start)
    main["by_rate"] = [
        {
            "every": r,
            "methods": [
                {k: m[k] for k in ("method", "accuracy", "tokens")}
                for m in (main if r == EVERY else run_once(repo, commits, bits, seed, r, start))["methods"]
            ],
        }
        for r in RATES
    ]
    return main


def first_parent_steps(repo: Path) -> list[Commit]:
    """HEAD's first-parent chain, merges included, each with the paths changed against its first parent.

    Replaying this chain sees every change to the tree. Replaying all non-merge commits in date order would
    jump between branches without any commit "touching" the files that differ."""
    from cosmos.mining import _unquote

    raw = git(
        repo,
        "-c",
        "core.quotePath=false",
        "log",
        "--first-parent",
        "--reverse",
        "--diff-merges=first-parent",
        "--name-only",
        "--format=%x01%H%x00%ct",
        "HEAD",
    ).decode("utf-8", errors="surrogateescape")
    out = []
    for block in raw.split("\x01")[1:]:
        lines = block.split("\n")
        sha, t = lines[0].split("\x00")
        paths = tuple(sorted({_unquote(x) for x in lines[1:] if x.strip()}))
        out.append(Commit(sha, int(t), paths, "", paths))
    return out


def run(
    repo: Path, commits: Sequence[Commit], bits: Sequence[float], seed: int, start: int | None = None
) -> dict[str, Any]:
    """Replay over the first-parent chain covering ``commits``' time span (surprise bits from the mined
    commits; merge commits get the mean surprise)."""
    known = {c.sha: float(b) for c, b in zip(commits, bits, strict=True)}
    mean_bits = float(np.mean(bits)) if len(bits) else 1.0
    begin = commits[start if start is not None else max(1, len(commits) // 10)].t
    steps = [c for c in first_parent_steps(repo) if c.t <= commits[-1].t and c.paths]
    s0 = max(0, sum(1 for c in steps if c.t < begin) - 1)
    return _run_rates(repo, steps, [known.get(c.sha, mean_bits) for c in steps], seed, s0)
