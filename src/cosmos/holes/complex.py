"""The co-change complex and its filtration.

Vertices are files. An edge ``{u, v}`` exists if ``u`` and ``v`` changed in the same commit; a triangle
``{u, v, w}`` exists only if all three changed in the same commit at least once (this is not the clique
complex). A simplex's strength ``s`` is its time-decayed co-change frequency (half-life 180 days)
normalised to [0, 1] as a conditional frequency: divided by the decayed count of its weakest face (an edge by
its least active file, a triangle by its weakest edge), plus one so that a single commit cannot claim
certainty. A triangle is therefore as strong as the evidence that its pairs travel together. A simplex
enters the filtration at ``1 - s`` (strong couplings first), and never before its faces.

Commits touching more than ``CONE_ABOVE`` of the kept files are filled with a cone (a new vertex joined to
every file and to every pair) instead of all their triangles: the cone fills the same cycles with
``O(n^2)`` instead of ``O(n^3)`` simplices.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Sequence
from dataclasses import dataclass, field
from itertools import combinations

from cosmos.mining import Commit

HALF_LIFE_DAYS = 180.0
MAX_FILES = 2000
CONE_ABOVE = 40
SMOOTHING = 2.0  # in decayed commits; chosen on synthetic seeds 1-10 (see docs/DEVIATIONS.md)


def confidence(together: float, least_active: float) -> float:
    """Decayed count of a simplex over the decayed count of its weakest face (+1 smoothing)."""
    return min(1.0, together / (least_active + SMOOTHING))


@dataclass
class Complex:
    vertices: list[str]  # files, then cone vertices "<cone:sha>"
    values: dict[tuple[int, ...], float]  # simplex (sorted vertex ids) -> filtration value in [0, 1]
    edge_commits: dict[tuple[int, int], list[str]] = field(default_factory=dict)
    restriction: str = ""

    def simplices(self) -> list[tuple[int, ...]]:
        """All simplices in filtration order (value, dimension, vertices)."""
        return sorted(self.values, key=lambda s: (self.values[s], len(s), s))


def build(commits: Sequence[Commit], t_end: int | None = None, max_files: int = MAX_FILES) -> Complex:
    t_end = t_end if t_end is not None else (commits[-1].t if commits else 0)
    used = [c for c in commits if c.t <= t_end]
    activity = Counter(f for c in used for f in c.files)
    keep = sorted(activity, key=lambda f: (-activity[f], f))[:max_files]
    keep.sort()
    index = {f: i for i, f in enumerate(keep)}
    vertices = list(keep)
    strength: dict[tuple[int, ...], float] = defaultdict(float)
    edge_commits: dict[tuple[int, int], list[str]] = defaultdict(list)
    cones: list[tuple[int, list[int], float]] = []
    for c in used:
        w = 0.5 ** ((t_end - c.t) / 86_400.0 / HALF_LIFE_DAYS)
        ids = sorted(index[f] for f in c.files if f in index)
        for v in ids:
            strength[(v,)] += w
        for e in combinations(ids, 2):
            strength[e] += w
            edge_commits[e].append(c.sha)
        if len(ids) <= CONE_ABOVE:
            for tri in combinations(ids, 3):
                strength[tri] += w
        else:
            cone = len(vertices)
            vertices.append(f"<cone:{c.sha[:12]}>")
            cones.append((cone, ids, w))
    values: dict[tuple[int, ...], float] = {}
    for k, s in strength.items():
        if len(k) >= 2:
            faces = combinations(k, len(k) - 1)
            values[k] = 1.0 - confidence(s, min(strength[f] for f in faces))
    for cone, ids, w in cones:
        cv = 1.0 - confidence(w, min(strength[(u,)] for u in ids))
        values[(cone,)] = cv
        for u in ids:
            values[(u, cone)] = cv
        for a, b in combinations(ids, 2):
            values[(a, b, cone)] = max(cv, values[(a, b)])
    # Vertices enter with their first edge (isolated files enter at 0); faces never after cofaces.
    for i in range(len(keep)):
        values[(i,)] = 0.0
    for k in [k for k in values if len(k) == 2]:
        for v in k:
            values[(v,)] = min(values.get((v,), 1.0), values[k])
    for k in [k for k in values if len(k) == 3]:
        values[k] = max(values[k], *(values[e] for e in combinations(k, 2)))
    note = (
        f"top {max_files} most active files of {len(activity)}" if len(activity) > max_files else "all files"
    )
    if cones:
        note += f"; {len(cones)} commits over {CONE_ABOVE} files filled by cones"
    return Complex(vertices, values, dict(edge_commits), note)
