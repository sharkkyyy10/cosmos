from __future__ import annotations

import pytest

from cosmos import engines
from cosmos.bench.quick import SPLIT_FRACTION, ours_for
from cosmos.gitio import BlobReader
from cosmos.horizon import BM25, baseline_bm25, build_tasks, tokenize, tokens_of
from cosmos.mining import mine
from cosmos.synth import synth_repo


def test_tokenizer_and_bm25():
    assert tokenize("load_engine parseHTTPHeader core/clock.py") == [
        "load",
        "engine",
        "parse",
        "http",
        "header",
        "core",
        "clock",
        "py",
    ]
    s = BM25({"a.py": "engine engine clock", "b.py": "ledger page"}).scores("engine")
    assert s["a.py"] > s["b.py"] == 0
    assert tokens_of("abcd") == 1 and tokens_of("abcde") == 2


@pytest.fixture(scope="module")
def packs():
    repo = synth_repo(7)
    commits, _ = mine(repo)
    split = int(len(commits) * SPLIT_FRACTION)
    tasks = build_tasks(repo, commits, split, limit=25)
    ours = ours_for(commits, split, 7)
    out = []
    with BlobReader(repo) as blobs:
        for t in tasks:
            for b in (300, 1000, 4000):
                out.append((t, b, ours(t, b, blobs), baseline_bm25(t, b, blobs)))
    return repo, out


def test_budget_is_never_exceeded(packs):
    _, out = packs
    for _, b, ours, bm in out:
        assert ours.used <= b and bm.used <= b


def test_handles_resolve_exactly_to_everything_left_out(packs):
    repo, out = packs
    with BlobReader(repo) as blobs:
        for t, _, ours, _ in out:
            covered = ours.covered()
            assert set(ours.handles) == set(t.tree) - covered
            for path, blob in list(ours.handles.items())[:3]:
                assert blob == t.tree[path] and blobs.read(blob) == blobs.read(t.tree[path])


def test_summary_lines_are_verbatim_cited_spans(packs):
    repo, out = packs
    with BlobReader(repo) as blobs:
        t, _, ours, _ = out[0]
        for item in ours.items:
            if item.kind != "summary":
                continue
            for line in item.text.splitlines()[1:]:
                where, sig = line.split(" ", 1)
                path, ln = where.rsplit(":", 1)
                text = blobs.read(t.tree[path]).decode().splitlines()[int(ln) - 1]
                name = sig.split("(")[0].split()[-1]
                assert text.lstrip().startswith(("def ", "async def ")) and name in text


def test_event_horizon_beats_bm25_on_the_quick_bench():
    result, verdict, _ = engines.horizon("synth:7", 7)
    assert verdict == "pass" and result["budget_overruns"] == 0
