from __future__ import annotations

import numpy as np
import pytest

from cosmos import windtunnel as wt
from cosmos.code_length import stream_length
from cosmos.mining import as_built_map, mine
from cosmos.rng import rng
from cosmos.synth import Truth, synth_repo
from cosmos.weather.forecast import auto_split


@pytest.fixture(scope="module", params=[2, 7])
def universe(request):
    repo = synth_repo(request.param, "full")
    commits, _ = mine(repo)
    truth = Truth.load(repo)
    split = auto_split(commits)
    result, maps, _ = wt.run(commits, split, request.param, samples=100, truth=truth.modules)
    return commits, truth, split, result, maps


def test_wind_tunnel_recovers_the_planted_modules(universe):
    _, _, _, result, _ = universe
    assert result["ari_vs_planted"]["windtunnel"] >= 0.8


def test_wind_tunnel_beats_as_built_on_held_out_bits(universe):
    _, _, _, result, _ = universe
    bits = {c["candidate"]: c["bits_per_commit"] for c in result["candidates"]}
    assert bits["windtunnel"]["ci_high"] < bits["as-built"]["ci_low"]


def test_planted_map_beats_as_built_and_random_maps_with_the_same_k(universe):
    commits, truth, split, _, _ = universe
    test = [c.files for c in commits if split <= c.t < split + 365 * 86_400]
    files = sorted({f for c in commits for f in c.files})
    planted = {f: truth.modules.get(f, "other") for f in files}
    as_built = as_built_map(files)
    test = [[f for f in fs if f in planted] for fs in test]
    planted_bits = stream_length(test, planted)
    assert planted_bits < stream_length(test, as_built)
    k = len(set(planted.values()))
    g = rng(0, "random-map")
    for _ in range(20):
        labels = g.integers(0, k, size=len(files))
        random_map = {f: f"r{int(x)}" for f, x in zip(files, labels, strict=True)}
        assert planted_bits < stream_length(test, random_map)


def test_objective_deltas_match_full_recomputation():
    files = [f"m{m}/f{i}" for m in range(3) for i in range(4)]
    fps = [(("m0/f0", "m0/f1"), 2.0), (("m1/f0", "m2/f3", "m2/f1"), 1.5), (("m0/f3", "m1/f1"), 0.5)]
    obj = wt.Objective(files, fps, {f: f.split("/")[0] for f in files})
    g = rng(1, "moves")
    for _ in range(30):
        i = int(g.integers(len(files)))
        b = int(g.integers(obj.next_label + 1))
        before = obj.total()
        d = obj.delta(i, b)
        obj.move(i, b)
        assert np.isclose(obj.total() - before, d)


def test_adjusted_rand_index():
    assert wt.adjusted_rand_index(list("aabb"), list("xxyy")) == 1.0
    assert abs(wt.adjusted_rand_index(list("aabbcc"), list("abcabc"))) < 0.5
