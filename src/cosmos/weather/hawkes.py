"""Multivariate Hawkes process with an exponential kernel.

``lambda_i(t) = mu_i + sum_j sum_{t_k^j < t} alpha[i, j] * beta * exp(-beta * (t - t_k^j))``

Times are in days. ``alpha[i, j]`` is the expected number of events on ``i`` triggered by one
event on ``j`` (the kernel integrates to 1), so the spectral radius of ``alpha`` is the branching
ratio and must stay below 1 for a stationary process.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray

FloatArr = NDArray[np.float64]
IntArr = NDArray[np.int64]

BETA_GRID = (1.0, 1.0 / 7.0, 1.0 / 30.0)
STATIONARITY_CAP = 0.95


@dataclass
class Hawkes:
    mu: FloatArr
    alpha: FloatArr
    beta: float
    clamped: bool = False

    @property
    def k(self) -> int:
        return int(self.mu.shape[0])

    def spectral_radius(self) -> float:
        return float(np.max(np.abs(np.linalg.eigvals(self.alpha)))) if self.k else 0.0

    def to_json(self) -> dict[str, object]:
        return {
            "mu": [float(x) for x in self.mu],
            "alpha": [[float(x) for x in row] for row in self.alpha],
            "beta": float(self.beta),
            "clamped": self.clamped,
        }

    @staticmethod
    def from_json(d: dict[str, object]) -> Hawkes:
        return Hawkes(
            mu=np.asarray(d["mu"], dtype=np.float64),
            alpha=np.asarray(d["alpha"], dtype=np.float64),
            beta=float(d["beta"]),  # type: ignore[arg-type]
            clamped=bool(d.get("clamped", False)),
        )

    def clamp(self) -> Hawkes:
        """Scale ``alpha`` so the branching ratio is at most 0.95; record that it happened."""
        rho = self.spectral_radius()
        if rho >= STATIONARITY_CAP:
            return Hawkes(self.mu.copy(), self.alpha * (STATIONARITY_CAP / rho), self.beta, clamped=True)
        return self


def excitation_states(t: FloatArr, c: IntArr, k: int, beta: float) -> FloatArr:
    """``S[n, j] = sum_{m < n, c_m = j} beta * exp(-beta (t_n - t_m))`` by recursion, O(N K)."""
    n = t.shape[0]
    out = np.zeros((n, k))
    state = np.zeros(k)
    prev = t[0] if n else 0.0
    for idx in range(n):
        state *= np.exp(-beta * (t[idx] - prev))
        out[idx] = state
        state[c[idx]] += beta
        prev = t[idx]
    return out


def intensity_at(model: Hawkes, t: FloatArr, c: IntArr, at: float) -> FloatArr:
    """Intensity vector at time ``at`` given the events strictly before it."""
    mask = t < at
    lam = model.mu.copy()
    if mask.any():
        w = model.beta * np.exp(-model.beta * (at - t[mask]))
        contrib = np.bincount(c[mask], weights=w, minlength=model.k)
        lam += model.alpha @ contrib
    return lam


def log_likelihood(model: Hawkes, t: FloatArr, c: IntArr, t0: float, t1: float) -> float:
    """Log-likelihood of the events in ``[t0, t1)``, conditioning on every event before ``t0``."""
    sel = t < t1
    t, c = t[sel], c[sel]
    if t.shape[0] == 0:
        return float(-model.mu.sum() * (t1 - t0))
    s = excitation_states(t, c, model.k, model.beta)
    win = t >= t0
    lam = model.mu[c[win]] + np.einsum("nj,nj->n", s[win], model.alpha[c[win]])
    ll = float(np.sum(np.log(np.maximum(lam, 1e-300))))
    # Compensator over [t0, t1).
    start = np.maximum(t0, t)
    integ = np.exp(-model.beta * (start - t)) - np.exp(-model.beta * (t1 - t))
    per_src = np.bincount(c, weights=integ, minlength=model.k)
    comp = float(model.mu.sum() * (t1 - t0) + model.alpha.sum(axis=0) @ per_src)
    return ll - comp


def fit_em(
    t: FloatArr,
    c: IntArr,
    k: int,
    t0: float,
    t1: float,
    beta: float,
    iters: int = 500,
    tol: float = 1e-8,
) -> Hawkes:
    """EM on the branching structure for fixed ``beta`` using events in ``[t0, t1)``."""
    sel = (t >= t0) & (t < t1)
    t, c = t[sel], c[sel]
    span = max(t1 - t0, 1e-9)
    counts = np.bincount(c, minlength=k).astype(np.float64)
    if t.shape[0] == 0:
        return Hawkes(np.full(k, 1e-6), np.zeros((k, k)), beta)
    s = excitation_states(t, c, k, beta)
    g = np.bincount(c, weights=1.0 - np.exp(-beta * (t1 - t)), minlength=k)
    g = np.maximum(g, 1e-12)
    mu = np.maximum(counts / (2.0 * span), 1e-6)
    alpha = np.full((k, k), 0.1 / max(k, 1))
    onehot = np.zeros((t.shape[0], k))
    onehot[np.arange(t.shape[0]), c] = 1.0
    prev_ll = -np.inf
    for _ in range(iters):
        a_rows = alpha[c]
        trig = s * a_rows
        lam = mu[c] + trig.sum(axis=1)
        lam = np.maximum(lam, 1e-300)
        p_bg = mu[c] / lam
        p_src = trig / lam[:, None]
        mu = np.maximum((onehot.T @ p_bg) / span, 1e-9)
        alpha = (onehot.T @ p_src) / g[None, :]
        ll = float(np.sum(np.log(lam)))
        if abs(ll - prev_ll) < tol * max(1.0, abs(ll)):
            break
        prev_ll = ll
    return Hawkes(mu, alpha, beta).clamp()


def fit(t: FloatArr, c: IntArr, k: int, t0: float, t1: float) -> tuple[Hawkes, dict[str, float]]:
    """Choose beta from the grid by held-out likelihood (last 20% of the window), then refit."""
    split = t0 + 0.8 * (t1 - t0)
    scores: dict[str, float] = {}
    best_beta, best_ll = BETA_GRID[0], -np.inf
    for beta in BETA_GRID:
        m = fit_em(t, c, k, t0, split, beta)
        ll = log_likelihood(m, t, c, split, t1)
        scores[f"{beta:.6f}"] = ll
        if ll > best_ll:
            best_beta, best_ll = beta, ll
    return fit_em(t, c, k, t0, t1, best_beta), scores


def poisson(t: FloatArr, c: IntArr, k: int, t0: float, t1: float) -> Hawkes:
    """Homogeneous Poisson model with the same per-module rates (alpha = 0)."""
    sel = (t >= t0) & (t < t1)
    counts = np.bincount(c[sel], minlength=k).astype(np.float64)
    return Hawkes(np.maximum(counts / max(t1 - t0, 1e-9), 1e-9), np.zeros((k, k)), 1.0)


def simulate(
    model: Hawkes,
    t0: float,
    t1: float,
    gen: np.random.Generator,
    history_t: FloatArr | None = None,
    history_c: IntArr | None = None,
    max_events: int = 2_000_000,
) -> tuple[FloatArr, IntArr]:
    """Ogata thinning on ``[t0, t1)``, optionally continuing from a history of events."""
    k = model.k
    state = np.zeros(k)
    if history_t is not None and history_c is not None and history_t.shape[0]:
        m = history_t < t0
        hw = model.beta * np.exp(-model.beta * (t0 - history_t[m]))
        state = np.bincount(history_c[m], weights=hw, minlength=k).astype(np.float64)
    times: list[float] = []
    types: list[int] = []
    now = t0
    mu_sum = float(model.mu.sum())
    col = model.alpha.sum(axis=0)
    while len(times) < max_events:
        bound = mu_sum + float(col @ state)
        if bound <= 0:
            break
        w = gen.exponential(1.0 / bound)
        nxt = now + w
        if nxt >= t1:
            break
        state *= np.exp(-model.beta * w)
        lam = model.mu + model.alpha @ state
        total = float(lam.sum())
        now = nxt
        if gen.random() * bound <= total:
            i = int(gen.choice(k, p=lam / total))
            times.append(now)
            types.append(i)
            state[i] += model.beta
    return np.asarray(times, dtype=np.float64), np.asarray(types, dtype=np.int64)
