from __future__ import annotations

from datetime import UTC, datetime

from cosmos import engines, place
from cosmos.bench.corpus import split_year, year_start
from cosmos.bench.full import auc, filler_emerged, random_cycles, spearman
from cosmos.mining import Commit


def test_split_year_skips_quiet_years():
    def ts(y: int, d: int) -> int:
        return int(datetime(y, 1, 1, tzinfo=UTC).timestamp()) + d * 86_400

    times = [ts(2024, d) for d in range(40)] + [ts(2025, d) for d in range(5)]
    lock = ts(2026, 100)
    assert split_year(times, lock) == 2024
    assert year_start(2024) == ts(2024, 0)


def test_auc_and_spearman():
    assert auc([0.1, 0.2, 0.8, 0.9], [True, True, False, False]) == 1.0
    assert auc([0.5, 0.5], [True, False]) == 0.5
    assert auc([0.1], [True]) is None
    assert spearman([1, 2, 3, 4], [10, 20, 30, 40]) == 1.0
    assert spearman([1, 2], [2, 1]) is None


def test_filler_emergence_needs_a_new_file_coupled_to_most_of_the_ring():
    ring = ["a", "b", "c", "d", "e"]
    known = set(ring) | {"x"}
    test = [
        Commit("1", 0, ("a", "new"), "m"),
        Commit("2", 1, ("b", "c", "new"), "m"),
        Commit("3", 2, ("x", "d"), "m"),
    ]
    assert filler_emerged(ring, test, known)  # new touches a, b, c: 3 of 5 = 60%
    assert not filler_emerged(ring, test[:1], known)
    assert not filler_emerged(ring, [Commit("4", 0, ("a", "b", "c", "x"), "m")], known), "x is not new"


def test_random_cycles_are_length_matched_and_filled_somewhere():
    train = [
        Commit(str(i), i, fs, "m")
        for i, fs in enumerate(
            [("a", "b", "c"), ("c", "d"), ("d", "a"), ("b", "d"), ("a", "b", "c", "d")] * 3
        )
    ]
    cycles = random_cycles(train, 4, 10, 1)
    assert cycles and all(len(c) == 4 and len(set(c)) == 4 for c in cycles)


def test_replay_metrics_and_forecast_units():
    unit_of = {"a/1": "A", "a/2": "A", "b/1": "B"}
    r = place.replay(unit_of, [["a/1"], ["a/1", "b/1"], ["zzz"]])
    assert r == {"commits": 2, "multi_unit_deploys": 0.5, "blast_radius": (2 + 3) / 2}
    futures = [[(1.0, ("a/1", "b/1")), (8.0, ("a/2",)), (15.0, ("a/1", "b/1"))]] * 3
    units, mi = place.forecast_units(futures, {"a/1": "a", "a/2": "a", "b/1": "b"})
    assert units == [["a", "b"]] and mi[("a", "b")] > place.THETA_MI


def test_weather_kill_and_liquid_run_on_a_synthetic_universe():
    result, verdict, _ = engines.weather_kill("synth:7:full", "auto", 7, 20)
    assert set(result["heldout_loglik_per_event"]) == {"hawkes", "poisson"}
    assert verdict in ("pass", "negative") and result["test_commits"] > 100
    lq, lv, _ = engines.liquid("synth:7:full", "auto", 7, 20)
    assert set(lq["strategies"]) == {"liquid", "baseline:directories", "baseline:monolith"}
    assert lq["strategies"]["baseline:monolith"]["multi_unit_deploys"] == 0.0
    assert lv in ("pass", "negative")


def _summary(name: str, k: int) -> dict:
    scores = {
        m: {str(b): [0.9 - 0.1 * (m != "ours") for _ in range(30)] for b in (1000, 2000, 4000, 8000, 16000)}
        for m in ("ours", "baseline:bm25", "baseline:recency")
    }
    return {
        "repo": name,
        "sha": "0" * 40,
        "test_year": 2025,
        "commits": 100,
        "train": 80,
        "test": 20,
        "verdicts": {},
        "weather": {
            "loglik": {"hawkes": -1.0, "poisson": -1.2},
            "brier": {"resample": 0.1, "last_year_frequency": 0.2},
        },
        "windtunnel": {"as-built": 15.0, "co-change": 14.0, "windtunnel": 13.0 + 0.01 * k},
        "debt_ratio": 1.0 + k,
        "cross_module_share": 0.1 * k,
        "hubble": {"plateaus": 2, "boundaries": 2, "positives": 1, "pairs": [[0.1, True], [0.9, False]]},
        "holes": {"holes": 1, "hole_fillers": [True], "random_fillers": {"5": [False] * 20}},
        "redshift": {
            "ours": {"accuracy": 1.0, "tokens": 30, "questions": 10},
            "baseline:always-reread": {"accuracy": 1.0, "tokens": 100, "questions": 10},
            "baseline:age-ttl": {"accuracy": 0.99, "tokens": 60, "questions": 10},
        },
        "strata": {"strata": 10, "baseline:git-gc-aggressive": 30, "baseline:zstd-19-long-tar": 20},
        "strata_commits": 100,
        "horizon": {"tasks": 30, "scores": scores},
        "liquid": {
            "liquid": {"multi_unit_deploys": 0.1, "blast_radius": 10.0},
            "baseline:directories": {"multi_unit_deploys": 0.2, "blast_radius": 12.0},
            "baseline:monolith": {"multi_unit_deploys": 0.0, "blast_radius": 50.0},
        },
        "ledger": {"repo": name, "terms": []},
    }


def test_aggregate_pools_results_and_writes_every_verdict(tmp_path, monkeypatch):
    import json

    from cosmos.bench import full

    monkeypatch.setattr(full, "entries", lambda: [{"name": f"r{i}"} for i in range(5)])
    for i in range(5):
        (tmp_path / "atlas" / f"r{i}").mkdir(parents=True)
        (tmp_path / "atlas" / f"r{i}" / "summary.json").write_text(json.dumps(_summary(f"r{i}", i)))
    doc = full.aggregate(7, tmp_path, tmp_path / "mbb.json")
    v = doc["verdicts"]
    assert (
        v["windtunnel"] == "pass" and v["limit"] == "pass" and v["hubble"] == "pass" and v["strata"] == "pass"
    )
    assert (
        v["horizon"] == "pass"
        and v["liquid"] == "pass"
        and v["redshift"] == "pass"
        and v["weather"] == "pass"
    )
    assert v["holes"] == "pass" and v["unification"] in ("pass", "negative")
    certs = sorted(p.name for p in (tmp_path / "certificates").glob("*.json"))
    assert len(certs) == 10 and "unification-corpus.json" in certs
    mbb = json.loads((tmp_path / "mbb.json").read_text())
    assert mbb["runs"][0]["points"][0]["n"] == 150
    again = full.aggregate(7, tmp_path, tmp_path / "mbb2.json", tmp_path / "c2")
    assert again == doc, "the aggregate is deterministic"
