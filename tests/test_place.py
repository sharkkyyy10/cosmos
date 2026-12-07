from __future__ import annotations

import numpy as np

from cosmos.place import Evidence, mutual_information, placement, units_from
from cosmos.schemas import errors


def _visa(caller: str, callee: str, verdict: str) -> dict:
    return {
        "caller": caller,
        "callee": callee,
        "verdict": verdict,
        "seed": 7,
        "caller_assembly_sha256": "a" * 64,
        "callee_assembly_sha256": "b" * 64,
        "scenario_suite_sha256": "c" * 64,
    }


def test_mutual_information_of_identical_and_independent_series():
    x = np.array([0, 1] * 50, dtype=bool)
    assert abs(mutual_information(x, x) - 1.0) < 1e-12
    assert mutual_information(x, np.ones(100, dtype=bool)) == 0.0


def test_missing_or_denied_visa_keeps_components_together():
    comps = ["a", "b", "c"]
    edges = [("a", "b"), ("b", "c")]
    visas = {("a", "b"): _visa("a", "b", "granted"), ("b", "c"): _visa("b", "c", "denied")}
    units, reasons = units_from(comps, edges, Evidence({}, {}), visas)
    assert units == [["a"], ["b", "c"]]
    assert reasons == {"b->c": "no granted Visa"}


def test_every_remote_edge_carries_a_granted_visa():
    comps = ["a", "b", "c"]
    edges = [("a", "b"), ("b", "c")]
    visas = {e: _visa(*e, "granted") for e in edges}
    doc = placement(comps, edges, Evidence({("a", "b"): 0.5}, {}), visas, "test")
    assert errors("placement", doc) == []
    modes = {(e["caller"], e["callee"]): e["mode"] for e in doc["edges"]}
    assert modes == {("a", "b"): "Local", ("b", "c"): "Remote"}
    assert all(e["visa"]["verdict"] == "granted" for e in doc["edges"] if e["mode"] == "Remote")
