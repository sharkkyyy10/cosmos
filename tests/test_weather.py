from __future__ import annotations

import numpy as np
import pytest

from cosmos.mining import mine
from cosmos.rng import rng
from cosmos.synth import planted_hawkes, synth_repo
from cosmos.weather import hawkes
from cosmos.weather.forecast import auto_split, cochange_matrix, fit, pooled
from cosmos.weather.temperature import moving_average, surprises


@pytest.fixture(scope="module")
def recovered():
    planted = planted_hawkes(1.0)
    t, c = hawkes.simulate(planted, 0.0, 40_000.0, rng(11, "recovery"))
    fitted, scores = hawkes.fit(t, c, 6, 0.0, 40_000.0)
    return planted, fitted, scores


def test_parameters_are_recovered_within_20_percent(recovered):
    planted, fitted, _ = recovered
    assert fitted.beta == planted.beta
    truth = np.concatenate([planted.mu, planted.alpha.ravel()])
    est = np.concatenate([fitted.mu, fitted.alpha.ravel()])
    assert float(np.median(np.abs(est - truth) / truth)) <= 0.20


def test_strongest_planted_excitation_is_ranked_first(recovered):
    planted, fitted, _ = recovered
    off_p, off_f = planted.alpha.copy(), fitted.alpha.copy()
    np.fill_diagonal(off_p, 0)
    np.fill_diagonal(off_f, 0)
    assert np.unravel_index(np.argmax(off_f), off_f.shape) == np.unravel_index(np.argmax(off_p), off_p.shape)


def test_thinning_matches_the_stationary_rate():
    m = planted_hawkes(1.0)
    stationary = np.linalg.solve(np.eye(6) - m.alpha, m.mu)
    t, c = hawkes.simulate(m, 0.0, 30_000.0, rng(3, "rate"))
    per_module = np.bincount(c, minlength=6) / 30_000.0
    assert np.allclose(per_module, stationary, rtol=0.08)
    assert np.all(np.diff(t) > 0)


def test_stationarity_clamp_scales_to_095_and_records_it():
    m = hawkes.Hawkes(np.array([0.1, 0.1]), np.array([[0.9, 0.3], [0.3, 0.9]]), 1.0)
    clamped = m.clamp()
    assert clamped.clamped and abs(clamped.spectral_radius() - 0.95) < 1e-12
    assert not planted_hawkes().clamp().clamped


def test_hawkes_beats_poisson_on_held_out_likelihood_across_the_synthetic_suite():
    diffs = []
    for seed in range(1, 21):
        commits, _ = mine(synth_repo(seed, "full"))
        w = fit(commits, auto_split(commits))
        diffs.append(w.hawkes_heldout - w.poisson_heldout)
    assert float(np.mean(diffs)) > 0
    assert sum(d > 0 for d in diffs) >= 15


def test_futures_and_temperature_on_the_quick_repo():
    commits, _ = mine(synth_repo(7))
    w = fit(commits, auto_split(commits))
    futures = w.futures(5, seed=1)
    assert all(len(f) > 0 for f in futures)
    assert futures == w.futures(5, seed=1)
    files = sorted(w.assign)
    cw = cochange_matrix(futures, files)
    assert np.allclose(cw, cw.T) and np.all(np.diag(cw) == 0)
    assert abs(sum(wt for _, wt in pooled(futures)) - np.mean([len(f) for f in futures])) < 1e-9
    bits = surprises(commits, w)
    assert len(bits) == len(commits) and all(b > 0 for b in bits)
    avg = moving_average(bits)
    assert len(avg) == len(bits) and abs(avg[0] - bits[0]) < 1e-12
