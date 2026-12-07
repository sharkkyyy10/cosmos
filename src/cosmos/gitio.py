"""Thin, fast access to a git repository through the git CLI."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path
from types import TracebackType

GIT_ENV = {
    "GIT_CONFIG_NOSYSTEM": "1",
    "GIT_TERMINAL_PROMPT": "0",
    "LC_ALL": "C",
}


def git_env() -> dict[str, str]:
    env = dict(os.environ)
    env.update(GIT_ENV)
    return env


def git(repo: Path | str, *args: str, input_bytes: bytes | None = None) -> bytes:
    """Run a git command in ``repo`` and return stdout; raise on failure."""
    proc = subprocess.run(
        ["git", "-C", str(repo), "-c", "core.hooksPath=/dev/null", *args],
        input=input_bytes,
        capture_output=True,
        env=git_env(),
        check=False,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)} failed: {proc.stderr.decode(errors='replace').strip()}")
    return proc.stdout


class BlobReader:
    """A persistent ``git cat-file --batch`` process with a small cache."""

    def __init__(self, repo: Path | str) -> None:
        self._proc = subprocess.Popen(
            ["git", "-C", str(repo), "cat-file", "--batch"],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            env=git_env(),
        )
        self._cache: dict[str, bytes] = {}

    def read(self, oid: str) -> bytes:
        hit = self._cache.get(oid)
        if hit is not None:
            return hit
        assert self._proc.stdin is not None and self._proc.stdout is not None
        self._proc.stdin.write(oid.encode() + b"\n")
        self._proc.stdin.flush()
        header = self._proc.stdout.readline().split()
        if len(header) < 3 or header[1] == b"missing":
            raise KeyError(oid)
        size = int(header[2])
        data = self._proc.stdout.read(size)
        self._proc.stdout.read(1)
        if len(self._cache) > 50_000:
            self._cache.clear()
        self._cache[oid] = data
        return data

    def close(self) -> None:
        if self._proc.stdin is not None:
            self._proc.stdin.close()
        self._proc.wait()

    def __enter__(self) -> BlobReader:
        return self

    def __exit__(
        self, exc_type: type[BaseException] | None, exc: BaseException | None, tb: TracebackType | None
    ) -> None:
        self.close()


def ls_tree(repo: Path | str, rev: str) -> dict[str, str]:
    """Map path -> blob id for every regular file in ``rev``."""
    out: dict[str, str] = {}
    raw = git(repo, "ls-tree", "-r", "-z", "--full-tree", rev)
    for entry in raw.split(b"\0"):
        if not entry:
            continue
        meta, path = entry.split(b"\t", 1)
        mode, kind, oid = meta.split()
        if kind == b"blob" and mode in (b"100644", b"100755"):
            out[path.decode("utf-8", errors="surrogateescape")] = oid.decode()
    return out


def is_git_repo(path: Path | str) -> bool:
    return (Path(path) / ".git").exists() or (Path(path) / "HEAD").exists()
