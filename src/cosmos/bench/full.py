"""The full research protocol (``cosmos bench --full``).

Per corpus repository (test year: the last full calendar year before the lock with enough commits):
every engine runs with a replayable command and writes its Atlas file and certificate. Then the
aggregate step pools the results into ``results/mbb.json``, ``results/ledger.json``, one kill-criterion
certificate per engine and the unification certificate. The aggregate is deterministic given the
per-repository files, so its certificates replay in seconds.
"""

from __future__ import annotations

import hashlib
import json
import math
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

import numpy as np

from cosmos import cert, engines
from cosmos.bench.corpus import ensure, entries, load_lock, split_year, year_start
from cosmos.bench.mbb import BUDGETS, document, run_points
from cosmos.gitio import git, ls_tree
from cosmos.mining import Commit, as_built_map, mine, module_of
from cosmos.rng import rng

SAMPLES = 200
TASK_LIMIT = 200
FILLER_SHARE = 0.6
RANDOM_CYCLES = 200
PERMUTATIONS = 1000


def _write(path: Path, doc: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(cert.canon_value(doc), indent=2, ensure_ascii=False) + "\n")


def _emit(
    kind: str,
    claim: str,
    repo: str,
    command: str,
    seed: int,
    out: Path,
    cert_dir: Path,
    name: str,
    result: dict[str, Any],
    verdict: str,
    commits: list[Commit],
) -> None:
    _write(out, result)
    engines.certify(kind, claim, repo, commits, seed, command, result, verdict, cert_dir, name)


# --- extra validations ------------------------------------------------------------------------------


def hubble_labels(
    path: Path, commits: Sequence[Commit], split: int, end: int, depth_map: dict[str, str]
) -> dict[str, bool]:
    """Boundary ``a|b`` is positive if, by the end of the test year, either module is gone from the tree
    or a file was renamed between them during the test year."""
    last = [c for c in commits if c.t < end]
    tree = ls_tree(path, last[-1].sha) if last else {}
    mods = sorted(set(depth_map.values()))
    depth = max((m.count("/") + 1 for m in mods if m != "."), default=1)
    alive = {module_of(p, depth) for p in tree}
    moved: set[tuple[str, str]] = set()
    raw = git(
        path,
        "-c",
        "core.quotePath=false",
        "log",
        "--no-merges",
        "-M",
        "--diff-filter=R",
        "--name-status",
        "--format=",
        f"--since={split}",
        f"--until={end}",
        "HEAD",
    ).decode("utf-8", errors="replace")
    for line in raw.splitlines():
        parts = line.split("\t")
        if len(parts) == 3 and parts[0].startswith("R"):
            a, b = module_of(parts[1], depth), module_of(parts[2], depth)
            if a != b:
                moved.add((min(a, b), max(a, b)))
    labels = {}
    for i, a in enumerate(mods):
        for b in mods[i + 1 :]:
            labels[f"{a}|{b}"] = a not in alive or b not in alive or (a, b) in moved
    return labels


def auc(scores: Sequence[float], labels: Sequence[bool]) -> float | None:
    """Probability that a positive scores lower than a negative (low persistence predicts change)."""
    pos = [s for s, y in zip(scores, labels, strict=True) if y]
    neg = [s for s, y in zip(scores, labels, strict=True) if not y]
    if not pos or not neg:
        return None
    wins = sum((p < n) + 0.5 * (p == n) for p in pos for n in neg)
    return wins / (len(pos) * len(neg))


def filler_emerged(ring: Sequence[str], test: Sequence[Commit], known: set[str]) -> bool:
    """Did a file new in the test year co-change with at least 60% of the ring's files?"""
    partners: dict[str, set[str]] = {}
    ring_set = set(ring)
    for c in test:
        fs = set(c.files)
        new = [f for f in fs if f not in known]
        hit = fs & ring_set
        for f in new:
            partners.setdefault(f, set()).update(hit)
    need = math.ceil(FILLER_SHARE * len(ring))
    return any(len(v) >= need for v in partners.values())


def random_cycles(train: Sequence[Commit], length: int, count: int, seed: int) -> list[list[str]]:
    """Length-matched non-hole cycles of the co-change graph (some commit fills a triangle on each)."""
    adj: dict[str, set[str]] = {}
    for c in train:
        fs = sorted(set(c.files))
        if len(fs) > 50:
            continue
        for a in fs:
            adj.setdefault(a, set()).update(x for x in fs if x != a)
    nodes = sorted(adj)
    commit_sets = [set(c.files) for c in train if len(c.files) >= 3]
    g = rng(seed, "random-cycles", length)
    out: list[list[str]] = []
    seen: set[frozenset[str]] = set()
    for _ in range(count * 50):
        if len(out) >= count or not nodes:
            break
        path = [nodes[int(g.integers(len(nodes)))]]
        while len(path) < length:
            options = sorted(adj[path[-1]] - set(path))
            if not options:
                break
            path.append(options[int(g.integers(len(options)))])
        if len(path) < length or path[0] not in adj[path[-1]] or frozenset(path) in seen:
            continue
        cyc = set(path)
        if any(len(cyc & s) >= 3 for s in commit_sets):
            seen.add(frozenset(path))
            out.append(path)
    return out


# --- one repository ---------------------------------------------------------------------------------


def analyse(
    name: str,
    seed: int = 7,
    samples: int = SAMPLES,
    root: Path = Path("results"),
    log: Callable[[str], None] = print,
) -> dict[str, Any]:
    repo = f"corpus:{name}"
    path = ensure(name)
    commits, stats = mine(path)
    lock = load_lock()["repos"][name]
    year = split_year([c.t for c in commits], int(lock["head_time"]))
    sp_s = f"{year}-01-01"
    split = year_start(year)
    end = split + 365 * 86_400
    atlas = root / "atlas" / name
    certs = root / "certificates"
    base = f"--split {sp_s} --seed {seed} --samples {samples}"
    summary: dict[str, Any] = {
        "repo": name,
        "sha": lock["sha"],
        "test_year": year,
        "commits": len(commits),
        "train": sum(c.t < split for c in commits),
        "test": sum(split <= c.t < end for c in commits),
        "mining": stats.to_json(),
    }

    def step(
        kind: str,
        fn: Callable[[], tuple[dict[str, Any], str, list[Commit]]],
        command: str,
        claim: str,
        file: str,
    ) -> dict[str, Any]:
        log(f"[{name}] {kind}")
        result, verdict, cs = fn()
        _emit(kind, claim, repo, command, seed, atlas / file, certs, name, result, verdict, cs)
        summary.setdefault("verdicts", {})[kind] = verdict
        return result

    w = step(
        "weather",
        lambda: engines.weather_kill(repo, sp_s, seed, samples),
        f"cosmos weather {repo} {base} --check",
        "Hawkes beats Poisson on held-out likelihood or the resample forecast beats last-year frequencies",
        "weather-check.json",
    )
    summary["weather"] = {"loglik": w["heldout_loglik_per_event"], "brier": w["brier_weekly_module_pairs"]}
    t = step(
        "windtunnel",
        lambda: engines.windtunnel(repo, sp_s, seed, samples),
        f"cosmos windtunnel {repo} {base}",
        "Wind Tunnel boundaries cost fewer bits per held-out commit than the alternatives",
        "windtunnel.json",
    )
    summary["windtunnel"] = {c["candidate"]: c["bits_per_commit"]["mean"] for c in t["candidates"]}
    summary["locality"] = {c["candidate"]: c["locality"]["mean"] for c in t["candidates"]}
    lm = step(
        "limit",
        lambda: engines.limit(repo, sp_s, seed, samples),
        f"cosmos limit {repo} {base}",
        "RatioCut of every map is at least the sum of the k smallest Laplacian eigenvalues",
        "limit.json",
    )
    summary["debt_ratio"] = lm["maps"]["as-built"]["debt_ratio"]
    summary["cross_module_share"] = 1.0 - summary["locality"]["as-built"]
    hb = step(
        "hubble",
        lambda: engines.hubble(repo, sp_s, seed, samples),
        f"cosmos hubble {repo} {base}",
        "Diffusion-scale partitions show plateaus at the natural scales of the codebase",
        "hubble.json",
    )
    train = [c for c in commits if c.t < split]
    test = [c for c in commits if split <= c.t < end]
    as_built = as_built_map({f for c in train for f in c.files})
    labels = hubble_labels(path, commits, split, end, as_built)
    pairs = [(b["persistence"], labels.get(f"{b['a']}|{b['b']}", False)) for b in hb["boundaries"]]
    summary["hubble"] = {
        "plateaus": len(hb["plateaus"]),
        "boundaries": len(pairs),
        "positives": sum(y for _, y in pairs),
        "pairs": pairs,
    }
    ho = step(
        "holes",
        lambda: engines.holes(repo, sp_s, seed),
        f"cosmos holes {repo} --split {sp_s} --seed {seed}",
        "Every reported hole is an H1 class of the co-change complex with persistence of at least 0.25",
        "holes.json",
    )
    known = {f for c in train for f in c.files}
    rings = [h["files"] for h in ho["holes"]]
    summary["holes"] = {
        "holes": len(rings),
        "hole_fillers": [filler_emerged(r, test, known) for r in rings],
        "random_fillers": {
            str(len(r)): [
                filler_emerged(c, test, known) for c in random_cycles(train, len(r), RANDOM_CYCLES, seed)
            ]
            for r in rings
        },
    }
    rs = step(
        "redshift",
        lambda: engines.redshift(repo, seed, sp_s),
        f"cosmos redshift bench {repo} --seed {seed} --split {sp_s}",
        "Redshift answers with at least 99% of always-reread accuracy using at most 50% of its tokens",
        "redshift.json",
    )
    summary["redshift"] = {
        m["method"]: {"accuracy": m["accuracy"], "tokens": m["tokens"], "questions": m["questions"]}
        for m in rs["methods"]
    }
    summary["redshift_total_z"] = rs["store"].get("total_z_bits", 0.0)
    st = step(
        "strata",
        lambda: engines.strata(repo, seed, False),
        f"cosmos strata bench {repo} --seed {seed}",
        "Strata reproduces every blob by SHA-1 and is no larger than git gc --aggressive, model included",
        "strata.json",
    )
    summary["strata"] = {m["method"]: m["bytes"] for m in st["methods"]}
    summary["strata_commits"] = st["commits"]
    hz = step(
        "horizon",
        lambda: engines.horizon(repo, seed, TASK_LIMIT, sp_s),
        f"cosmos horizon {repo} --seed {seed} --split {sp_s} --limit {TASK_LIMIT}",
        "Event Horizon is at least BM25 at every budget and strictly better at the two smallest",
        "horizon.json",
    )
    summary["horizon"] = {
        "tasks": hz["tasks"],
        "scores": hz["scores"],
        "full_file_recall": hz["full_file_recall"],
        "mean_pack_tokens": hz["mean_pack_tokens"],
    }
    lq = step(
        "liquid",
        lambda: engines.liquid(repo, sp_s, seed, samples),
        f"cosmos place {repo} {base}",
        "Liquid Topology is not dominated by one unit per top-level directory on both replay metrics",
        "liquid.json",
    )
    summary["liquid"] = lq["strategies"]
    from cosmos import ledger

    log(f"[{name}] ledger")
    per_year = len(test)
    pack = hz["mean_pack_tokens"]["ours"]["4000"]
    extra = {
        "storage (Strata)": (
            st["methods"][0]["bytes"] * 8.0,
            "the whole history as one verified Strata archive",
        ),
        "context (Event Horizon packs)": (
            pack * 4 * 8 * per_year,
            f"a 4,000-token pack (mean {pack:.0f} tokens) for each of the {per_year} test-year commits",
        ),
        "transmutation (placement barriers)": (
            0.0,
            "no runtime telemetry for this repository: no remote edge, no barrier",
        ),
        "redshift (stale memories)": (
            float(summary["redshift_total_z"]),
            "surprise bits left on stored facts at the end of the replay",
        ),
    }
    summary["ledger"] = ledger.forecast_entry(
        repo, [c for c in commits if c.t < end], seed, samples, split, extra
    )
    _write(atlas / "meta.json", {"title": name, "synthetic": False, "commits": len(commits)})
    _write(atlas / "summary.json", summary)
    return summary


# --- aggregate ----------------------------------------------------------------------------------------


def _ci(values: Sequence[float], seed: int, tag: str) -> tuple[float, float, float]:
    arr = np.asarray(values, dtype=np.float64)
    if arr.size == 0:
        return math.nan, math.nan, math.nan
    idx = rng(seed, "corpus-ci", tag).integers(0, arr.size, size=(1000, arr.size))
    means = arr[idx].mean(axis=1)
    return float(arr.mean()), float(np.percentile(means, 2.5)), float(np.percentile(means, 97.5))


def spearman(x: Sequence[float], y: Sequence[float]) -> float | None:
    if len(x) < 3:
        return None
    rx = np.argsort(np.argsort(x)).astype(float)
    ry = np.argsort(np.argsort(y)).astype(float)
    c = np.corrcoef(rx, ry)[0, 1]
    return None if np.isnan(c) else float(c)


def aggregate(
    seed: int = 7, root: Path = Path("results"), out: Path | None = None, certs_dir: Path | None = None
) -> dict[str, Any]:
    names = [e["name"] for e in entries()]
    summaries = []
    for n in names:
        p = root / "atlas" / n / "summary.json"
        if p.exists():
            summaries.append(json.loads(p.read_text()))
    if not summaries:
        raise SystemExit("no per-repository results yet: run cosmos bench --full first")
    digest = hashlib.sha256(json.dumps(summaries, sort_keys=True).encode()).hexdigest()
    verdicts: dict[str, dict[str, Any]] = {}

    # Weather
    ll = [s["weather"]["loglik"]["hawkes"] - s["weather"]["loglik"]["poisson"] for s in summaries]
    br = [s["weather"]["brier"]["last_year_frequency"] - s["weather"]["brier"]["resample"] for s in summaries]
    verdicts["weather"] = {
        "claim": "Across the corpus, Hawkes beats homogeneous Poisson on held-out log-likelihood, "
        "or the resample forecast beats last-year frequencies on weekly co-change Brier score",
        "result": {
            "hawkes_minus_poisson_per_event": _ci(ll, seed, "ll"),
            "repos_hawkes_wins": sum(x > 0 for x in ll),
            "lastyear_minus_resample_brier": _ci(br, seed, "br"),
            "repos_resample_wins": sum(x > 0 for x in br),
        },
        "negative": float(np.mean(ll)) <= 0 and float(np.mean(br)) <= 0,
    }
    # Wind Tunnel
    wt = [s["windtunnel"]["co-change"] - s["windtunnel"]["windtunnel"] for s in summaries]
    verdicts["windtunnel"] = {
        "claim": "Wind Tunnel costs fewer held-out bits per commit than co-change clustering",
        "result": {
            "cochange_minus_windtunnel_bits": _ci(wt, seed, "wt"),
            "repos_won": sum(x > 0 for x in wt),
            "per_repo": {s["repo"]: s["windtunnel"] for s in summaries},
        },
        "negative": float(np.mean(wt)) <= 0,
    }
    # Limit
    pairs = [(s["debt_ratio"], s["cross_module_share"]) for s in summaries if s["debt_ratio"] is not None]
    rho = spearman([p[0] for p in pairs], [p[1] for p in pairs])
    verdicts["limit"] = {
        "claim": "The debt ratio correlates (Spearman rho >= 0.3) "
        "with the held-out cross-module commit share",
        "result": {
            "spearman_rho": rho,
            "repos": len(pairs),
            "per_repo": {s["repo"]: [s["debt_ratio"], s["cross_module_share"]] for s in summaries},
        },
        "negative": rho is None or rho < 0.3,
    }
    # Hubble
    hp = [(p, y) for s in summaries for p, y in s["hubble"]["pairs"]]
    a = auc([p for p, _ in hp], [bool(y) for _, y in hp])
    verdicts["hubble"] = {
        "claim": "Boundary persistence separates boundaries later merged or removed "
        "from survivors (AUC >= 0.6)",
        "result": {"auc": a, "boundaries": len(hp), "positives": sum(bool(y) for _, y in hp)},
        "negative": a is None or a < 0.6,
    }
    # Holes
    hole_f = [f for s in summaries for f in s["holes"]["hole_fillers"]]
    rand_f = [f for s in summaries for v in s["holes"]["random_fillers"].values() for f in v]
    rate_h = float(np.mean(hole_f)) if hole_f else math.nan
    rate_r = float(np.mean(rand_f)) if rand_f else math.nan
    enrich: float | None = None
    if hole_f and rand_f:
        enrich = rate_h / rate_r if rate_r > 0 else (math.inf if rate_h > 0 else None)
    p_val = None
    if hole_f and rand_f:
        g = rng(seed, "holes-permutation")
        pooled = np.asarray(hole_f + rand_f, dtype=float)
        obs = rate_h - rate_r
        hits = 0
        for _ in range(PERMUTATIONS):
            perm = g.permutation(pooled)
            hits += (perm[: len(hole_f)].mean() - perm[len(hole_f) :].mean()) >= obs
        p_val = float((hits + 1) / (PERMUTATIONS + 1))
    verdicts["holes"] = {
        "claim": "Fillers emerge around holes at least twice as often "
        "as around matched non-hole cycles (p < 0.05)",
        "result": {
            "holes": len(hole_f),
            "random_cycles": len(rand_f),
            "hole_filler_rate": rate_h,
            "random_filler_rate": rate_r,
            "enrichment": None if enrich in (None, math.inf) else enrich,
            "enrichment_infinite": enrich == math.inf,
            "permutation_p": p_val,
        },
        "negative": enrich is None or enrich < 2 or p_val is None or p_val >= 0.05,
    }
    # Redshift
    acc_ratio, tok_share = [], []
    for s in summaries:
        r = s["redshift"]
        al = r["baseline:always-reread"]
        if al["questions"] and al["tokens"]:
            acc_ratio.append(r["ours"]["accuracy"] / max(al["accuracy"], 1e-12))
            tok_share.append(r["ours"]["tokens"] / al["tokens"])
    verdicts["redshift"] = {
        "claim": "Redshift reaches 99% of always-reread accuracy at no more than 50% of its tokens",
        "result": {
            "accuracy_ratio": _ci(acc_ratio, seed, "acc"),
            "token_share": _ci(tok_share, seed, "tok"),
            "repos": len(acc_ratio),
        },
        "negative": not acc_ratio or float(np.mean(acc_ratio)) < 0.99 or float(np.mean(tok_share)) > 0.5,
    }
    # Strata
    ours_b = sum(s["strata"]["strata"] for s in summaries)
    gc_b = sum(s["strata"]["baseline:git-gc-aggressive"] for s in summaries)
    tar_b = sum(s["strata"]["baseline:zstd-19-long-tar"] for s in summaries)
    verdicts["strata"] = {
        "claim": "Strata is smaller than git gc --aggressive, model bytes included",
        "result": {
            "strata_bytes": ours_b,
            "git_gc_bytes": gc_b,
            "zstd_tar_bytes": tar_b,
            "repos_smaller_than_gc": sum(
                s["strata"]["strata"] < s["strata"]["baseline:git-gc-aggressive"] for s in summaries
            ),
            "repos_smaller_than_tar": sum(
                s["strata"]["strata"] < s["strata"]["baseline:zstd-19-long-tar"] for s in summaries
            ),
        },
        "negative": ours_b >= gc_b,
    }
    # Event Horizon: pooled MBB
    runs = []
    for method in ("ours", "baseline:bm25", "baseline:recency"):
        by_budget = {
            b: [x for s in summaries for x in s["horizon"]["scores"][method][str(b)]] for b in BUDGETS
        }
        runs.append(run_points(method, by_budget, seed))
    q: dict[str, dict[int, dict[str, Any]]] = {}
    for r in runs:
        pts: list[dict[str, Any]] = r["points"]  # type: ignore[assignment]
        q[str(r["method"])] = {int(p["budget"]): p for p in pts}
    hz_ok = all(q["ours"][b]["ci_low"] > q["baseline:bm25"][b]["ci_high"] for b in BUDGETS[:2])
    verdicts["horizon"] = {
        "claim": "Event Horizon is above BM25 at the two smallest budgets (non-overlapping 95% CIs)",
        "result": {"points": {m: {str(b): q[m][b] for b in BUDGETS} for m in q}},
        "negative": not hz_ok,
    }
    # Liquid Topology
    lq_m = {
        k: float(np.mean([s["liquid"][k]["multi_unit_deploys"] for s in summaries]))
        for k in summaries[0]["liquid"]
    }
    lq_b = {
        k: float(np.mean([s["liquid"][k]["blast_radius"] for s in summaries])) for k in summaries[0]["liquid"]
    }
    dominated = (
        lq_m["baseline:directories"] <= lq_m["liquid"]
        and lq_b["baseline:directories"] <= lq_b["liquid"]
        and (lq_m["baseline:directories"] < lq_m["liquid"] or lq_b["baseline:directories"] < lq_b["liquid"])
    )
    verdicts["liquid"] = {
        "claim": "Liquid Topology is not dominated by the directory split on both replay metrics",
        "result": {"multi_unit_deploys": lq_m, "blast_radius": lq_b},
        "negative": dominated,
    }

    # Unification: Unified (shared forecast) vs Separate heuristics, five engine metrics across repos.
    def metric(fn: Callable[[dict[str, Any]], tuple[float, float] | None]) -> list[tuple[float, float]]:
        return [v for v in (fn(s) for s in summaries) if v is not None]

    def tpc(r: dict[str, Any]) -> float:
        correct = r["accuracy"] * r["questions"]
        return float(r["tokens"]) / max(float(correct), 1e-9)

    metrics = {
        "redshift_tokens_per_correct_answer": (
            metric(
                lambda s: (
                    (tpc(s["redshift"]["ours"]), tpc(s["redshift"]["baseline:age-ttl"]))
                    if s["redshift"]["ours"]["questions"]
                    else None
                )
            ),
            "lower",
        ),
        "strata_bits_per_commit": (
            metric(
                lambda s: (
                    s["strata"]["strata"] * 8 / s["strata_commits"],
                    s["strata"]["baseline:zstd-19-long-tar"] * 8 / s["strata_commits"],
                )
            ),
            "lower",
        ),
        "horizon_support_recall_at_1000": (
            metric(
                lambda s: (
                    (
                        float(np.mean(s["horizon"]["scores"]["ours"]["1000"])),
                        float(np.mean(s["horizon"]["scores"]["baseline:bm25"]["1000"])),
                    )
                    if s["horizon"]["tasks"]
                    else None
                )
            ),
            "higher",
        ),
        "windtunnel_heldout_bits_per_commit": (
            metric(lambda s: (s["windtunnel"]["windtunnel"], s["windtunnel"]["co-change"])),
            "lower",
        ),
        "liquid_multi_unit_deploys": (
            metric(
                lambda s: (
                    s["liquid"]["liquid"]["multi_unit_deploys"],
                    s["liquid"]["baseline:directories"]["multi_unit_deploys"],
                )
            ),
            "lower",
        ),
    }
    rows = {}
    wins = 0
    for k, (vals, better) in metrics.items():
        u = _ci([v[0] for v in vals], seed, f"u-{k}")
        sep = _ci([v[1] for v in vals], seed, f"s-{k}")
        diff = _ci([v[0] - v[1] for v in vals], seed, f"d-{k}")
        beat = (u[2] < sep[1]) if better == "lower" else (u[1] > sep[2])
        wins += beat
        rows[k] = {
            "better": better,
            "unified": u,
            "separate": sep,
            "paired_difference": diff,
            "unified_wins": beat,
            "repos": len(vals),
        }
    unification = {
        "claim": "One shared forecast beats separately tuned engines on at least 4 of 5 metrics "
        "(non-overlapping 95% CIs across the corpus)",
        "result": {"metrics": rows, "wins": wins},
        "negative": wins < 4,
    }

    certs = certs_dir or root / "certificates"
    command = f"cosmos bench --full --aggregate --seed {seed}"
    for kind, v in [*verdicts.items(), ("unification", unification)]:
        c = cert.make(
            kind,
            v["claim"],
            "corpus",
            f"{len(summaries)} repositories",
            digest,
            seed,
            command,
            v["result"],
            "negative" if v["negative"] else "pass",
            False,
        )
        cert.write(c, certs, f"{kind}-corpus")
    mbb = document(
        runs,
        seed,
        "cosmos bench --full --out results/mbb.json",
        {
            "corpus": [s["repo"] for s in summaries],
            "test_years": {s["repo"]: s["test_year"] for s in summaries},
        },
    )
    mbb_path = out or root / "mbb.json"
    _write(mbb_path, mbb)
    ledger_doc = {
        "ledger_version": 1,
        "generated_by": "cosmos bench --full",
        "repos": [s["ledger"] for s in summaries],
    }
    _write(mbb_path.parent / "ledger.json", ledger_doc)
    corpus_doc = {
        "repos": [
            {k: s[k] for k in ("repo", "sha", "test_year", "commits", "train", "test", "verdicts")}
            for s in summaries
        ],
        "verdicts": {
            k: ("negative" if v["negative"] else "pass")
            for k, v in [*verdicts.items(), ("unification", unification)]
        },
        "results": {k: v["result"] for k, v in [*verdicts.items(), ("unification", unification)]},
    }
    _write(mbb_path.parent / "corpus.json", corpus_doc)
    return corpus_doc
