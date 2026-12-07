from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def git_repo(tmp_path: Path):
    """A factory for tiny git repositories: commit({path: text|None}, msg)."""
    repo = tmp_path / "repo"
    repo.mkdir()
    env = dict(
        os.environ,
        GIT_AUTHOR_NAME="t",
        GIT_AUTHOR_EMAIL="t@example.invalid",
        GIT_COMMITTER_NAME="t",
        GIT_COMMITTER_EMAIL="t@example.invalid",
    )
    subprocess.run(["git", "init", "-q", "-b", "main", str(repo)], check=True, env=env)
    clock = [1_700_000_000]

    def commit(
        changes: dict[str, str | None], msg: str = "change", renames: dict[str, str] | None = None
    ) -> None:
        for old, new in (renames or {}).items():
            (repo / new).parent.mkdir(parents=True, exist_ok=True)
            subprocess.run(["git", "-C", str(repo), "mv", old, new], check=True, env=env)
        for path, text in changes.items():
            p = repo / path
            if text is None:
                subprocess.run(["git", "-C", str(repo), "rm", "-q", path], check=True, env=env)
                continue
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(text)
        subprocess.run(["git", "-C", str(repo), "add", "-A"], check=True, env=env)
        clock[0] += 3600
        e = dict(env, GIT_AUTHOR_DATE=f"{clock[0]} +0000", GIT_COMMITTER_DATE=f"{clock[0]} +0000")
        subprocess.run(
            ["git", "-C", str(repo), "-c", "core.hooksPath=/dev/null", "commit", "-q", "-m", msg],
            check=True,
            env=e,
        )

    commit.repo = repo  # type: ignore[attr-defined]
    return commit
