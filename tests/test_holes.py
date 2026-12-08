from __future__ import annotations

import math
from itertools import combinations

import pytest

from cosmos.holes.complex import Complex, build
from cosmos.holes.persistence import compute
from cosmos.holes.report import MIN_PERSISTENCE, find
from cosmos.mining import Commit, mine
from cosmos.rng import rng
from cosmos.synth import Truth, synth_repo

REPOS = [(s, "full") for s in range(1, 11)] + [(7, "quick")]


@pytest.fixture(scope="module")
def analysed():
    out = []
    for seed, size in REPOS:
        repo = synth_repo(seed, size)
        commits, _ = mine(repo)
        res, cx, bars = find(commits)
        out.append((seed, size, set(Truth.load(repo).ring), res, cx, bars))
    return out


def _files(cx: Complex, bar) -> set[str]:
    return {cx.vertices[v] for e in bar.cycle for v in e}


def test_the_planted_ring_is_the_most_persistent_h1_class(analysed):
    for seed, size, ring, _, cx, bars in analysed:
        top = max((b for b in bars if b.dim == 1), key=lambda b: b.persistence)
        assert _files(cx, top) == ring, (seed, size)


def test_no_hole_is_reported_on_the_clean_modules(analysed):
    for seed, size, ring, res, _, _ in analysed:
        for hole in res["holes"]:
            assert set(hole["files"]) == ring, (seed, size, hole["files"])


def test_the_ring_is_reported_on_the_canonical_repo_and_most_others(analysed):
    reported = {
        (seed, size): any(set(h["files"]) == ring for h in res["holes"])
        for seed, size, ring, res, _, _ in analysed
    }
    assert reported[(7, "full")]
    assert sum(reported[(s, "full")] for s in range(1, 11)) >= 8


def test_the_filtration_is_valid_and_triangles_come_from_commits(analysed):
    _, _, _, _, cx, _ = analysed[6]
    for s, v in cx.values.items():
        assert 0.0 <= v <= 1.0
        for face in combinations(s, len(s) - 1) if len(s) > 1 else []:
            assert cx.values[face] <= v + 1e-12
    commits = [
        Commit("a", 0, ("x", "y", "z"), "m"),
        Commit("b", 1, ("x", "w"), "m"),
        Commit("c", 2, ("w", "z"), "m"),
    ]
    small = build(commits)
    tris = [s for s in small.values if len(s) == 3]
    assert [tuple(small.vertices[i] for i in t) for t in tris] == [("x", "y", "z")]


def test_a_ring_without_triples_is_an_essential_class():
    ring = ["a", "b", "c", "d"]
    commits = [
        Commit(f"s{i}{k}", 86_400 * (i + 4 * k), (ring[i], ring[(i + 1) % 4]), "m")
        for k in range(3)
        for i in range(4)
    ]
    bars = [b for b in compute(build(commits)) if b.dim == 1]
    assert len(bars) == 1 and math.isinf(bars[0].death)
    once = [*commits, Commit("t", 10**6, ("a", "b", "c", "d"), "m")]
    weak = [b for b in compute(build(once)) if b.dim == 1]
    assert all(not math.isinf(b.death) for b in weak), "any commit with all four files fills the loop"
    often = commits + [Commit(f"t{k}", 10**6 + k, ("a", "b", "c", "d"), "m") for k in range(6)]
    strong = [b for b in compute(build(often)) if b.dim == 1]
    assert max(b.persistence for b in strong) < min(MIN_PERSISTENCE, max(b.persistence for b in weak))


def _random_complex(seed: int) -> Complex:
    g = rng(seed, "gudhi")
    n = int(g.integers(4, 9))
    values: dict[tuple[int, ...], float] = {(i,): 0.0 for i in range(n)}
    for e in combinations(range(n), 2):
        if g.random() < 0.6:
            values[e] = round(float(g.random()), 3)
    for t in combinations(range(n), 3):
        es = list(combinations(t, 2))
        if all(e in values for e in es) and g.random() < 0.4:
            values[t] = round(max(values[e] for e in es) + float(g.random()) * 0.3, 3)
    for v in range(n):
        inc = [x for e, x in values.items() if len(e) == 2 and v in e]
        values[(v,)] = min(inc) if inc else 0.0
    return Complex([f"v{i}" for i in range(n)], values)


def test_barcodes_match_gudhi_on_random_complexes():
    gudhi = pytest.importorskip("gudhi")
    for seed in range(50):
        cx = _random_complex(seed)
        st = gudhi.SimplexTree()
        for s, v in cx.values.items():
            st.insert(list(s), filtration=v)
        theirs = sorted(
            (d, round(b, 9), math.inf if math.isinf(e) else round(e, 9))
            for d, (b, e) in st.persistence(homology_coeff_field=2, persistence_dim_max=True)
            if d <= 1 and e - b > 0
        )
        ours = sorted(
            (b.dim, round(b.birth, 9), b.death if math.isinf(b.death) else round(b.death, 9))
            for b in compute(cx)
        )
        assert ours == theirs, seed
