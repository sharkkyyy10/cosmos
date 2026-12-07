"""Validate result files against the shared JSON Schemas in ``schemas/``."""

from __future__ import annotations

import json
from functools import cache
from importlib import resources
from pathlib import Path
from typing import Any

import jsonschema

KINDS = ("certificate", "visa", "seismo", "placement", "atlas", "ledger", "mbb")


def schema_dir() -> Path:
    here = Path(__file__).resolve()
    repo = here.parents[2] / "schemas"
    if repo.is_dir():
        return repo
    return Path(str(resources.files("cosmos") / "schemas"))


@cache
def load_schema(kind: str) -> dict[str, Any]:
    if kind not in KINDS:
        raise ValueError(f"unknown schema kind '{kind}' (known: {', '.join(KINDS)})")
    data: dict[str, Any] = json.loads((schema_dir() / f"{kind}.schema.json").read_text())
    return data


def errors(kind: str, doc: object) -> list[str]:
    validator = jsonschema.Draft202012Validator(load_schema(kind))
    return [
        f"{'/'.join(str(p) for p in e.absolute_path) or '<root>'}: {e.message}"
        for e in validator.iter_errors(doc)
    ]


def check_file(kind: str, path: Path) -> list[str]:
    try:
        doc = json.loads(path.read_text())
    except (OSError, json.JSONDecodeError) as exc:
        return [f"cannot read: {exc}"]
    return errors(kind, doc)
