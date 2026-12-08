from __future__ import annotations

import itertools

import numpy as np
from hypothesis import given, settings
from hypothesis import strategies as st
from hypothesis.extra.numpy import arrays

from cosmos.limit import bound, indicator, laplacian, ratio_cut, report


def _partitions(n: int, k: int):
    for labels in itertools.product(range(k), repeat=n):
        if len(set(labels)) == k and labels[0] == 0:
            yield labels


def _graph(n: int, values: np.ndarray) -> np.ndarray:
    w = np.zeros((n, n))
    iu = np.triu_indices(n, 1)
    w[iu] = values[: len(iu[0])]
    return w + w.T


@settings(max_examples=60, deadline=None)
@given(
    n=st.integers(3, 8),
    k=st.sampled_from([2, 3]),
    values=arrays(np.float64, 28, elements=st.floats(0.0, 5.0, allow_nan=False)),
)
def test_brute_force_minimum_ratio_cut_respects_the_bound(n, k, values):
    if k > n:
        return
    w = _graph(n, values)
    best = min(ratio_cut(w, labels) for labels in _partitions(n, k))
    assert best >= bound(w, k) - 1e-9


@settings(max_examples=100, deadline=None)
@given(
    n=st.integers(2, 10),
    values=arrays(np.float64, 45, elements=st.floats(0.0, 3.0, allow_nan=False)),
    data=st.data(),
)
def test_ratio_cut_equals_the_trace_of_the_indicator_quadratic_form(n, values, data):
    w = _graph(n, values)
    labels = data.draw(st.lists(st.integers(0, 3), min_size=n, max_size=n))
    h = indicator(labels)
    assert np.allclose(h.T @ h, np.eye(h.shape[1]))
    assert np.isclose(ratio_cut(w, labels), np.trace(h.T @ laplacian(w) @ h))


def test_report_restricts_to_the_largest_component_and_computes_debt():
    w = np.zeros((7, 7))
    for a, b, x in [(0, 1, 3), (1, 2, 3), (2, 3, 0.5), (3, 4, 3), (4, 5, 3), (0, 2, 1)]:
        w[a, b] = w[b, a] = x
    files = [f"f{i}" for i in range(7)]
    good = {f: ("a" if i < 3 else "b") for i, f in enumerate(files)}
    bad = {f: ("a" if i % 2 else "b") for i, f in enumerate(files)}
    out = report(w, files, {"good": good, "bad": bad}, {})
    assert out["files"] == 6 and "largest connected component" in out["restriction"]
    g, b = out["maps"]["good"], out["maps"]["bad"]
    assert g["holds"] and b["holds"]
    assert 1.0 <= g["debt_ratio"] < b["debt_ratio"]
