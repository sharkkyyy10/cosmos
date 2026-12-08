"""The fidelity pyramid: L0 exact spans, L1 symbol facts, L2 module summaries, L3 architecture."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Mapping
from typing import Any

from cosmos.redshift.store import Store


def module_summaries(store: Store, assign: Mapping[str, str], min_level: int = 2) -> dict[str, list[str]]:
    """L2: each module's exported signatures (``file:line signature``), only facts still at L2 or above."""
    out: dict[str, list[str]] = defaultdict(list)
    for s in sorted(store.facts.values(), key=lambda s: (s.fact.file, s.fact.start)):
        f = s.fact
        if f.kind != "signature" or s.level < min_level or f.symbol.split(".")[-1].startswith("_"):
            continue
        out[assign.get(f.file, ".")].append(f"{f.file}:{f.start} {f.value}")
    return dict(out)


def architecture(
    assign: Mapping[str, str], holes: list[dict[str, Any]] | None, limit: dict[str, Any] | None
) -> dict[str, Any]:
    """L3: the module map, its holes and its distance from the spectral floor."""
    modules: dict[str, int] = defaultdict(int)
    for m in assign.values():
        modules[m] += 1
    return {
        "modules": dict(sorted(modules.items())),
        "holes": [h["files"] for h in (holes or [])],
        "debt_ratio": (limit or {}).get("maps", {}).get("as-built", {}).get("debt_ratio"),
    }
