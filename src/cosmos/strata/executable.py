"""Executable compression: store the command that reproduces a derived file, not its bytes.

A file is derived if ``cosmos.strata.toml`` declares a generator ``{output_glob, command, inputs}`` and
re-running the command on the inputs in an empty temporary directory reproduces the file exactly. Strata
checks that at pack time and again at unpack time, and fails loudly on a mismatch. Generators are code
from the repository, so they only run when the caller passes ``allow_generators``; network access is
removed with ``unshare -rn`` where the system allows it.
"""

from __future__ import annotations

import fnmatch
import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
import tomllib
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path


class GeneratorMismatch(RuntimeError):
    pass


@dataclass(frozen=True)
class Generator:
    output_glob: str
    command: tuple[str, ...]
    inputs: tuple[str, ...]

    def matches(self, path: str) -> bool:
        return fnmatch.fnmatch(path, self.output_glob)

    def to_json(self) -> dict[str, object]:
        return {"output_glob": self.output_glob, "command": list(self.command), "inputs": list(self.inputs)}

    @staticmethod
    def from_json(d: Mapping[str, object]) -> Generator:
        command, inputs = d["command"], d["inputs"]
        assert isinstance(command, list) and isinstance(inputs, list)
        return Generator(str(d["output_glob"]), tuple(str(x) for x in command), tuple(str(x) for x in inputs))


def parse(text: str) -> list[Generator]:
    doc = tomllib.loads(text)
    return [
        Generator(
            str(d["output_glob"]), tuple(str(x) for x in d["command"]), tuple(str(x) for x in d["inputs"])
        )
        for d in doc.get("derived", [])
    ]


def blob_sha1(data: bytes) -> str:
    return hashlib.sha1(b"blob %d\0" % len(data) + data, usedforsecurity=False).hexdigest()


def _sandbox_prefix() -> list[str]:
    unshare = shutil.which("unshare")
    if unshare is None:
        return []
    try:
        ok = (
            subprocess.run([unshare, "-rn", "true"], capture_output=True, timeout=5, check=False).returncode
            == 0
        )
    except (OSError, subprocess.SubprocessError):
        ok = False
    return [unshare, "-rn"] if ok else []


_PREFIX: list[str] | None = None


def run(gen: Generator, output: str, files: Mapping[str, bytes]) -> bytes | None:
    """Run ``gen`` on ``files`` (path -> bytes) in a fresh directory; return the output or None."""
    global _PREFIX
    if _PREFIX is None:
        _PREFIX = _sandbox_prefix()
    if any(i not in files for i in gen.inputs):
        return None
    with tempfile.TemporaryDirectory(prefix="strata-gen-") as tmp:
        root = Path(tmp)
        for name in gen.inputs:
            p = root / name
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(files[name])
        (root / output).parent.mkdir(parents=True, exist_ok=True)
        cmd = [sys.executable if part == "{python}" else part for part in gen.command]
        env = {
            "PATH": os.defpath,
            "HOME": tmp,
            "LC_ALL": "C",
            "PYTHONHASHSEED": "0",
            "PYTHONDONTWRITEBYTECODE": "1",
        }
        try:
            proc = subprocess.run(
                _PREFIX + cmd,
                cwd=root,
                env=env,
                capture_output=True,
                timeout=60,
                stdin=subprocess.DEVNULL,
                check=False,
            )
        except (OSError, subprocess.SubprocessError):
            return None
        out = root / output
        if proc.returncode != 0 or not out.is_file():
            return None
        return out.read_bytes()
