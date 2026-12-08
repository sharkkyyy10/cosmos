"""``cosmos redshift serve``: line-delimited JSON-RPC 2.0 on stdio (``observe``, ``recall``, ``stats``).

Any coding tool can keep its memory here. ``recall`` measures each fact's redshift ``z`` (the surprise
bits of every commit since the fact was observed that touched its file) and re-observes the file before
answering when ``z`` is above the L0 threshold.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import IO, Any

from cosmos.gitio import git
from cosmos.redshift.facts import extract
from cosmos.redshift.store import THRESHOLDS, Store


class Server:
    def __init__(self, repo: Path, store_path: Path) -> None:
        self.repo = repo
        self.store_path = store_path
        self.store = Store.load(store_path)
        self._bits: dict[str, float] | None = None

    def bits(self) -> dict[str, float]:
        if self._bits is None:
            from cosmos.mining import mine
            from cosmos.weather.forecast import auto_split, fit
            from cosmos.weather.temperature import surprises

            commits, _ = mine(self.repo)
            self._bits = {}
            if len(commits) >= 2:
                w = fit(commits, auto_split(commits))
                self._bits = {c.sha: b for c, b in zip(commits, surprises(commits, w), strict=True)}
        return self._bits

    def head(self) -> str:
        return git(self.repo, "rev-parse", "HEAD").decode().strip()

    def observe(self, file: str) -> dict[str, Any]:
        path = self.repo / file
        text = path.read_text(errors="replace") if path.exists() else ""
        facts = extract(file, text)
        self.store.observe(file, facts, self.head(), 0)
        self.store.save(self.store_path)
        return {"file": file, "facts": len(facts)}

    def redshift(self, file: str) -> None:
        keys = self.store.by_file.get(file, set())
        if not keys:
            return
        since = next(iter(self.store.facts[k] for k in keys)).observed_sha
        log = git(self.repo, "log", "--format=%H", f"{since}..HEAD", "--", file).decode().split()
        bits = self.bits()
        z = sum(bits.get(sha, 1.0) for sha in log)
        for k in keys:
            self.store.facts[k].z = z

    def recall(self, file: str, symbol: str | None = None, kind: str | None = None) -> dict[str, Any]:
        self.redshift(file)
        keys = self.store.by_file.get(file, set())
        refreshed = False
        if not keys or any(self.store.facts[k].z > THRESHOLDS[0] for k in keys):
            self.observe(file)
            refreshed = True
        facts = [
            self.store.facts[k].to_json()
            for k in sorted(self.store.by_file.get(file, set()))
            if (symbol is None or self.store.facts[k].fact.symbol == symbol)
            and (kind is None or self.store.facts[k].fact.kind == kind)
        ]
        return {"file": file, "refreshed": refreshed, "facts": facts}

    def handle(self, req: dict[str, Any]) -> dict[str, Any]:
        rid = req.get("id")
        method = req.get("method")
        params = req.get("params") or {}
        try:
            if method == "observe":
                result = self.observe(str(params["file"]))
            elif method == "recall":
                result = self.recall(str(params["file"]), params.get("symbol"), params.get("kind"))
            elif method == "stats":
                result = self.store.stats()
            else:
                return {
                    "jsonrpc": "2.0",
                    "id": rid,
                    "error": {"code": -32601, "message": f"unknown method {method}"},
                }
        except (KeyError, TypeError) as exc:
            return {
                "jsonrpc": "2.0",
                "id": rid,
                "error": {"code": -32602, "message": f"invalid params: {exc}"},
            }
        return {"jsonrpc": "2.0", "id": rid, "result": result}

    def serve(self, inp: IO[str] = sys.stdin, out: IO[str] = sys.stdout) -> None:
        for line in inp:
            line = line.strip()
            if not line:
                continue
            try:
                req = json.loads(line)
            except json.JSONDecodeError as exc:
                resp = {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": str(exc)}}
            else:
                resp = self.handle(req)
            out.write(json.dumps(resp, sort_keys=True) + "\n")
            out.flush()
