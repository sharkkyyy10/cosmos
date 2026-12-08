"""Weather: fit the forecaster on a training window and sample futures from it."""

from __future__ import annotations

from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

import numpy as np

from cosmos.mining import Commit, as_built_map
from cosmos.rng import rng
from cosmos.weather import hawkes, resample
from cosmos.weather.footprints import FootprintModel

DAY = 86_400.0
YEAR_DAYS = 365.0
DEFAULT_SAMPLES = 200

Future = list[tuple[float, tuple[str, ...]]]


def days(t: int | float) -> float:
    return float(t) / DAY


def auto_split(commits: Sequence[Commit]) -> int:
    """Default split time: one year before the end, but never before the middle of the history."""
    first, last = commits[0].t, commits[-1].t
    return int(max(first + 0.5 * (last - first), last - YEAR_DAYS * DAY))


def split_at(spec: str, commits: Sequence[Commit]) -> int:
    if spec == "auto":
        return auto_split(commits)
    from datetime import UTC, datetime

    return int(datetime.fromisoformat(spec).replace(tzinfo=UTC).timestamp())


@dataclass
class Weather:
    kind: str  # "hawkes" or "resample"
    assign: dict[str, str]
    modules: list[str]
    model: hawkes.Hawkes
    footprints: FootprintModel
    train: list[Commit]
    t0: float  # days
    t1: float  # days (the split)
    beta_scores: dict[str, float]
    poisson_heldout: float
    hawkes_heldout: float

    @property
    def events(self) -> tuple[np.ndarray, np.ndarray]:
        t = np.asarray([days(c.t) for c in self.train], dtype=np.float64)
        c = np.asarray([self.footprints.primary(c.files) for c in self.train], dtype=np.int64)
        return t, c

    def sample_future(self, horizon_days: float, gen: np.random.Generator) -> Future:
        if self.kind == "resample":
            fps = [self.footprints.key(c.files) for c in self.train]
            return resample.sample([f for f in fps if f], self.t1 - self.t0, horizon_days, gen)
        ht, hc = self.events
        ts, cs = hawkes.simulate(self.model, self.t1, self.t1 + horizon_days, gen, ht, hc)
        pairs = zip(ts, cs, strict=True)
        return [(float(t) - self.t1, self.footprints.sample(int(c), gen)) for t, c in pairs]

    def futures(
        self, n: int = DEFAULT_SAMPLES, horizon_days: float = YEAR_DAYS, seed: int = 7
    ) -> list[Future]:
        return [self.sample_future(horizon_days, rng(seed, "future", k)) for k in range(n)]

    def to_json(self) -> dict[str, Any]:
        return {
            "kind": self.kind,
            "modules": self.modules,
            "train_commits": len(self.train),
            "window_days": [self.t0, self.t1],
            "hawkes": self.model.to_json(),
            "spectral_radius": self.model.spectral_radius(),
            "beta_heldout_loglik": self.beta_scores,
            "heldout_loglik_per_event": {"hawkes": self.hawkes_heldout, "poisson": self.poisson_heldout},
        }


def fit(
    commits: Sequence[Commit], split: int, assign: dict[str, str] | None = None, kind: str = "auto"
) -> Weather:
    """Fit Weather on commits before ``split`` (unix seconds).

    The training window is itself split 80/20 to choose beta and to compare Hawkes with a homogeneous
    Poisson model on held-out likelihood; with ``kind="auto"`` the resample fallback is used if Hawkes
    does not win.
    """
    train = [c for c in commits if c.t < split]
    if not train:
        raise ValueError("no commits before the split")
    assign = assign if assign is not None else as_built_map(f for c in commits for f in c.files)
    modules = sorted(set(assign.values()))
    fm = FootprintModel(assign, modules).fit(c.files for c in train)
    t = np.asarray([days(c.t) for c in train], dtype=np.float64)
    cs = np.asarray([fm.primary(c.files) for c in train], dtype=np.int64)
    t0, t1 = float(t[0]), days(split)
    model, scores = hawkes.fit(t, cs, len(modules), t0, t1)
    inner = t0 + 0.8 * (t1 - t0)
    n_held = max(int(np.sum((t >= inner) & (t < t1))), 1)
    hk = hawkes.fit_em(t, cs, len(modules), t0, inner, model.beta)
    ps = hawkes.poisson(t, cs, len(modules), t0, inner)
    hk_ll = hawkes.log_likelihood(hk, t, cs, inner, t1) / n_held
    ps_ll = hawkes.log_likelihood(ps, t, cs, inner, t1) / n_held
    chosen = kind if kind != "auto" else ("hawkes" if hk_ll > ps_ll else "resample")
    return Weather(chosen, assign, modules, model, fm, train, t0, t1, scores, ps_ll, hk_ll)


def pooled(futures: Sequence[Future]) -> list[tuple[tuple[str, ...], float]]:
    """Distinct future footprints with their mean count per sample."""
    counts: Counter[tuple[str, ...]] = Counter(fp for fut in futures for _, fp in fut)
    n = max(len(futures), 1)
    return sorted(((fp, k / n) for fp, k in counts.items()), key=lambda x: x[0])


def cochange_matrix(futures: Sequence[Future], files: Sequence[str]) -> np.ndarray:
    """``W[u, v]`` = expected number of commits touching both ``u`` and ``v`` per forecast horizon."""
    return cochange_from_pool(pooled(futures), files)


def cochange_from_pool(pool: Sequence[tuple[tuple[str, ...], float]], files: Sequence[str]) -> np.ndarray:
    index = {f: i for i, f in enumerate(files)}
    w = np.zeros((len(files), len(files)))
    for fp, weight in pool:
        idx = [index[f] for f in fp if f in index]
        for a in range(len(idx)):
            for b in range(a + 1, len(idx)):
                w[idx[a], idx[b]] += weight
                w[idx[b], idx[a]] += weight
    return w
