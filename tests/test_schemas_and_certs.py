from __future__ import annotations

import json
from pathlib import Path

import pytest

from cosmos import cert
from cosmos.schemas import KINDS, errors

FIX = Path(__file__).parent / "fixtures" / "schemas"


def _cases(kind: str, which: str) -> list[Path]:
    return sorted((FIX / kind / which).glob("*.json"))


@pytest.mark.parametrize("kind", KINDS)
def test_every_valid_fixture_validates(kind):
    cases = _cases(kind, "valid")
    assert cases, f"no valid fixtures for {kind}"
    for p in cases:
        assert errors(kind, json.loads(p.read_text())) == [], p.name


@pytest.mark.parametrize("kind", KINDS)
def test_every_invalid_fixture_is_rejected(kind):
    cases = _cases(kind, "invalid")
    assert cases, f"no invalid fixtures for {kind}"
    for p in cases:
        assert errors(kind, json.loads(p.read_text())) != [], p.name


def _cert() -> dict:
    return cert.make(
        "limit",
        "a claim",
        "synth:7",
        "a..b",
        "0" * 64,
        7,
        "cosmos limit synth:7",
        {"x": 1.23456789, "y": [0.1 + 0.2]},
        "pass",
        True,
    )


def test_canonical_hash_ignores_key_order_and_rounds_floats():
    c = _cert()
    assert c["result"] == {"x": 1.23457, "y": [0.3]}
    shuffled = dict(reversed(list(c.items())))
    assert cert.canonical_bytes(shuffled) == cert.canonical_bytes(c)
    assert errors("certificate", c) == []


def test_tampering_is_detected(tmp_path):
    c = _cert()
    c["result"]["x"] = 9.0
    path = cert.write(c, tmp_path, "tampered")
    outcome = cert.verify_one(path)
    assert not outcome.ok and "hash mismatch" in outcome.message


def test_empty_directory_verifies_trivially(tmp_path):
    assert cert.verify_dir(tmp_path, quick=True) == []


def test_every_committed_certificate_command_is_a_real_cli_command():
    from typer.testing import CliRunner

    from cosmos.cli import app

    for p in sorted((Path(__file__).parents[1] / "results" / "certificates").glob("*.json")):
        argv = json.loads(p.read_text())["command"].split()[1:]
        words = [a for a in argv if not a.startswith("--")][:2]
        res = CliRunner().invoke(app, [*words[: 2 if words[0] in ("redshift", "strata") else 1], "--help"])
        assert res.exit_code == 0, (p.name, res.output)
