"""The public corpus for ``bench --full``: clone once, pin every HEAD in ``corpus/corpus.lock.json``."""

from __future__ import annotations

import json
import os
import subprocess
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from cosmos.gitio import git, git_env

MIN_TEST_COMMITS = 30


def root() -> Path:
    return Path(os.environ.get("COSMOS_CORPUS", Path.cwd() / "corpus"))


def entries() -> list[dict[str, str]]:
    doc: dict[str, Any] = json.loads((root() / "corpus.json").read_text())
    return list(doc["repos"])


def lock_path() -> Path:
    return root() / "corpus.lock.json"


def load_lock() -> dict[str, Any]:
    p = lock_path()
    return json.loads(p.read_text()) if p.exists() else {"lock_version": 1, "repos": {}}


def repo_path(name: str) -> Path:
    return root() / "repos" / f"{name}.git"


def ensure(name: str) -> Path:
    """Clone ``name`` if needed and make HEAD the locked SHA (recording it on first use)."""
    entry = next(e for e in entries() if e["name"] == name)
    path = repo_path(name)
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(["git", "clone", "-q", "--bare", entry["url"], str(path)], check=True, env=git_env())
    lock = load_lock()
    pinned = lock["repos"].get(name)
    if pinned is None:
        sha = git(path, "rev-parse", "HEAD").decode().strip()
        when = int(git(path, "log", "-1", "--format=%ct", sha).decode())
        lock["repos"][name] = {
            "url": entry["url"],
            "sha": sha,
            "head_time": when,
            "locked_at": datetime.now(UTC).strftime("%Y-%m-%d"),
        }
        lock["repos"] = dict(sorted(lock["repos"].items()))
        lock_path().write_text(json.dumps(lock, indent=2) + "\n")
        pinned = lock["repos"][name]
    try:
        git(path, "cat-file", "-e", pinned["sha"])
    except RuntimeError:
        subprocess.run(
            ["git", "-C", str(path), "fetch", "-q", "origin", pinned["sha"]], check=True, env=git_env()
        )
    git(path, "update-ref", "HEAD", pinned["sha"])
    return path


def split_year(times: list[int], lock_time: int) -> int:
    """The test year: the last full calendar year before the lock with at least MIN_TEST_COMMITS commits."""
    last_full = datetime.fromtimestamp(lock_time, UTC).year - 1
    for year in range(last_full, last_full - 15, -1):
        lo = int(datetime(year, 1, 1, tzinfo=UTC).timestamp())
        hi = int(datetime(year + 1, 1, 1, tzinfo=UTC).timestamp())
        if sum(lo <= t < hi for t in times) >= MIN_TEST_COMMITS:
            return year
    return last_full


def year_start(year: int) -> int:
    return int(datetime(year, 1, 1, tzinfo=UTC).timestamp())
