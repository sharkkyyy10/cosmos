"""The fact store: every fact carries ``z``, the surprise bits accumulated since it was observed.

Levels: L3 architecture, L2 module summary, L1 symbol facts, L0 exact span text. Higher levels are
cheaper to load and go stale sooner: a fact is demoted one level whenever ``z`` passes that level's
threshold, and it is re-observed before use once ``z`` passes the L0 threshold (any surprise at all),
or once its time-to-live (in commits) runs out. Facts in files Weather expects to change soon get a
shorter time-to-live.
"""

from __future__ import annotations

import json
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from cosmos.redshift.facts import Fact

# z thresholds (bits) above which a fact leaves level L3, L2, L1; above L0's it must be re-observed.
THRESHOLDS = {3: 8.0, 2: 32.0, 1: 128.0, 0: 0.0}
TTL_DEFAULT = 400
TTL_FORECAST = 50


@dataclass
class Stored:
    fact: Fact
    observed_sha: str
    observed_index: int
    z: float = 0.0
    level: int = 3
    ttl: int = TTL_DEFAULT

    def to_json(self) -> dict[str, Any]:
        return {
            **self.fact.to_json(),
            "observed_sha": self.observed_sha,
            "observed_index": self.observed_index,
            "z": round(self.z, 6),
            "level": self.level,
            "ttl": self.ttl,
        }

    @staticmethod
    def from_json(d: dict[str, Any]) -> Stored:
        fact = Fact(d["kind"], d["file"], d["symbol"], d["value"], int(d["start"]), int(d["end"]))
        return Stored(
            fact, d["observed_sha"], int(d["observed_index"]), float(d["z"]), int(d["level"]), int(d["ttl"])
        )


class Store:
    def __init__(self) -> None:
        self.facts: dict[str, Stored] = {}
        self.by_file: dict[str, set[str]] = defaultdict(set)
        self.hot: set[str] = set()  # files Weather expects to change soon

    def observe(self, file: str, facts: list[Fact], sha: str, index: int) -> None:
        for key in list(self.by_file.get(file, ())):
            del self.facts[key]
        self.by_file[file] = set()
        ttl = TTL_FORECAST if file in self.hot else TTL_DEFAULT
        for f in facts:
            self.facts[f.key] = Stored(f, sha, index, ttl=ttl)
            self.by_file[file].add(f.key)

    def advance(self, files: list[str], bits: float) -> None:
        """A commit touching ``files`` with surprise ``bits`` happened: redshift every fact citing them."""
        for file in files:
            for key in self.by_file.get(file, ()):
                s = self.facts[key]
                s.z += bits
                while s.level > 0 and s.z > THRESHOLDS[s.level]:
                    s.level -= 1

    def stale(self, file: str, index: int) -> bool:
        keys = self.by_file.get(file)
        if not keys:
            return True
        return any(
            self.facts[k].z > THRESHOLDS[0] or index - self.facts[k].observed_index > self.facts[k].ttl
            for k in keys
        )

    def lookup(self, kind: str, file: str, symbol: str) -> Stored | None:
        return self.facts.get(f"{kind}:{file}:{symbol}")

    def stats(self) -> dict[str, Any]:
        levels: defaultdict[str, int] = defaultdict(int)
        for s in self.facts.values():
            levels[f"L{s.level}"] += 1
        return {
            "facts": len(self.facts),
            "files": len(self.by_file),
            "levels": dict(sorted(levels.items())),
            "stale": sum(1 for s in self.facts.values() if s.z > THRESHOLDS[0]),
            "total_z_bits": round(sum(s.z for s in self.facts.values()), 3),
        }

    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        doc = {
            "facts": [s.to_json() for s in sorted(self.facts.values(), key=lambda s: s.fact.key)],
            "hot": sorted(self.hot),
        }
        path.write_text(json.dumps(doc, indent=1, sort_keys=True))

    @staticmethod
    def load(path: Path) -> Store:
        st = Store()
        if path.exists():
            doc = json.loads(path.read_text())
            st.hot = set(doc.get("hot", []))
            for d in doc["facts"]:
                s = Stored.from_json(d)
                st.facts[s.fact.key] = s
                st.by_file[s.fact.file].add(s.fact.key)
        return st
