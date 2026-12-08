from __future__ import annotations

import json
import subprocess
import sys

from cosmos.bench import redshift as rb
from cosmos.mining import mine
from cosmos.redshift.facts import Fact, extract
from cosmos.redshift.store import THRESHOLDS, Store
from cosmos.synth import synth_repo
from cosmos.weather.forecast import auto_split, fit
from cosmos.weather.temperature import surprises

SRC = """import os
from .base import thing


def load(path, mode="r") -> str:
    return path


class Box:
    async def open(self, key):
        return key
"""


def test_python_facts_cite_spans():
    facts = {f.key: f for f in extract("pkg/a.py", SRC)}
    sig = facts["signature:pkg/a.py:load"]
    assert sig.value == "def load(path, mode='r') -> str" and sig.start == sig.end == 5
    assert facts["signature:pkg/a.py:Box.open"].value == "async def open(self, key)"
    assert facts["imports:pkg/a.py:*"].value == ".base,os"
    assert facts["defines:pkg/a.py:Box"].value == "class"
    rust = extract("src/lib.rs", "pub fn parse(input: &str) -> Ast {\n}\n")
    assert rust[0].symbol == "parse" and rust[0].value.startswith("pub fn parse(input: &str)")


def test_z_accumulates_demotes_and_forces_reobservation():
    st = Store()
    st.observe("a.py", [Fact("signature", "a.py", "f", "def f()", 1, 1)], "sha0", 0)
    st.observe("b.py", [Fact("signature", "b.py", "g", "def g()", 1, 1)], "sha0", 0)
    assert not st.stale("a.py", 1)
    st.advance(["a.py"], THRESHOLDS[3] + 1)
    s = st.lookup("signature", "a.py", "f")
    assert s is not None and s.z == THRESHOLDS[3] + 1 and s.level == 2
    assert st.stale("a.py", 1) and not st.stale("b.py", 1)
    st.advance(["a.py"], THRESHOLDS[1])
    assert st.lookup("signature", "a.py", "f").level == 0
    st.observe("a.py", [Fact("signature", "a.py", "f", "def f(x)", 1, 1)], "sha1", 2)
    fresh = st.lookup("signature", "a.py", "f")
    assert fresh.z == 0 and fresh.level == 3 and fresh.fact.value == "def f(x)"
    assert st.stale("b.py", 1 + 10_000), "time-to-live runs out"


def test_store_round_trips_through_json(tmp_path):
    st = Store()
    st.hot = {"a.py"}
    st.observe("a.py", extract("a.py", SRC), "sha", 3)
    st.advance(["a.py"], 5.5)
    st.save(tmp_path / "s.json")
    back = Store.load(tmp_path / "s.json")
    assert back.stats() == st.stats() and back.hot == {"a.py"}
    assert back.lookup("signature", "a.py", "load").ttl == st.lookup("signature", "a.py", "load").ttl


def test_json_rpc_round_trip(tmp_path):
    repo = synth_repo(7, "tiny")
    target = sorted(p.relative_to(repo).as_posix() for p in (repo / "core").glob("*.py"))[0]
    reqs = [
        {"jsonrpc": "2.0", "id": 1, "method": "observe", "params": {"file": target}},
        {"jsonrpc": "2.0", "id": 2, "method": "recall", "params": {"file": target, "kind": "signature"}},
        {"jsonrpc": "2.0", "id": 3, "method": "stats"},
        {"jsonrpc": "2.0", "id": 4, "method": "nope"},
    ]
    cmd = [sys.executable, "-m", "cosmos", "redshift", "serve", "--repo", str(repo)]
    proc = subprocess.run(
        [*cmd, "--store", str(tmp_path / "s.json")],
        input="\n".join(json.dumps(r) for r in reqs) + "\nnot json\n",
        capture_output=True,
        text=True,
        check=True,
    )
    out = [json.loads(line) for line in proc.stdout.splitlines()]
    assert [o["id"] for o in out] == [1, 2, 3, 4, None]
    assert out[0]["result"]["facts"] > 0
    assert not out[1]["result"]["refreshed"] and out[1]["result"]["facts"][0]["z"] == 0
    assert out[2]["result"]["facts"] == out[0]["result"]["facts"]
    assert out[3]["error"]["code"] == -32601 and out[4]["error"]["code"] == -32700


def test_redshift_matches_always_reread_accuracy_at_under_half_the_tokens():
    repo = synth_repo(7)
    commits, _ = mine(repo)
    bits = surprises(commits, fit(commits, auto_split(commits)))
    res = rb.run_once(repo, commits, bits, 7, rb.EVERY, start=6)
    assert res["accuracy_vs_always"] >= 0.99
    assert res["token_share_vs_always"] <= 0.5
    never = next(m for m in res["methods"] if m["method"] == "baseline:never-reread")
    assert never["accuracy"] < 0.9, "the benchmark must be able to tell stale from fresh"
