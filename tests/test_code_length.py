from __future__ import annotations

import itertools
import math

from hypothesis import given, settings
from hypothesis import strategies as st

from cosmos.code_length import (
    commit_length,
    commit_parts,
    gamma,
    log2_comb,
    map_length,
    module_sizes,
    stream_length,
    total_length,
)


def test_gamma_and_hand_computed_examples():
    assert [gamma(x) for x in (1, 2, 3, 4, 7, 8, 1024)] == [1, 3, 3, 5, 5, 7, 21]
    assign = {"a1": "a", "a2": "a", "a3": "a", "b1": "b"}
    # L(A) = gamma(2) + 4 * log2(2) = 3 + 4
    assert map_length(assign) == 7
    # one module touched: gamma(1) + log2 C(2,1) + gamma(2) + log2 C(3,2) = 1 + 1 + 3 + log2 3
    assert math.isclose(commit_length(["a1", "a2"], assign), 5 + math.log2(3))
    # both modules: gamma(2) + log2 C(2,2) + [gamma(1) + log2 3] + [gamma(1) + 0] = 3 + 0 + 1 + log2 3 + 1
    assert math.isclose(commit_length(["a1", "b1"], assign), 5 + math.log2(3))
    g, c = commit_parts(["a1", "b1"], assign)
    assert math.isclose(g + c, commit_length(["a1", "b1"], assign)) and g == 3


def _assignments(n: int, k: int):
    for labels in itertools.product(range(k), repeat=n):
        if len(set(labels)) == k:
            yield {f"f{i}": f"m{m}" for i, m in enumerate(labels)}


def test_kraft_sum_is_at_most_one_exhaustively():
    for k in range(1, 5):
        for n in range(k, 7):
            seen = set()
            for assign in _assignments(n, k):
                sizes = tuple(sorted(module_sizes(assign).values()))
                if sizes in seen:
                    continue
                seen.add(sizes)
                files = sorted(assign)
                total = 0.0
                for r in range(1, n + 1):
                    for fs in itertools.combinations(files, r):
                        total += 2.0 ** -commit_length(fs, assign)
                assert total <= 1.0 + 1e-12, (k, n, sizes, total)


@settings(max_examples=200, deadline=None)
@given(
    sizes=st.lists(st.integers(1, 9), min_size=2, max_size=6),
    data=st.data(),
)
def test_merging_two_modules_changes_an_inside_commit_exactly_as_the_formula_predicts(sizes, data):
    assign = {f"m{m}/f{i}": f"m{m}" for m, n in enumerate(sizes) for i in range(n)}
    k = len(sizes)
    a, b = data.draw(st.sampled_from([(i, j) for i in range(k) for j in range(k) if i != j]))
    inside = [f for f in assign if assign[f] == f"m{a}"]
    f = data.draw(st.integers(1, len(inside)))
    commit = inside[:f]
    merged = {x: (f"m{a}" if m == f"m{b}" else m) for x, m in assign.items()}
    before, after = commit_length(commit, assign), commit_length(commit, merged)
    na, nb = sizes[a], sizes[b]
    predicted = math.log2(k - 1) - math.log2(k) + log2_comb(na + nb, f) - log2_comb(na, f)
    assert math.isclose(after - before, predicted, abs_tol=1e-9)


@given(st.lists(st.integers(1, 6), min_size=1, max_size=5), st.data())
def test_lengths_are_positive_and_additive(sizes, data):
    assign = {f"m{m}/f{i}": f"m{m}" for m, n in enumerate(sizes) for i in range(n)}
    files = sorted(assign)
    commits = [
        data.draw(st.lists(st.sampled_from(files), min_size=1, max_size=len(files), unique=True))
        for _ in range(3)
    ]
    lengths = [commit_length(c, assign) for c in commits]
    assert all(x > 0 for x in lengths)
    assert math.isclose(stream_length(commits, assign), sum(lengths))
    assert math.isclose(total_length(commits, assign), map_length(assign) + sum(lengths))


def test_extremes_are_punished():
    files = [f"m{m}/f{i}" for m in range(4) for i in range(6)]
    planted = {f: f.split("/")[0] for f in files}
    one = dict.fromkeys(files, "all")
    each = {f: f for f in files}
    commits = [[f"m{m}/f{i}", f"m{m}/f{(i + 1) % 6}"] for m in range(4) for i in range(6)] * 3
    assert total_length(commits, planted) < total_length(commits, one)
    assert total_length(commits, planted) < total_length(commits, each)
