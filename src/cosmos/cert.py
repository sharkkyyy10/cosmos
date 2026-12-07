"""Certificates: claims anyone can replay bit for bit.

A certificate records the command and seed that produced a result. ``verify`` re-runs the
command and requires the new result to be byte-identical (after canonicalisation) and the stored
hash to match. Floats are rounded to 6 significant digits when a result is created, so the last
bits of floating-point arithmetic on different machines cannot change a replay.
"""

from __future__ import annotations

import hashlib
import json
import math
import shlex
import subprocess
import sys
import tempfile
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from cosmos import __version__
from cosmos.schemas import errors as schema_errors

SIG_DIGITS = 6


def canon_value(v: Any) -> Any:
    """Round floats to 6 significant digits and normalise containers, recursively."""
    if isinstance(v, bool) or v is None or isinstance(v, (int, str)):
        return v
    if isinstance(v, float):
        if not math.isfinite(v):
            return None
        r = float(f"{v:.{SIG_DIGITS}g}")
        return 0.0 if r == 0 else r
    if isinstance(v, Mapping):
        return {str(k): canon_value(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [canon_value(x) for x in v]
    if hasattr(v, "item"):  # numpy scalar
        return canon_value(v.item())
    raise TypeError(f"cannot canonicalise {type(v).__name__}")


def canonical_bytes(doc: Mapping[str, Any]) -> bytes:
    body = {k: v for k, v in doc.items() if k != "sha256"}
    return json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()


def seal(doc: dict[str, Any]) -> dict[str, Any]:
    doc = dict(doc)
    doc["sha256"] = hashlib.sha256(canonical_bytes(doc)).hexdigest()
    return doc


def make(
    kind: str,
    claim: str,
    repo: str,
    commit_range: str,
    data_sha256: str,
    seed: int,
    command: str,
    result: Mapping[str, Any],
    verdict: str,
    quick: bool,
) -> dict[str, Any]:
    return seal(
        {
            "kind": kind,
            "claim": claim,
            "inputs": {"repo": repo, "commit_range": commit_range, "data_sha256": data_sha256},
            "seed": seed,
            "command": command,
            "cosmos_version": __version__,
            "result": canon_value(result),
            "verdict": verdict,
            "quick": quick,
        }
    )


def write(cert: Mapping[str, Any], cert_dir: Path, name: str) -> Path:
    cert_dir.mkdir(parents=True, exist_ok=True)
    path = cert_dir / f"{name}.json"
    path.write_text(json.dumps(cert, indent=2, sort_keys=True, ensure_ascii=False) + "\n")
    return path


@dataclass
class Outcome:
    path: Path
    ok: bool
    message: str


def verify_one(path: Path) -> Outcome:
    try:
        doc = json.loads(path.read_text())
    except (OSError, json.JSONDecodeError) as exc:
        return Outcome(path, False, f"unreadable: {exc}")
    errs = schema_errors("certificate", doc)
    if errs:
        return Outcome(path, False, "schema: " + "; ".join(errs[:3]))
    if hashlib.sha256(canonical_bytes(doc)).hexdigest() != doc["sha256"]:
        return Outcome(path, False, "hash mismatch: the certificate was modified")
    argv = shlex.split(doc["command"])
    with tempfile.TemporaryDirectory(prefix="cosmos-verify-") as tmp:
        cmd = [sys.executable, "-m", "cosmos", *argv[1:], "--out", f"{tmp}/out.json", "--cert-dir", tmp]
        proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
        if proc.returncode != 0:
            return Outcome(path, False, f"replay failed: {proc.stderr.strip()[-400:]}")
        fresh = [p for p in Path(tmp).glob("*.json") if p.name != "out.json"]
        match = [p for p in fresh if json.loads(p.read_text()).get("kind") == doc["kind"]]
        if len(match) != 1:
            return Outcome(path, False, f"replay wrote {len(match)} certificates of kind {doc['kind']}")
        new = json.loads(match[0].read_text())
    old_b = json.dumps(doc["result"], sort_keys=True, separators=(",", ":")).encode()
    new_b = json.dumps(new["result"], sort_keys=True, separators=(",", ":")).encode()
    if old_b != new_b:
        return Outcome(path, False, "replay produced a different result")
    if new["verdict"] != doc["verdict"]:
        return Outcome(path, False, "replay produced a different verdict")
    return Outcome(path, True, f"{doc['kind']}: {doc['verdict']}")


def verify_dir(cert_dir: Path, quick: bool) -> list[Outcome]:
    outcomes = []
    for path in sorted(cert_dir.glob("*.json")):
        if quick:
            try:
                if not json.loads(path.read_text()).get("quick", False):
                    continue
            except (OSError, json.JSONDecodeError):
                pass
        outcomes.append(verify_one(path))
    return outcomes
