from __future__ import annotations

from cosmos.gitio import git
from cosmos.mining import mine
from cosmos.synth import Truth, build, codegen_render, synth_repo


def test_build_is_deterministic(tmp_path):
    a = build(3, tmp_path / "a", "tiny")
    b = build(3, tmp_path / "b", "tiny")
    assert a == b
    assert git(tmp_path / "a", "rev-parse", "HEAD") == git(tmp_path / "b", "rev-parse", "HEAD")


def test_planted_truth_is_present():
    repo = synth_repo(7)
    truth = Truth.load(repo)
    commits, _ = mine(repo)
    assert 250 <= len(commits) <= 380
    assert len(truth.ring) == 5
    assert len({truth.modules[f] for f in truth.ring}) == 5
    x, y = truth.hidden_pair
    assert truth.modules[x] != truth.modules[y]
    for c in commits[6:]:
        assert (x in c.files) == (y in c.files), "the hidden pair always changes together"
        assert len(set(c.files) & set(truth.ring)) <= 2, "no three ring files ever change together"
    assert (repo / "gen" / "tables.py").read_text() == codegen_render(
        (repo / "tools" / "tables.csv").read_text()
    )
    for c in commits:
        assert c.msg.split(":")[0] in {"core", "store", "query", "web", "auth", "jobs"}
