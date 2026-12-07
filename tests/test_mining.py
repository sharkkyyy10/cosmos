from __future__ import annotations

from cosmos.mining import as_built_depth, as_built_map, mine, module_of


def test_renames_keep_one_identity(git_repo):
    git_repo({"a/x.py": "one\n" * 20, "a/y.py": "y\n"}, "add")
    git_repo({}, "move x", renames={"a/x.py": "b/x2.py"})
    git_repo({"b/x2.py": "one\n" * 20 + "two\n"}, "edit")
    commits, stats = mine(git_repo.repo)
    assert stats.renames == 1
    assert [c.files for c in commits] == [("a/y.py", "b/x2.py"), ("b/x2.py",), ("b/x2.py",)]
    assert commits[0].path_of("b/x2.py") == "a/x.py"
    assert commits[2].path_of("b/x2.py") == "b/x2.py"


def test_mass_commits_are_counted_not_silently_dropped(git_repo):
    git_repo({"src/a.py": "a\n"}, "first")
    git_repo({f"gen/f{i}.py": f"{i}\n" for i in range(201)}, "reformat everything")
    git_repo({"src/a.py": "b\n"}, "third")
    commits, stats = mine(git_repo.repo)
    assert len(commits) == 2
    assert stats.mass_excluded == 1
    assert stats.commits_seen == 3


def test_binary_and_vendored_files_are_excluded(git_repo):
    git_repo({"src/a.py": "a\n", "vendor/lib.py": "v\n", "node_modules/m/i.js": "x\n"}, "first")
    (git_repo.repo / "logo.bin").write_bytes(bytes(range(256)) * 4)
    git_repo({"src/b.py": "b\n"}, "with binary")
    commits, stats = mine(git_repo.repo)
    assert [c.files for c in commits] == [("src/a.py",), ("src/b.py",)]
    assert stats.binary_paths == 1
    assert stats.vendored_paths == 2


def test_as_built_depth_picks_smallest_depth_in_range():
    files = [f"pkg/{m}/f{i}.py" for m in "abcdef" for i in range(3)]
    assert as_built_depth(files) == 2
    assignment = as_built_map(files)
    assert assignment["pkg/a/f0.py"] == "pkg/a"
    assert module_of("README.md", 2) == "."
