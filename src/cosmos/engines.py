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
