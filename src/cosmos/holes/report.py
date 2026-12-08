"""Holes report: rings of files that couple pairwise around a loop that no module owns."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Sequence
from typing import Any

from cosmos.holes.complex import Complex, build
from cosmos.holes.persistence import Bar, compute
from cosmos.mining import Commit

MIN_PERSISTENCE = 0.25

EXPLANATION = (
    "These {n} files change in pairs around a loop ({loop}), yet no three of them ever change in one "
    "commit. A concern is spread around the ring and no module owns it. Extract it into one shared "
    "abstraction ({filler}) that every file on the ring depends on: the ring then changes through one "
    "place, and the loop is filled."
)


def ordered_loop(edges: Sequence[tuple[int, int]]) -> list[int]:
    """Walk a cycle's edges into a vertex sequence (best effort for sums of cycles)."""
    adj: dict[int, list[int]] = defaultdict(list)
    for a, b in edges:
        adj[a].append(b)
        adj[b].append(a)
    if not adj:
        return []
    start = min(adj)
    loop, prev, cur = [start], -1, start
    while True:
        nxt = [x for x in sorted(adj[cur]) if x != prev]
        if not nxt or nxt[0] == start or nxt[0] in loop:
            break
        prev, cur = cur, nxt[0]
        loop.append(cur)
    rest = sorted(set(adj) - set(loop))
    return loop + rest


def filler_name(files: Sequence[str]) -> str:
    stems = sorted({f.rsplit("/", 1)[-1].split(".")[0] for f in files})
    return "shared/" + "_".join(stems[:3]) + ("_etc" if len(stems) > 3 else "") + ".py"


def describe(cx: Complex, bar: Bar) -> dict[str, Any]:
    loop = ordered_loop(bar.cycle)
    files = [cx.vertices[v] for v in loop]
    filler = filler_name([f for f in files if not f.startswith("<cone")])
    return {
        "birth": bar.birth,
        "death": None if bar.death == float("inf") else bar.death,
        "persistence": bar.persistence,
        "files": files,
        "edges": [
            {
                "a": cx.vertices[a],
                "b": cx.vertices[b],
                "commits": sorted(cx.edge_commits.get((a, b), []))[:20],
            }
            for a, b in bar.cycle
        ],
        "filler": filler,
        "explanation": EXPLANATION.format(n=len(files), loop=" -> ".join(files + files[:1]), filler=filler),
    }


def find(commits: Sequence[Commit], t_end: int | None = None) -> tuple[dict[str, Any], Complex, list[Bar]]:
    cx = build(commits, t_end)
    bars = compute(cx)
    h1 = [b for b in bars if b.dim == 1]
    holes = [describe(cx, b) for b in h1 if b.persistence >= MIN_PERSISTENCE]
    result = {
        "files": sum(1 for v in cx.vertices if not v.startswith("<cone")),
        "restriction": cx.restriction,
        "simplices": {str(d): sum(1 for s in cx.values if len(s) == d + 1) for d in range(3)},
        "h0_components": sum(1 for b in bars if b.dim == 0 and b.death == float("inf")),
        "h1_bars": len(h1),
        "min_persistence": MIN_PERSISTENCE,
        "barcode_h1": [[b.birth, None if b.death == float("inf") else b.death] for b in h1[:200]],
        "holes": holes,
    }
    return result, cx, bars
