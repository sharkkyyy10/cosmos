"""The quick bench: Event Horizon on synthetic universe 7, under two minutes, run by CI."""

from __future__ import annotations

from collections.abc import Mapping

from cosmos.bench.mbb import BUDGETS, document, run_points
from cosmos.gitio import BlobReader
from cosmos.horizon import Method, baseline_bm25, baseline_recency, build_tasks, support_recall
from cosmos.mining import mine
from cosmos.synth import synth_repo

QUICK_SEED = 7
SPLIT_FRACTION = 0.75


def methods() -> dict[str, Method]:
    return {"baseline:bm25": baseline_bm25, "baseline:recency": baseline_recency}


def evaluate(repo_seed: int, methods_: Mapping[str, Method], seed: int) -> list[dict[str, object]]:
    repo = synth_repo(repo_seed)
    commits, _ = mine(repo)
    tasks = build_tasks(repo, commits, int(len(commits) * SPLIT_FRACTION))
    runs = []
    with BlobReader(repo) as blobs:
        for name, fn in methods_.items():
            scores = {b: [support_recall(t, fn(t, b, blobs)) for t in tasks] for b in BUDGETS}
            runs.append(run_points(name, scores, seed))
    return runs


def run(seed: int = QUICK_SEED) -> dict[str, object]:
    runs = evaluate(QUICK_SEED, methods(), seed)
    return document(
        runs, seed, "cosmos bench --quick --out results/mbb.json", {"corpus": [f"synth:{QUICK_SEED}"]}
    )
