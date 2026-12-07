"""Mine a git history into a stream of commits with rename-stable file identities."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from pathlib import Path

from cosmos.gitio import git

MAX_FILES = 200
VENDORED = frozenset({"vendor", "node_modules", "third_party"})


@dataclass(frozen=True)
class Commit:
    """One commit. ``files`` are stable identities (the file's final name); ``paths`` are the
    paths the files had in this commit, aligned with ``files``."""

    sha: str
    t: int
    files: tuple[str, ...]
    msg: str
    paths: tuple[str, ...] = ()

    def path_of(self, file: str) -> str:
        if not self.paths:
            return file
        return self.paths[self.files.index(file)]

    def to_json(self) -> dict[str, object]:
        out: dict[str, object] = {"sha": self.sha, "t": self.t, "files": list(self.files), "msg": self.msg}
        if self.paths and self.paths != self.files:
            out["paths"] = list(self.paths)
        return out

    @staticmethod
    def from_json(d: dict[str, object]) -> Commit:
        files = tuple(str(f) for f in d["files"])  # type: ignore[attr-defined]
        paths = tuple(str(p) for p in d.get("paths", files))  # type: ignore[attr-defined]
        return Commit(sha=str(d["sha"]), t=int(d["t"]), files=files, msg=str(d["msg"]), paths=paths)  # type: ignore[call-overload]


@dataclass
class MineStats:
    commits_seen: int = 0
    mass_excluded: int = 0
    empty_after_filter: int = 0
    binary_paths: int = 0
    vendored_paths: int = 0
    renames: int = 0
    mass_shas: list[str] = field(default_factory=list)

    def to_json(self) -> dict[str, object]:
        return {
            "commits_seen": self.commits_seen,
            "mass_excluded": self.mass_excluded,
            "empty_after_filter": self.empty_after_filter,
            "binary_paths": self.binary_paths,
            "vendored_paths": self.vendored_paths,
            "renames": self.renames,
        }


def _unquote(p: str) -> str:
    """Undo git's C-style path quoting."""
    if not (len(p) >= 2 and p[0] == '"' and p[-1] == '"'):
        return p
    body = p[1:-1].encode("latin-1", errors="backslashreplace")
    out = bytearray()
    i = 0
    simple = {ord("n"): 10, ord("t"): 9, ord('"'): 34, ord("\\"): 92, ord("a"): 7, ord("b"): 8, ord("f"): 12}
    simple |= {ord("r"): 13, ord("v"): 11}
    while i < len(body):
        c = body[i]
        if c == 92 and i + 1 < len(body):
            n = body[i + 1]
            if n in simple:
                out.append(simple[n])
                i += 2
                continue
            if 48 <= n <= 55 and i + 3 < len(body):
                out.append(int(body[i + 1 : i + 4], 8))
                i += 4
                continue
        out.append(c)
        i += 1
    return out.decode("utf-8", errors="surrogateescape")


def _is_vendored(path: str) -> bool:
    return any(part in VENDORED for part in path.split("/")[:-1])


def _binary_paths(repo: Path) -> set[str]:
    raw = git(
        repo, "-c", "core.quotePath=false", "log", "--no-merges", "--format=", "--numstat", "--no-renames"
    )
    out: set[str] = set()
    for line in raw.decode("utf-8", errors="surrogateescape").splitlines():
        if line.startswith("-\t-\t"):
            out.add(_unquote(line[4:]))
    return out


def mine(repo: Path | str, rev: str = "HEAD") -> tuple[list[Commit], MineStats]:
    """Return the commit stream of ``repo`` (oldest first) and mining statistics."""
    repo = Path(repo)
    raw = git(
        repo,
        "-c",
        "core.quotePath=false",
        "log",
        "--no-merges",
        "--reverse",
        "--format=%x01%H%x00%ct%x00%s",
        "--name-status",
        "-M",
        rev,
    ).decode("utf-8", errors="surrogateescape")
    binary = _binary_paths(repo)
    stats = MineStats()

    # Pass 1: raw records with integer identities that follow renames forward.
    alias: dict[str, int] = {}
    latest: dict[int, str] = {}
    next_id = 0
    records: list[tuple[str, int, str, list[tuple[int, str]]]] = []
    vendored_seen: set[str] = set()

    def ident(path: str) -> int:
        nonlocal next_id
        if path not in alias:
            alias[path] = next_id
            next_id += 1
        return alias[path]

    for block in raw.split("\x01")[1:]:
        lines = block.split("\n")
        sha, t, msg = lines[0].split("\x00", 2)
        changes: list[tuple[int, str]] = []
        for line in lines[1:]:
            if not line:
                continue
            parts = line.split("\t")
            status = parts[0]
            if status.startswith("R") and len(parts) == 3:
                old, new = _unquote(parts[1]), _unquote(parts[2])
                i = ident(old)
                del alias[old]
                alias[new] = i
                latest[i] = new
                stats.renames += 1
                changes.append((i, new))
            elif status.startswith("C") and len(parts) == 3:
                new = _unquote(parts[2])
                i = ident(new)
                latest[i] = new
                changes.append((i, new))
            elif len(parts) >= 2:
                path = _unquote(parts[1])
                i = ident(path)
                latest[i] = path
                changes.append((i, path))
                if status == "D":
                    del alias[path]
        stats.commits_seen += 1
        records.append((sha, int(t), msg, changes))

    # Final names; if two identities end with the same name, older ones get a suffix.
    owner: dict[str, int] = {}
    for i in sorted(latest):
        owner[latest[i]] = i
    name: dict[int, str] = {}
    for i, p in latest.items():
        name[i] = p if owner[p] == i else f"{p}~{i}"

    commits: list[Commit] = []
    for sha, when, msg, changes in records:
        seen: dict[str, str] = {}
        for i, path in changes:
            if path in binary:
                continue
            if _is_vendored(path):
                vendored_seen.add(path)
                continue
            seen.setdefault(name[i], path)
        if not seen:
            stats.empty_after_filter += 1
            continue
        if len(seen) > MAX_FILES:
            stats.mass_excluded += 1
            stats.mass_shas.append(sha)
            continue
        files = tuple(sorted(seen))
        commits.append(Commit(sha=sha, t=when, files=files, msg=msg, paths=tuple(seen[f] for f in files)))
    stats.binary_paths = len(binary)
    stats.vendored_paths = len(vendored_seen)
    return commits, stats


def write_stream(commits: Iterable[Commit], out: Path) -> None:
    with out.open("w") as fh:
        for c in commits:
            fh.write(json.dumps(c.to_json(), sort_keys=True) + "\n")


def read_stream(path: Path) -> list[Commit]:
    return [Commit.from_json(json.loads(line)) for line in path.read_text().splitlines() if line]


def stream_sha256(commits: Sequence[Commit]) -> str:
    h = hashlib.sha256()
    for c in commits:
        h.update(json.dumps(c.to_json(), sort_keys=True).encode())
        h.update(b"\n")
    return h.hexdigest()


# --- module maps --------------------------------------------------------------------------------


def module_of(path: str, depth: int) -> str:
    parts = path.split("/")
    d = min(depth, len(parts) - 1)
    return "/".join(parts[:d]) if d > 0 else "."


def as_built_depth(files: Iterable[str]) -> int:
    """Smallest directory depth giving between 4 and 64 modules (closest to that range if none)."""
    files = list(files)
    best_d, best_gap = 1, None
    for d in range(1, 9):
        k = len({module_of(f, d) for f in files})
        if 4 <= k <= 64:
            return d
        gap = 4 - k if k < 4 else k - 64
        if best_gap is None or gap < best_gap:
            best_d, best_gap = d, gap
    return best_d


def as_built_map(files: Iterable[str], depth: int | None = None) -> dict[str, str]:
    files = sorted(set(files))
    d = as_built_depth(files) if depth is None else depth
    return {f: module_of(f, d) for f in files}


def all_files(commits: Iterable[Commit]) -> list[str]:
    return sorted({f for c in commits for f in c.files})
