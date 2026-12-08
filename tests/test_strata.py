from __future__ import annotations

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from cosmos.strata import codec, executable
from cosmos.strata.baselines import git_gc_aggressive
from cosmos.strata.rangecoder import Decoder, Encoder, encode_freq
from cosmos.synth import build, synth_repo

op = st.one_of(
    st.tuples(st.just("f"), st.lists(st.integers(1, 3000), min_size=1, max_size=30), st.integers(0, 29)),
    st.tuples(st.just("u"), st.integers(1, 10**30), st.integers(0, 10**30)),
    st.tuples(st.just("b"), st.integers(1, 40), st.integers(0, 2**40 - 1)),
)


@settings(max_examples=150, deadline=None)
@given(st.lists(op, max_size=200))
def test_range_coder_round_trips_any_stream(ops):
    norm = []
    for kind, a, b in ops:
        if kind == "f":
            norm.append((kind, a, b % len(a)))
        elif kind == "u":
            norm.append((kind, a, b % a))
        else:
            norm.append((kind, a, b % (1 << a)))
    enc = Encoder()
    for kind, a, b in norm:
        if kind == "f":
            encode_freq(enc, b, a)
        elif kind == "u":
            enc.uniform(b, a)
        else:
            enc.bits(b, a)
    dec = Decoder(enc.finish())
    for kind, a, b in norm:
        got = dec.decode_freq(a) if kind == "f" else dec.uniform(a) if kind == "u" else dec.bits(a)
        assert got == b


def test_cost_tracks_probability():
    enc = Encoder()
    for _ in range(2000):
        encode_freq(enc, 0, [999, 1])
    assert len(enc.finish()) < 10  # 2000 symbols of probability 0.999 cost about 3 bits in total


@settings(max_examples=4, deadline=None)
@given(st.integers(100, 10_000))
def test_archives_round_trip_random_histories(tmp_path_factory, seed):
    repo = tmp_path_factory.mktemp("h") / "repo"
    build(seed, repo, "tiny")
    archive = repo.parent / "h.strata"
    stats = codec.pack(repo, archive, allow_generators=False)
    assert codec.verify(repo, archive) == stats.blobs > 0
    out = repo.parent / "out"
    codec.unpack(archive, out)
    assert (out / "manifest.jsonl").read_text().count("\n") == stats.commits


def test_derived_files_are_stored_as_generators_and_rechecked(tmp_path, monkeypatch):
    repo = synth_repo(7)
    archive = tmp_path / "a.strata"
    with_gen = codec.pack(repo, archive, allow_generators=True, force_generators=True)
    assert with_gen.derived > 0
    assert codec.verify(repo, archive, allow_generators=True) == with_gen.blobs
    with pytest.raises(executable.GeneratorMismatch):
        list(codec.unpack_iter(archive.read_bytes(), allow_generators=False))
    real = executable.run
    monkeypatch.setattr(executable, "run", lambda g, out, files: (real(g, out, files) or b"") + b"# drift\n")
    with pytest.raises(executable.GeneratorMismatch):
        codec.verify(repo, archive, allow_generators=True)
    monkeypatch.setattr(executable, "run", real)
    without = codec.pack(repo, tmp_path / "b.strata", allow_generators=False)
    assert without.derived == 0
    best = codec.pack(repo, tmp_path / "c.strata", allow_generators=True)
    assert best.total == min(without.total, with_gen.total)


def test_strata_is_no_larger_than_git_gc_aggressive_with_the_model_counted(tmp_path):
    repo = synth_repo(7)
    stats = codec.pack(repo, tmp_path / "a.strata", allow_generators=True)
    assert stats.sections["header"] > 0 and stats.sections["coded_stream"] > 0
    assert stats.total == (tmp_path / "a.strata").stat().st_size
    assert stats.total <= git_gc_aggressive(repo)


def test_adaptive_tables_stay_inside_the_coder_range_on_long_histories():
    from cosmos.strata.codec import ADAPT_LIMIT, _bump

    freqs = [1, 1]
    for i in range(100_000):
        _bump(freqs, i % 2, 1)
        assert sum(freqs) <= ADAPT_LIMIT + 1
    assert min(freqs) >= 1
