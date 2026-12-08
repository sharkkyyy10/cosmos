"""Temperature: per-commit surprise in bits under the forecaster (the Motion term).

``bits = -log2 P(F | history)`` where ``P(F | history) = sum_i pi_i(t) P(F | i)``: ``pi`` is the share of
each module in the Hawkes intensity just before the commit, and ``P(F | i)`` mixes the module's empirical
footprint frequencies so far with the section 7.1 code as an escape. Footprint counts are learned
prequentially (each commit is scored before it is counted), so nothing is scored with hindsight.
"""

from __future__ import annotations

from collections.abc import Sequence

import numpy as np

from cosmos.mining import Commit
from cosmos.weather.footprints import FootprintModel
from cosmos.weather.forecast import Weather, days
from cosmos.weather.hawkes import excitation_states

WINDOW = 30


def surprises(commits: Sequence[Commit], weather: Weather) -> list[float]:
    fm = FootprintModel(weather.assign, weather.modules)
    model = weather.model
    known = [c for c in commits if fm.key(c.files)]
    if not known:
        return []
    t = np.asarray([days(c.t) for c in known], dtype=np.float64)
    cs = np.asarray([fm.primary(c.files) for c in known], dtype=np.int64)
    s = excitation_states(t, cs, model.k, model.beta)
    out: list[float] = []
    for n, c in enumerate(known):
        lam = model.mu + model.alpha @ s[n]
        pi = lam / lam.sum()
        out.append(fm.surprise_bits(c.files, pi))
        fm.observe(c.files)
    return out


def moving_average(values: Sequence[float], window: int = WINDOW) -> list[float]:
    arr = np.asarray(values, dtype=np.float64)
    if arr.size == 0:
        return []
    c = np.cumsum(np.insert(arr, 0, 0.0))
    out = []
    for i in range(arr.size):
        lo = max(0, i + 1 - window)
        out.append(float((c[i + 1] - c[lo]) / (i + 1 - lo)))
    return out
