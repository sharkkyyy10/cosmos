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


_WT: dict[tuple[str, int, int, int, bool], tuple[dict[str, Any], dict[str, dict[str, str]], list[Any]]] = {}


def wind(
    repo: str, commits: list[Commit], split: int, seed: int, samples: int, truth: Truth | None = None
) -> tuple[dict[str, Any], dict[str, dict[str, str]], list[Any]]:
    """``windtunnel.run`` memoised per process, so Limit, Hubble and Event Horizon reuse one forecast."""
    from cosmos import windtunnel as wt

    key = (repo, split, seed, samples, truth is not None)
    if key not in _WT:
        _WT[key] = wt.run(commits, split, seed, samples, truth.modules if truth else None)
    return _WT[key]


def windtunnel(repo: str, split: str, seed: int, samples: int) -> tuple[dict[str, Any], str, list[Commit]]:
    path, commits = load(repo)
    truth = truth_of(path)
    result, _, _ = wind(repo, commits, split_at(split, commits), seed, samples, truth)
    bits = {c["candidate"]: c["bits_per_commit"]["mean"] for c in result["candidates"]}
    verdict = "pass" if bits["windtunnel"] < bits["co-change"] else "negative"
    if truth is not None:
        ok = bits["windtunnel"] < bits["as-built"] and result["ari_vs_planted"]["windtunnel"] >= 0.8
        verdict = "pass" if ok else "fail"
    return result, verdict, commits


def limit(repo: str, split: str, seed: int, samples: int) -> tuple[dict[str, Any], str, list[Commit]]:
    from cosmos import limit as lm
    from cosmos.weather.forecast import cochange_from_pool

    _, commits = load(repo)
    sp = split_at(split, commits)
    _, maps, pool = wind(repo, commits, sp, seed, samples)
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
    _, maps, pool = wind(repo, commits, sp, seed, samples)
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


def redshift(repo: str, seed: int, split: str | None = None) -> tuple[dict[str, Any], str, list[Commit]]:
    """Replay the memory benchmark; with ``split``, only over the year after it (weather fitted before)."""
    from cosmos.bench import redshift as rb
    from cosmos.weather.forecast import YEAR_DAYS, auto_split, fit
    from cosmos.weather.temperature import surprises

    path, commits = load(repo)
    sp = auto_split(commits) if split is None else split_at(split, commits)
    w = fit(commits, sp)
    if split is not None:
        end = sp + int(YEAR_DAYS * 86_400)
        commits = [c for c in commits if c.t < end]
        start = max(0, sum(1 for c in commits if c.t < sp) - 1)
    else:
        start = 6 if truth_of(path) is not None else None  # type: ignore[assignment]
    bits = surprises(commits, w)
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


def horizon(
    repo: str, seed: int, limit: int | None = None, split: str | None = None
) -> tuple[dict[str, Any], str, list[Commit]]:
    """Event Horizon on held-out commits: support recall (the MBB metric) and strict full-file recall."""
    import numpy as np

    from cosmos.bench.mbb import BUDGETS, run_points
    from cosmos.bench.quick import SPLIT_FRACTION, ours_for
    from cosmos.gitio import BlobReader
    from cosmos.horizon import baseline_bm25, baseline_recency, build_tasks, support_recall

    path, commits = load(repo)
    if split is None:
        split_idx = int(len(commits) * SPLIT_FRACTION)
    else:
        sp = split_at(split, commits)
        commits = [c for c in commits if c.t < sp + 365 * 86_400]
        split_idx = sum(1 for c in commits if c.t < sp)
    tasks = build_tasks(path, commits, split_idx, limit)
    methods = {
        "ours": ours_for(commits, split_idx, seed),
        "baseline:bm25": baseline_bm25,
        "baseline:recency": baseline_recency,
    }
    runs, strict, over = [], {}, 0
    per_task: dict[str, dict[str, list[float]]] = {}
    pack_tokens: dict[str, dict[str, float]] = {}
    with BlobReader(path) as blobs:
        for name, fn in methods.items():
            support: dict[int, list[float]] = {}
            full: dict[int, float] = {}
            for b in BUDGETS:
                packs = [(t, fn(t, b, blobs)) for t in tasks]
                over += sum(p.used > b for _, p in packs)
                support[b] = [support_recall(t, p) for t, p in packs]
                pack_tokens.setdefault(name, {})[str(b)] = (
                    float(np.mean([p.used for _, p in packs])) if packs else 0.0
                )
                files = [
                    sum(1 for x in t.targets if any(i.kind == "file" and i.path == x for i in p.items))
                    / len(t.targets)
                    for t, p in packs
                ]
                full[b] = float(np.mean(files)) if files else 0.0
            runs.append(run_points(name, support, seed))
            per_task[name] = {str(b): [round(x, 4) for x in v] for b, v in support.items()}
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
        "split_index": split_idx,
        "budgets": list(BUDGETS),
        "runs": runs,
        "scores": per_task,
        "mean_pack_tokens": pack_tokens,
        "full_file_recall": strict,
        "budget_overruns": over,
        "metric": "support recall: a touched file counts if its full text or at least one verbatim cited "
        "line (path:line) is in the pack; full_file_recall counts only whole files",
    }
    return result, "pass" if ok else "negative", commits


def _weekly_pairs(fps: list[tuple[float, tuple[str, ...]]], assign: dict[str, str], mods: list[str]) -> Any:
    import numpy as np

    idx = {m: i for i, m in enumerate(mods)}
    grid = np.zeros((52, len(mods), len(mods)), dtype=bool)
    for t, fp in fps:
        w = min(max(int(t // 7), 0), 51)
        ms = sorted({idx[assign[f]] for f in fp if f in assign})
        for a in range(len(ms)):
            for b in range(a + 1, len(ms)):
                grid[w, ms[a], ms[b]] = True
    return grid


def weather_kill(repo: str, split: str, seed: int, samples: int) -> tuple[dict[str, Any], str, list[Commit]]:
    """Held-out (test-year) checks: Hawkes vs homogeneous Poisson log-likelihood per event, and
    resample-forecast vs last-year-frequency Brier score on weekly module-pair co-change."""
    import numpy as np

    from cosmos.mining import as_built_map
    from cosmos.weather import hawkes as hk
    from cosmos.weather.forecast import YEAR_DAYS, days, fit

    _, commits = load(repo)
    sp = split_at(split, commits)
    end = sp + int(YEAR_DAYS * 86_400)
    train = [c for c in commits if c.t < sp]
    assign = as_built_map(f for c in train for f in c.files)
    w = fit(commits, sp, assign=assign)
    fm = w.footprints
    known = [c for c in commits if c.t < end and fm.key(c.files)]
    t = np.asarray([days(c.t) for c in known])
    cs = np.asarray([fm.primary(c.files) for c in known], dtype=np.int64)
    t0, t1, t2 = float(t[0]), days(sp), days(end)
    n_test = max(int(np.sum((t >= t1) & (t < t2))), 1)
    poisson = hk.poisson(t, cs, len(w.modules), t0, t1)
    ll_h = hk.log_likelihood(w.model, t, cs, t1, t2) / n_test
    ll_p = hk.log_likelihood(poisson, t, cs, t1, t2) / n_test
    mods = w.modules
    test_fp = [((c.t - sp) / 86_400.0, fm.key(c.files)) for c in known if sp <= c.t < end]
    last = [
        ((c.t - (sp - int(YEAR_DAYS * 86_400))) / 86_400.0, fm.key(c.files))
        for c in train
        if c.t >= sp - YEAR_DAYS * 86_400
    ]
    outcome = _weekly_pairs(test_fp, assign, mods)
    freq = _weekly_pairs(last, assign, mods).mean(axis=0)
    resample = w.__class__(**{**w.__dict__, "kind": "resample"})
    probs = np.mean(
        [_weekly_pairs(f, assign, mods) for f in resample.futures(samples, YEAR_DAYS, seed)], axis=0
    ).mean(axis=0)
    iu = np.triu_indices(len(mods), 1)

    def brier(p: Any) -> float:
        return float(
            np.mean((np.broadcast_to(p, outcome.shape)[:, iu[0], iu[1]] - outcome[:, iu[0], iu[1]]) ** 2)
        )

    result = {
        "split_unix": sp,
        "test_commits": n_test,
        "modules": len(mods),
        "chosen": w.kind,
        "beta_per_day": w.model.beta,
        "heldout_loglik_per_event": {"hawkes": ll_h, "poisson": ll_p},
        "brier_weekly_module_pairs": {"resample": brier(probs), "last_year_frequency": brier(freq)},
    }
    killed = ll_h <= ll_p and brier(probs) >= brier(freq)
    return result, "negative" if killed else "pass", commits


def liquid(repo: str, split: str, seed: int, samples: int) -> tuple[dict[str, Any], str, list[Commit]]:
    """Liquid Topology replay over the test year against one unit per top-level directory and a monolith.
    There is no runtime telemetry or Visa for these repositories, so units come from change independence
    alone (every remote edge is assumed certified)."""
    from cosmos import place
    from cosmos.mining import as_built_map, module_of
    from cosmos.weather.forecast import YEAR_DAYS, fit

    _, commits = load(repo)
    sp = split_at(split, commits)
    end = sp + int(YEAR_DAYS * 86_400)
    train = [c for c in commits if c.t < sp]
    files = sorted({f for c in train for f in c.files})
    assign = as_built_map(files)
    w = fit(commits, sp, assign=assign)
    units, mi = place.forecast_units(w.futures(samples, YEAR_DAYS, seed), assign)
    unit_name = {m: f"u{i}" for i, g in enumerate(units) for m in g}
    strategies = {
        "liquid": {f: unit_name[assign[f]] for f in files},
        "baseline:directories": {f: module_of(f, 1) for f in files},
        "baseline:monolith": dict.fromkeys(files, "all"),
    }
    test = [c.files for c in commits if sp <= c.t < end]
    rows = {k: {"units": len(set(v.values())), **place.replay(v, test)} for k, v in strategies.items()}
    ours, dirs = rows["liquid"], rows["baseline:directories"]
    dominated = (
        dirs["multi_unit_deploys"] <= ours["multi_unit_deploys"]
        and dirs["blast_radius"] <= ours["blast_radius"]
        and (
            dirs["multi_unit_deploys"] < ours["multi_unit_deploys"]
            or dirs["blast_radius"] < ours["blast_radius"]
        )
    )
    result = {
        "split_unix": sp,
        "theta_mi_bits": place.THETA_MI,
        "strategies": rows,
        "units": [sorted(g) for g in units],
        "max_mi_bits": max(mi.values(), default=0.0),
    }
    return result, "negative" if dominated else "pass", commits


PLANTED_FINDINGS = [
    "cart->checkout:unknown-property",
    "catalog->cart:reorder-arrays",
    "pricing->cart:numeric-spelling",
]


def constellation(seed: int, cert_dir: Path, out: Path) -> dict[str, str]:
    """Run Cosmos.Tool's visa and seismo on the Constellation sample and certify both results."""
    import hashlib
    import json
    import subprocess
    import tempfile

    root = Path(__file__).resolve().parents[2]
    tool = [
        "dotnet",
        "run",
        "--project",
        str(root / "dotnet/src/Cosmos.Tool"),
        "-c",
        "Release",
        "--no-build",
        "--",
    ]
    with tempfile.TemporaryDirectory(prefix="constellation-") as tmp:
        for verb in ("visa", "seismo"):
            subprocess.run(
                [*tool, verb, "--sample", "constellation", "--seed", str(seed), "--out", f"{tmp}/{verb}"],
                check=True,
                capture_output=True,
            )
        visas = [json.loads(p.read_text()) for p in sorted(Path(tmp, "visa").glob("*.json"))]
        findings = json.loads(Path(tmp, "seismo", "findings.json").read_text())
        contracts = {p.name: p.read_text() for p in sorted(Path(tmp, "seismo", "Contracts").glob("*.cs"))}
    sources = sorted((root / "dotnet/samples/Constellation").glob("*.cs"))
    data = hashlib.sha256(b"".join(p.read_bytes() for p in sources)).hexdigest()
    visa_result = {
        "edges": [
            {
                "caller": v["caller"],
                "callee": v["callee"],
                "verdict": v["verdict"],
                "failed_faults": sorted({r["fault"] for r in v["results"] if not r["passed"]}),
            }
            for v in visas
        ]
    }
    denied = [(e["caller"], e["callee"]) for e in visa_result["edges"] if e["verdict"] == "denied"]
    found = sorted(f"{f['provider']}->{f['consumer']}:{f['perturbation']}" for f in findings["findings"])
    seismo_result = {
        "scenarios": findings["scenarios"],
        "findings": found,
        "planted": PLANTED_FINDINGS,
        "contract_files": sorted(contracts),
    }
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(
        json.dumps({"visa": visa_result, "seismo": seismo_result, "contracts": contracts}, indent=2) + "\n"
    )
    command = f"cosmos constellation --seed {seed}"
    verdicts = {
        "visa": "pass" if denied == [("checkout", "pricing")] else "fail",
        "seismo": "pass" if found == PLANTED_FINDINGS else "fail",
    }
    for kind, claim, result in (
        (
            "visa",
            "Visa denies exactly the planted unprotected edge (checkout -> pricing) and grants the rest",
            visa_result,
        ),
        ("seismo", "Seismograph finds exactly the three planted hidden assumptions", seismo_result),
    ):
        c = cert.make(
            kind,
            claim,
            "constellation",
            "dotnet/samples/Constellation",
            data,
            seed,
            command,
            result,
            verdicts[kind],
            True,
        )
        cert.write(c, cert_dir, f"{kind}-constellation")
    return verdicts
