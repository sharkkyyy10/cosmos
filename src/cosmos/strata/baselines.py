"""Strata baselines: git's own aggressive pack, and zstd -19 --long over a tar of every blob version."""

from __future__ import annotations

import io
import math
import subprocess
import tarfile
import tempfile
from pathlib import Path

import zstandard as zstd

from cosmos.gitio import BlobReader, git_env
from cosmos.strata.codec import read_history


def git_gc_aggressive(repo: Path) -> int:
    """Bytes of the pack files after ``git gc --aggressive`` on a fresh clone (HEAD's history only)."""
    with tempfile.TemporaryDirectory(prefix="strata-gc-") as tmp:
        clone = Path(tmp) / "c.git"
        env = git_env()
        subprocess.run(
            ["git", "clone", "-q", "--bare", "--no-local", "--single-branch", str(repo), str(clone)],
            check=True,
            env=env,
        )
        subprocess.run(
            [
                "git",
                "-C",
                str(clone),
                "-c",
                "core.hooksPath=/dev/null",
                "-c",
                "pack.threads=1",
                "gc",
                "-q",
                "--aggressive",
                "--prune=now",
            ],
            check=True,
            env=env,
        )
        return sum(p.stat().st_size for p in (clone / "objects" / "pack").glob("*.pack"))


def zstd_tar(repo: Path) -> int:
    """Bytes of ``zstd -19 --long`` over a tar holding every blob version in commit order."""
    raw = io.BytesIO()
    with tarfile.open(fileobj=raw, mode="w", format=tarfile.USTAR_FORMAT) as tar, BlobReader(repo) as blobs:
        for n, rc in enumerate(read_history(repo)):
            for _path, oid in rc.changes:
                if oid is None:
                    continue
                data = blobs.read(oid)
                info = tarfile.TarInfo(name=f"{n}/{oid}")
                info.size = len(data)
                info.mtime = 0
                tar.addfile(info, io.BytesIO(data))
    data = raw.getvalue()
    window = min(31, max(10, math.ceil(math.log2(max(len(data), 1))) + 1))
    params = zstd.ZstdCompressionParameters.from_level(19, window_log=window, enable_ldm=True)
    return len(zstd.ZstdCompressor(compression_params=params).compress(data))
