"""Atlas exports: the data files the site reads."""

from __future__ import annotations

from collections import Counter
from collections.abc import Mapping, Sequence
from typing import Any

from cosmos.code_length import map_length, stream_length
from cosmos.mining import Commit


def weighted_footprints(
    footprints: Sequence[Sequence[str]], weight: float = 1.0
) -> list[tuple[tuple[str, ...], float]]:
    counts: Counter[tuple[str, ...]] = Counter(tuple(sorted(set(f))) for f in footprints)
    return sorted(((fp, n * weight) for fp, n in counts.items()), key=lambda x: (x[0], x[1]))


def orrery(
    assign: Mapping[str, str],
    footprints: Sequence[tuple[tuple[str, ...], float]],
    note: str,
    extra: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Files, their module, and weighted footprints; ``energy_bits`` is a fixture for the site port."""
    files = sorted(assign)
    index = {f: i for i, f in enumerate(files)}
    fps = [(fp, w) for fp, w in footprints if all(f in index for f in fp)]
    bits = map_length(assign) + sum(w * stream_length([fp], assign) for fp, w in fps)
    doc: dict[str, Any] = {
        "files": files,
        "modules": [assign[f] for f in files],
        "footprints": [{"files": [index[f] for f in fp], "weight": round(w, 9)} for fp, w in fps],
        "footprint_note": note,
        "energy_bits": round(bits, 6),
    }
    if extra:
        doc.update(extra)
    return doc


def history_footprints(commits: Sequence[Commit]) -> list[tuple[tuple[str, ...], float]]:
    return weighted_footprints([c.files for c in commits])
