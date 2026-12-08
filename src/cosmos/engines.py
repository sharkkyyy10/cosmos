"""Engine runs that produce Atlas files and certificates (shared by the CLI and the benches)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from cosmos import cert
from cosmos.mining import Commit, mine, stream_sha256
from cosmos.synth import Truth, resolve_repo
from cosmos.weather.forecast import split_at


def load(repo: str) -> tuple[Path, list[Commit]]:
    path = resolve_repo(repo)
    commits, _ = mine(path)
    return path, commits


def truth_of(path: Path) -> Truth | None:
    try:
        return Truth.load(path)
    except FileNotFoundError:
        return None


def certify(
    kind: str,
    claim: str,
    repo: str,
    commits: list[Commit],
    seed: int,
    command: str,
    result: dict[str, Any],
    verdict: str,
    cert_dir: Path,
    name: str,
) -> Path:
    c = cert.make(
        kind,
        claim,
        repo,
        f"{commits[0].sha[:12]}..{commits[-1].sha[:12]}",
        stream_sha256(commits),
        seed,
        command,
        result,
        verdict,
        repo.startswith("synth:"),
    )
    return cert.write(c, cert_dir, f"{kind}-{name}")


def windtunnel(repo: str, split: str, seed: int, samples: int) -> tuple[dict[str, Any], str, list[Commit]]:
    from cosmos import windtunnel as wt

    path, commits = load(repo)
    truth = truth_of(path)
    result, _, _ = wt.run(commits, split_at(split, commits), seed, samples, truth.modules if truth else None)
    bits = {c["candidate"]: c["bits_per_commit"]["mean"] for c in result["candidates"]}
    verdict = "pass" if bits["windtunnel"] < bits["co-change"] else "negative"
    if truth is not None:
        ok = bits["windtunnel"] < bits["as-built"] and result["ari_vs_planted"]["windtunnel"] >= 0.8
        verdict = "pass" if ok else "fail"
    return result, verdict, commits


def limit(repo: str, split: str, seed: int, samples: int) -> tuple[dict[str, Any], str, list[Commit]]:
    from cosmos import limit as lm
    from cosmos import windtunnel as wt
    from cosmos.weather.forecast import cochange_from_pool

    _, commits = load(repo)
    sp = split_at(split, commits)
    _, maps, pool = wt.run(commits, sp, seed, samples)
    files = sorted(maps["as-built"])
    w = cochange_from_pool(pool, files)
    activity: dict[str, float] = {}
    for fp, weight in pool:
        for f in fp:
            activity[f] = activity.get(f, 0.0) + weight
    result = lm.report(w, files, {"as-built": maps["as-built"], "windtunnel": maps["windtunnel"]}, activity)
    result["split_unix"] = sp
    verdict = "pass" if all(m["holds"] for m in result["maps"].values()) else "fail"
    return result, verdict, commits


def _levels(truth: Truth, files: list[str]) -> tuple[list[str], list[str]]:
    groups = {m: str(g) for g, members in enumerate(truth.groups) for m in members}
    lvl1 = [truth.modules.get(f, "?") for f in files]
    return lvl1, [groups.get(m, "?") for m in lvl1]


def hubble(repo: str, split: str, seed: int, samples: int) -> tuple[dict[str, Any], str, list[Commit]]:
    from cosmos import hubble as hb
    from cosmos import windtunnel as wt
    from cosmos.weather.forecast import cochange_from_pool

    path, commits = load(repo)
    sp = split_at(split, commits)
    _, maps, pool = wt.run(commits, sp, seed, samples)
    files = sorted(maps["as-built"])
    result, parts = hb.run(cochange_from_pool(pool, files), files, maps["as-built"], seed)
    result["split_unix"] = sp
    verdict = "pass"
    truth = truth_of(path)
    if truth is not None:
        lvl1, lvl2 = _levels(truth, result["files_list"])
        matches = []
        for p in result["plateaus"]:
            lab = [str(x) for x in parts[result["taus"].index(p["from_tau"])]]
            matches.append(
                {
                    "vs_modules": wt.adjusted_rand_index(lab, lvl1),
                    "vs_groups": wt.adjusted_rand_index(lab, lvl2),
                }
            )
        result["planted_levels"] = matches
        ok = len(matches) == 2 and matches[0]["vs_modules"] >= 0.8 and matches[1]["vs_groups"] >= 0.8
        verdict = "pass" if ok else "fail"
    return result, verdict, commits


def holes(repo: str, split: str, seed: int) -> tuple[dict[str, Any], str, list[Commit]]:
    from cosmos.holes.report import find

    path, commits = load(repo)
    sp = split_at(split, commits) if split != "none" else commits[-1].t + 1
    result, _, _ = find([c for c in commits if c.t < sp])
    result["split_unix"] = sp
    verdict = "pass"
    truth = truth_of(path)
    if truth is not None:
        ring = set(truth.ring)
        found = [set(h["files"]) == ring for h in result["holes"]]
        result["planted_ring_reported"] = any(found)
        verdict = "pass" if found and found[0] and all(found) else "fail"
    return result, verdict, commits


def redshift(repo: str, seed: int) -> tuple[dict[str, Any], str, list[Commit]]:
    from cosmos.bench import redshift as rb
    from cosmos.weather.forecast import auto_split, fit
    from cosmos.weather.temperature import surprises

    path, commits = load(repo)
    w = fit(commits, auto_split(commits))
    bits = surprises(commits, w)
    start = 6 if truth_of(path) is not None else None
    result = rb.run(path, commits, bits, seed, start)
    ok = result["accuracy_vs_always"] >= 0.99 and result["token_share_vs_always"] <= 0.5
    return result, "pass" if ok else "negative", commits


def strata(repo: str, seed: int, allow_generators: bool) -> tuple[dict[str, Any], str, list[Commit]]:
    import tempfile

    from cosmos.strata import baselines, codec

    path, commits = load(repo)
    with tempfile.TemporaryDirectory(prefix="strata-") as tmp:
        archive = Path(tmp) / "history.strata"
        stats = codec.pack(path, archive, allow_generators)
        checked = codec.verify(path, archive, allow_generators)
    gc = baselines.git_gc_aggressive(path)
    tz = baselines.zstd_tar(path)
    n = max(stats.commits, 1)
    result = {
        "commits": stats.commits,
        "blob_versions": stats.blobs,
        "blobs_verified_by_sha1": checked,
        "derived_stored_as_generators": stats.derived,
        "sections_bytes": stats.sections,
        "methods": [
            {"method": "strata", "bytes": stats.total, "bits_per_commit": stats.total * 8 / n},
            {"method": "baseline:git-gc-aggressive", "bytes": gc, "bits_per_commit": gc * 8 / n},
            {"method": "baseline:zstd-19-long-tar", "bytes": tz, "bits_per_commit": tz * 8 / n},
        ],
        "notes": "strata counts header, Hawkes parameters, coded stream, messages and contents; "
        "the tar baseline holds blob contents only (no paths, times or messages); "
        "git's pack also holds commit and tree objects",
    }
    ok = checked == stats.blobs and stats.total <= gc
    return result, "pass" if ok else "negative", commits


def horizon(repo: str, seed: int, limit: int | None = None) -> tuple[dict[str, Any], str, list[Commit]]:
    """Event Horizon on held-out commits: support recall (the MBB metric) and strict full-file recall."""
    import numpy as np

    from cosmos.bench.mbb import BUDGETS, run_points
    from cosmos.bench.quick import SPLIT_FRACTION, ours_for
    from cosmos.gitio import BlobReader
    from cosmos.horizon import baseline_bm25, baseline_recency, build_tasks, support_recall

    path, commits = load(repo)
    split = int(len(commits) * SPLIT_FRACTION)
    tasks = build_tasks(path, commits, split, limit)
    methods = {
        "ours": ours_for(commits, split, seed),
        "baseline:bm25": baseline_bm25,
        "baseline:recency": baseline_recency,
    }
    runs, strict, over = [], {}, 0
    with BlobReader(path) as blobs:
        for name, fn in methods.items():
            support: dict[int, list[float]] = {}
            full: dict[int, float] = {}
            for b in BUDGETS:
                packs = [(t, fn(t, b, blobs)) for t in tasks]
                over += sum(p.used > b for _, p in packs)
                support[b] = [support_recall(t, p) for t, p in packs]
                files = [
                    sum(1 for x in t.targets if any(i.kind == "file" and i.path == x for i in p.items))
                    / len(t.targets)
                    for t, p in packs
                ]
                full[b] = float(np.mean(files)) if files else 0.0
            runs.append(run_points(name, support, seed))
            strict[name] = {str(b): v for b, v in full.items()}
    q: dict[str, dict[int, dict[str, Any]]] = {}
    for r in runs:
        points: list[dict[str, Any]] = r["points"]  # type: ignore[assignment]
        q[str(r["method"])] = {int(p["budget"]): p for p in points}
    ours, bm = q["ours"], q["baseline:bm25"]
    ok = all(ours[b]["quality"] >= bm[b]["quality"] for b in BUDGETS)
    ok = ok and all(ours[b]["ci_low"] > bm[b]["ci_high"] for b in BUDGETS[:2]) and over == 0
    result = {
        "tasks": len(tasks),
        "split_index": split,
        "budgets": list(BUDGETS),
        "runs": runs,
        "full_file_recall": strict,
        "budget_overruns": over,
        "metric": "support recall: a touched file counts if its full text or at least one verbatim cited "
        "line (path:line) is in the pack; full_file_recall counts only whole files",
    }
    return result, "pass" if ok else "negative", commits
