"""Strata: a commit-conditional codec for a repository's history.

Per commit it codes, with the 32-bit range coder:

1. the time gap since the previous commit (zig-zag, Elias-gamma-like with an adaptive length table);
2. the primary module, under the Hawkes intensities at that moment (the forecast's ``pi``);
3. the footprint (which paths changed), under the module's adaptive footprint table, escaping to the
   section 7.1 code for footprints never seen before;
4. a delete flag per path.

Each new blob is stored as zstd level 19 with the previous version of the same path as a raw-content
dictionary (or alone for a first version), whichever is smaller; derived files declared in
``cosmos.strata.toml`` are stored as the generator that reproduces them. The archive size counts
everything: header (paths table, Hawkes parameters, generators), coded stream, messages and contents.
No "model not counted" numbers.

Scope: Strata reproduces every blob version of every non-merge commit, the paths, times and messages.
It does not rebuild git's commit and tree objects (authors, parents, modes).
"""

from __future__ import annotations

import io
import json
import math
from collections.abc import Iterator, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np
import zstandard as zstd

from cosmos.gitio import BlobReader, git
from cosmos.mining import as_built_depth, module_of
from cosmos.strata import executable
from cosmos.strata.rangecoder import Decoder, Encoder, encode_freq
from cosmos.weather import hawkes

MAGIC = b"COSMOS-STRATA\x01"
LEVEL = 19
PI_SCALE = 4096
TIME_SYMBOLS = 66
ETA = 0.1
KIND_ZSTD, KIND_DELTA, KIND_DERIVED, KIND_RAW, KIND_SOLID = 0, 1, 2, 3, 4
MODE_PER_BLOB, MODE_SOLID = 0, 1
SOLID_WINDOW_LOG = 27


@dataclass
class RawCommit:
    sha: str
    t: int
    msg: str
    changes: list[tuple[str, str | None]]  # (path, new blob id or None for a deletion)


def read_history(repo: Path) -> list[RawCommit]:
    raw = git(
        repo,
        "-c",
        "core.quotePath=false",
        "log",
        "--reverse",
        "--no-merges",
        "--raw",
        "--no-renames",
        "--no-abbrev",
        "--format=%x01%H%x00%ct%x00%B%x02",
        "HEAD",
    ).decode("utf-8", errors="surrogateescape")
    out: list[RawCommit] = []
    from cosmos.mining import _unquote

    for block in raw.split("\x01")[1:]:
        head, rest = block.split("\x02", 1)
        sha, t, msg = head.split("\x00", 2)
        changes: list[tuple[str, str | None]] = []
        for line in rest.splitlines():
            if not line.startswith(":"):
                continue
            meta, path = line[1:].split("\t", 1)
            _old_mode, new_mode, _old, new, status = meta.split()
            if new_mode == "160000" or (status != "D" and new_mode not in ("100644", "100755", "120000")):
                continue
            changes.append((_unquote(path), None if status == "D" else new))
        out.append(RawCommit(sha, int(t), msg, changes))
    return out


# --- small helpers -------------------------------------------------------------------------------


def _varint(n: int) -> bytes:
    out = bytearray()
    while True:
        b = n & 0x7F
        n >>= 7
        out.append(b | (0x80 if n else 0))
        if not n:
            return bytes(out)


def _read_varint(buf: io.BytesIO) -> int:
    shift = n = 0
    while True:
        b = buf.read(1)[0]
        n |= (b & 0x7F) << shift
        shift += 7
        if not b & 0x80:
            return n


def _rank(subset: Sequence[int]) -> int:
    """Combinadic rank of a sorted subset."""
    return sum(math.comb(c, j + 1) for j, c in enumerate(subset))


def _unrank(rank: int, n: int, k: int) -> list[int]:
    out = []
    for j in range(k, 0, -1):
        c = j - 1
        while math.comb(c + 1, j) <= rank:
            c += 1
        out.append(c)
        rank -= math.comb(c, j)
    return sorted(out)


def _gamma_enc(enc: Encoder, x: int) -> None:
    n = x.bit_length() - 1
    for _ in range(n):
        enc.bits(0, 1)
    enc.bits(1, 1)
    if n:
        enc.bits(x - (1 << n), n)


def _gamma_dec(dec: Decoder) -> int:
    n = 0
    while dec.bits(1) == 0:
        n += 1
    return (1 << n) + (dec.bits(n) if n else 0)


def _round(x: float) -> float:
    return float(f"{x:.6g}")


# --- the shared model ------------------------------------------------------------------------------


@dataclass
class Model:
    paths: list[str]
    depth: int
    mu: list[float]
    alpha: list[list[float]]
    beta: float
    module_of: list[int] = field(default_factory=list)
    members: list[list[int]] = field(default_factory=list)

    def __post_init__(self) -> None:
        mods = sorted({module_of(p, self.depth) for p in self.paths})
        idx = {m: i for i, m in enumerate(mods)}
        self.module_of = [idx[module_of(p, self.depth)] for p in self.paths]
        self.members = [[] for _ in mods]
        for i, m in enumerate(self.module_of):
            self.members[m].append(i)
        self.pos_in_module = {p: self.members[m].index(p) for p, m in enumerate(self.module_of)}
        self.k = len(mods)
        self.state = [0.0] * self.k
        self.last_day: float | None = None
        self.tables: list[dict[tuple[int, ...], int]] = [{} for _ in range(self.k)]
        self.order: list[list[tuple[int, ...]]] = [[] for _ in range(self.k)]
        self.time_freq = [1] * TIME_SYMBOLS
        self.del_freq = [1, 1]

    def pi_freqs(self, t: int) -> list[int]:
        day = t / 86_400.0
        if self.last_day is not None:
            decay = math.exp(-self.beta * max(0.0, day - self.last_day))
            self.state = [s * decay for s in self.state]
        self.last_day = day if self.last_day is None else max(self.last_day, day)
        lam = [
            self.mu[i] + sum(self.alpha[i][j] * self.state[j] for j in range(self.k)) for i in range(self.k)
        ]
        total = sum(lam) or 1.0
        return [1 + int(PI_SCALE * x / total) for x in lam] + [1]  # last symbol: a commit with no paths

    def primary(self, fp: Sequence[int]) -> int:
        counts: dict[int, int] = {}
        for p in fp:
            counts[self.module_of[p]] = counts.get(self.module_of[p], 0) + 1
        return min(counts, key=lambda m: (-counts[m], m))

    def fp_freqs(self, i: int) -> list[int]:
        seen = self.order[i]
        n = sum(self.tables[i].values())
        esc = max(1, math.ceil(ETA / (1 - ETA) * n)) if n else 1
        freqs = [self.tables[i][f] for f in seen] + [esc]
        while sum(freqs) >= (1 << 16):  # keep totals inside the coder's range
            freqs = [max(1, f // 2) for f in freqs]
        return freqs

    def update(self, i: int | None, fp: tuple[int, ...]) -> None:
        if i is None:
            return
        if fp not in self.tables[i]:
            self.tables[i][fp] = 0
            self.order[i].append(fp)
        self.tables[i][fp] += 1
        self.state[i] += self.beta


def _escape_encode(enc: Encoder, m: Model, fp: tuple[int, ...]) -> None:
    mods = sorted({m.module_of[p] for p in fp})
    _gamma_enc(enc, len(mods))
    enc.uniform(_rank(mods), math.comb(m.k, len(mods)))
    for mod in mods:
        inside = sorted(m.pos_in_module[p] for p in fp if m.module_of[p] == mod)
        _gamma_enc(enc, len(inside))
        enc.uniform(_rank(inside), math.comb(len(m.members[mod]), len(inside)))


def _escape_decode(dec: Decoder, m: Model) -> tuple[int, ...]:
    s = _gamma_dec(dec)
    mods = _unrank(dec.uniform(math.comb(m.k, s)), m.k, s)
    out: list[int] = []
    for mod in mods:
        f = _gamma_dec(dec)
        inside = _unrank(dec.uniform(math.comb(len(m.members[mod]), f)), len(m.members[mod]), f)
        out += [m.members[mod][x] for x in inside]
    return tuple(sorted(out))


ADAPT_LIMIT = 1 << 15


def _bump(freqs: list[int], symbol: int, inc: int) -> None:
    """Adaptive count update; halve the table (every count stays >= 1) before it nears the coder's limit."""
    freqs[symbol] += inc
    if sum(freqs) > ADAPT_LIMIT:
        for i, f in enumerate(freqs):
            freqs[i] = max(1, f // 2)


def _time_encode(enc: Encoder, m: Model, dt: int) -> None:
    z = 2 * dt if dt >= 0 else -2 * dt - 1
    nb = z.bit_length()
    encode_freq(enc, nb, m.time_freq)
    _bump(m.time_freq, nb, 8)
    if nb > 1:
        enc.bits(z - (1 << (nb - 1)), nb - 1)


def _time_decode(dec: Decoder, m: Model) -> int:
    nb = dec.decode_freq(m.time_freq)
    _bump(m.time_freq, nb, 8)
    z = 0 if nb == 0 else (1 << (nb - 1)) + (dec.bits(nb - 1) if nb > 1 else 0)
    return z // 2 if z % 2 == 0 else -(z + 1) // 2


# --- pack / unpack -------------------------------------------------------------------------------


def _fit_hawkes(history: Sequence[RawCommit], paths: list[str], depth: int) -> hawkes.Hawkes:
    probe = Model(paths, depth, [1.0], [[0.0]], 1.0)
    index = {p: i for i, p in enumerate(paths)}
    t, c = [], []
    for rc in history:
        fp = sorted({index[p] for p, _ in rc.changes})
        if fp:
            t.append(rc.t / 86_400.0)
            c.append(probe.primary(fp))
    if len(t) < 2:
        return hawkes.Hawkes(np.full(probe.k, 1e-3), np.zeros((probe.k, probe.k)), 1.0)
    order = np.argsort(np.asarray(t), kind="stable")
    ta, ca = np.asarray(t)[order], np.asarray(c, dtype=np.int64)[order]
    model, _ = hawkes.fit(ta, ca, probe.k, float(ta[0]), float(ta[-1]) + 1e-6)
    return model


@dataclass
class PackStats:
    commits: int
    blobs: int
    derived: int
    sections: dict[str, int]

    @property
    def total(self) -> int:
        return sum(self.sections.values())


def pack(repo: Path, out: Path, allow_generators: bool = False, force_generators: bool = False) -> PackStats:
    """Pack ``repo``. With generators allowed, the archive is built with and without executable
    compression and the smaller is kept (``force_generators`` keeps the generator variant)."""
    blob, stats = _pack_once(repo, allow_generators)
    if allow_generators and not force_generators:
        plain, plain_stats = _pack_once(repo, False)
        if len(plain) < len(blob):
            blob, stats = plain, plain_stats
    out.write_bytes(blob)
    return stats


def _pack_once(repo: Path, allow_generators: bool) -> tuple[bytes, PackStats]:
    history = read_history(repo)
    paths = sorted({p for rc in history for p, _ in rc.changes})
    depth = as_built_depth(paths) if paths else 1
    hk = _fit_hawkes(history, paths, depth)
    gens: list[executable.Generator] = []
    try:
        gens = executable.parse(git(repo, "show", "HEAD:cosmos.strata.toml").decode())
    except RuntimeError:
        gens = []
    header = {
        "v": 1,
        "paths": paths,
        "depth": depth,
        "mu": [_round(x) for x in hk.mu],
        "alpha": [[_round(x) for x in row] for row in hk.alpha],
        "beta": _round(hk.beta),
        "generators": [g.to_json() for g in gens] if allow_generators else [],
        "n": len(history),
    }
    model = Model(paths, depth, header["mu"], header["alpha"], header["beta"])  # type: ignore[arg-type]
    index = {p: i for i, p in enumerate(paths)}
    enc = Encoder()
    contents = bytearray()
    entries: list[tuple[str, bytes, bytes | None]] = []
    state: dict[str, bytes] = {}
    blobs = derived = 0
    prev_t = 0
    active = gens if allow_generators else []
    with BlobReader(repo) as reader:
        for rc in history:
            _time_encode(enc, model, rc.t - prev_t)
            prev_t = rc.t
            fp = tuple(sorted({index[p] for p, _ in rc.changes}))
            pi = model.pi_freqs(rc.t)
            if not fp:
                encode_freq(enc, model.k, pi)
                continue
            i = model.primary(fp)
            encode_freq(enc, i, pi)
            freqs = model.fp_freqs(i)
            if fp in model.tables[i]:
                encode_freq(enc, model.order[i].index(fp), freqs)
            else:
                encode_freq(enc, len(freqs) - 1, freqs)
                _escape_encode(enc, model, fp)
            deleted = {p for p, oid in rc.changes if oid is None}
            for p in fp:
                flag = 1 if paths[p] in deleted else 0
                encode_freq(enc, flag, model.del_freq)
                _bump(model.del_freq, flag, 1)
            model.update(i, fp)
            changes = sorted(rc.changes, key=lambda x: (any(g.matches(x[0]) for g in active), x[0]))
            for path, oid in changes:
                if oid is None:
                    state.pop(path, None)
                    continue
                data = reader.read(oid)
                kind, payload = _encode_content(path, data, state, active)
                contents += bytes([kind]) + _varint(len(payload)) + payload
                entries.append((path, data, payload if kind == KIND_DERIVED else None))
                blobs += 1
                derived += kind == KIND_DERIVED
                state[path] = data
    coded = enc.finish()
    solid = _solid(entries)
    contents = (
        bytearray([MODE_SOLID]) + solid
        if len(solid) < len(contents)
        else bytearray([MODE_PER_BLOB]) + contents
    )
    header_z = zstd.ZstdCompressor(level=LEVEL).compress(json.dumps(header, separators=(",", ":")).encode())
    msgs_z = zstd.ZstdCompressor(level=LEVEL).compress(
        "\x00".join(rc.msg for rc in history).encode("utf-8", "surrogateescape")
    )
    blob = (
        MAGIC
        + _varint(len(header_z))
        + header_z
        + _varint(len(coded))
        + coded
        + _varint(len(msgs_z))
        + msgs_z
        + bytes(contents)
    )
    sections = {
        "magic_and_lengths": len(blob) - len(header_z) - len(coded) - len(msgs_z) - len(contents),
        "header": len(header_z),
        "coded_stream": len(coded),
        "messages": len(msgs_z),
        "contents": len(contents),
    }
    return blob, PackStats(len(history), blobs, derived, sections)


def _solid_order(entries: Sequence[tuple[str, int]]) -> list[int]:
    """Solid-stream order: entries grouped by path, oldest first, so each version follows its predecessor."""
    return sorted(range(len(entries)), key=lambda i: (entries[i][0], i))


def _solid(entries: Sequence[tuple[str, bytes, bytes | None]]) -> bytes:
    """One long-window zstd frame over every stored blob, versions of a path adjacent; derived files
    keep their generator record."""
    table = bytearray(_varint(len(entries)))
    for _path, data, derived in entries:
        if derived is not None:
            table += bytes([KIND_DERIVED]) + _varint(len(derived)) + derived
        else:
            table += bytes([KIND_SOLID]) + _varint(len(data))
    order = _solid_order([(p, i) for i, (p, _, _) in enumerate(entries)])
    stream = b"".join(entries[i][1] for i in order if entries[i][2] is None)
    window = min(SOLID_WINDOW_LOG, max(10, math.ceil(math.log2(max(len(stream), 1))) + 1))
    params = zstd.ZstdCompressionParameters.from_level(
        LEVEL, window_log=window, enable_ldm=True, write_checksum=0
    )
    frame = zstd.ZstdCompressor(compression_params=params).compress(stream)
    return bytes(table) + _varint(len(frame)) + frame


def _encode_content(
    path: str, data: bytes, state: dict[str, bytes], gens: list[executable.Generator]
) -> tuple[int, bytes]:
    for gi, g in enumerate(gens):
        if g.matches(path):
            produced = executable.run(g, path, state)
            if produced == data:
                return KIND_DERIVED, _varint(gi) + bytes.fromhex(executable.blob_sha1(data))
    options = [
        (KIND_RAW, data),
        (KIND_ZSTD, zstd.ZstdCompressor(level=LEVEL, write_checksum=False).compress(data)),
    ]
    prev = state.get(path)
    if prev:
        d = zstd.ZstdCompressionDict(prev, dict_type=zstd.DICT_TYPE_RAWCONTENT)
        cz = zstd.ZstdCompressor(level=LEVEL, dict_data=d, write_checksum=False, write_dict_id=False)
        options.append((KIND_DELTA, cz.compress(data)))
    return min(options, key=lambda o: (len(o[1]), o[0]))


@dataclass
class Unpacked:
    t: int
    msg: str
    changes: dict[str, bytes | None]


def unpack_iter(archive: bytes, allow_generators: bool = False) -> Iterator[Unpacked]:
    if not archive.startswith(MAGIC):
        raise ValueError("not a Strata archive")
    buf = io.BytesIO(archive[len(MAGIC) :])
    header = json.loads(zstd.ZstdDecompressor().decompress(buf.read(_read_varint(buf))))
    coded = buf.read(_read_varint(buf))
    msgs = zstd.ZstdDecompressor().decompress(buf.read(_read_varint(buf))).decode("utf-8", "surrogateescape")
    messages = msgs.split("\x00") if header["n"] else []
    gens = [executable.Generator.from_json(g) for g in header["generators"]]
    if gens and not allow_generators:
        raise executable.GeneratorMismatch(
            "this archive stores derived files; unpack with generators allowed"
        )
    paths: list[str] = header["paths"]
    model = Model(paths, header["depth"], header["mu"], header["alpha"], header["beta"])
    dec = Decoder(coded)
    # Phase 1: the coded stream alone gives every commit's time, footprint and delete flags.
    meta: list[tuple[int, list[str], list[str]]] = []  # (time, deleted paths, live paths in content order)
    t = None
    for _ in range(header["n"]):
        dt = _time_decode(dec, model)
        t = dt if t is None else t + dt  # the first gap is from 0, so t is absolute
        pi = model.pi_freqs(t)
        i = dec.decode_freq(pi)
        if i == model.k:
            meta.append((t, [], []))
            continue
        freqs = model.fp_freqs(i)
        j = dec.decode_freq(freqs)
        fp = model.order[i][j] if j < len(freqs) - 1 else _escape_decode(dec, model)
        flags = []
        for _ in fp:
            flag = dec.decode_freq(model.del_freq)
            _bump(model.del_freq, flag, 1)
            flags.append(flag)
        model.update(i, fp)
        live = sorted(
            (paths[p] for p, f in zip(fp, flags, strict=True) if not f),
            key=lambda x: (any(g.matches(x) for g in gens), x),
        )
        meta.append((t, [paths[p] for p, f in zip(fp, flags, strict=True) if f], live))
    # Phase 2: contents, per blob or from one solid stream.
    mode = buf.read(1)[0]
    entry_paths = [p for _, _, live in meta for p in live]
    solid_data: dict[int, bytes] = {}
    records: list[tuple[int, bytes]] = []
    if mode == MODE_SOLID:
        count = _read_varint(buf)
        if count != len(entry_paths):
            raise ValueError("corrupt archive: content table does not match the coded stream")
        lengths: dict[int, int] = {}
        for k in range(count):
            kind = buf.read(1)[0]
            if kind == KIND_DERIVED:
                records.append((kind, buf.read(_read_varint(buf))))
            else:
                lengths[k] = _read_varint(buf)
                records.append((kind, b""))
        stream = zstd.ZstdDecompressor().decompress(
            buf.read(_read_varint(buf)), max_output_size=sum(lengths.values())
        )
        pos = 0
        for k in _solid_order([(p, k) for k, p in enumerate(entry_paths)]):
            if k in lengths:
                solid_data[k] = stream[pos : pos + lengths[k]]
                pos += lengths[k]
    state: dict[str, bytes] = {}
    k = 0
    for n, (when, deleted, live) in enumerate(meta):
        changes: dict[str, bytes | None] = {}
        for path in deleted:
            changes[path] = None
            state.pop(path, None)
        for path in live:
            if mode == MODE_SOLID:
                kind, payload = records[k]
                data = (
                    solid_data[k] if kind == KIND_SOLID else _decode_content(path, kind, payload, state, gens)
                )
            else:
                kind = buf.read(1)[0]
                data = _decode_content(path, kind, buf.read(_read_varint(buf)), state, gens)
            changes[path] = data
            state[path] = data
            k += 1
        yield Unpacked(when, messages[n], changes)


def _decode_content(
    path: str, kind: int, payload: bytes, state: dict[str, bytes], gens: list[executable.Generator]
) -> bytes:
    if kind == KIND_RAW:
        return payload
    if kind == KIND_ZSTD:
        return zstd.ZstdDecompressor().decompress(payload)
    if kind == KIND_DELTA:
        d = zstd.ZstdCompressionDict(state[path], dict_type=zstd.DICT_TYPE_RAWCONTENT)
        return zstd.ZstdDecompressor(dict_data=d).decompress(payload)
    if kind == KIND_DERIVED:
        b = io.BytesIO(payload)
        gi = _read_varint(b)
        want = b.read(20).hex()
        produced = executable.run(gens[gi], path, state)
        if produced is None or executable.blob_sha1(produced) != want:
            raise executable.GeneratorMismatch(f"generator for {path} did not reproduce blob {want}")
        return produced
    raise ValueError(f"unknown content kind {kind}")


def unpack(archive: Path, out: Path, allow_generators: bool = False) -> dict[str, Any]:
    """Write ``out/blobs/<sha1>`` (content-addressed) and ``out/manifest.jsonl`` (one line per commit)."""
    (out / "blobs").mkdir(parents=True, exist_ok=True)
    n = 0
    with (out / "manifest.jsonl").open("w") as man:
        for item in unpack_iter(archive.read_bytes(), allow_generators):
            row: dict[str, Any] = {"t": item.t, "msg": item.msg, "changes": {}}
            for path, data in sorted(item.changes.items()):
                if data is None:
                    row["changes"][path] = None
                    continue
                sha = executable.blob_sha1(data)
                (out / "blobs" / sha).write_bytes(data)
                row["changes"][path] = sha
            man.write(json.dumps(row, sort_keys=True, ensure_ascii=False) + "\n")
            n += 1
    return {"commits": n}


def verify(repo: Path, archive: Path, allow_generators: bool = False) -> int:
    """Check every blob of every commit against git by SHA-1; return the number of blobs checked."""
    history = read_history(repo)
    checked = 0
    for rc, item in zip(history, unpack_iter(archive.read_bytes(), allow_generators), strict=True):
        if item.t != rc.t or item.msg != rc.msg:
            raise AssertionError(f"commit {rc.sha}: time or message differs")
        want = dict(rc.changes)
        if set(want) != set(item.changes):
            raise AssertionError(f"commit {rc.sha}: changed paths differ")
        for path, oid in want.items():
            data = item.changes[path]
            got = None if data is None else executable.blob_sha1(data)
            if got != oid:
                raise AssertionError(f"commit {rc.sha}: {path} is {got}, git has {oid}")
            checked += data is not None
    return checked
