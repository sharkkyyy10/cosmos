"""The quick bench: Event Horizon on synthetic universe 7, under two minutes, run by CI."""

from __future__ import annotations

from collections.abc import Mapping

from cosmos.bench.mbb import BUDGETS, document, run_points
from cosmos.gitio import BlobReader
from cosmos.horizon import Method, Ours, baseline_bm25, baseline_recency, build_tasks, support_recall
from cosmos.mining import Commit, mine
from cosmos.synth import synth_repo

QUICK_SEED = 7
SPLIT_FRACTION = 0.75


def methods() -> dict[str, Method]:
    return {"baseline:bm25": baseline_bm25, "baseline:recency": baseline_recency}


def ours_for(commits: list[Commit], split_index: int, seed: int) -> Method:
    """Event Horizon's method with Wind Tunnel boundaries fitted on the commits before the split."""
    from cosmos import windtunnel as wt

    train = commits[:split_index]
    _, maps, _ = wt.run(commits, commits[split_index].t, seed, samples=100)
    return Ours(maps["windtunnel"], train + commits[split_index:])


def evaluate(
    repo_seed: int, methods_: Mapping[str, Method], seed: int, with_ours: bool = True
) -> list[dict[str, object]]:
    repo = synth_repo(repo_seed)
    commits, _ = mine(repo)
    split = int(len(commits) * SPLIT_FRACTION)
    tasks = build_tasks(repo, commits, split)
    runs = []
    all_methods = dict(methods_)
    if with_ours:
        all_methods = {"ours": ours_for(commits, split, seed), **all_methods}
    with BlobReader(repo) as blobs:
        for name, fn in all_methods.items():
            scores = {b: [support_recall(t, fn(t, b, blobs)) for t in tasks] for b in BUDGETS}
            runs.append(run_points(name, scores, seed))
    return runs


def run(seed: int = QUICK_SEED) -> dict[str, object]:
    runs = evaluate(QUICK_SEED, methods(), seed)
    return document(
        runs, seed, "cosmos bench --quick --out results/mbb.json", {"corpus": [f"synth:{QUICK_SEED}"]}
    )
