from __future__ import annotations

import pytest

from cosmos import engines
from cosmos.hubble import plateaus, variation_of_information


@pytest.mark.parametrize("seed", [1, 7])
def test_the_planted_hierarchy_appears_as_exactly_two_plateaus(seed):
    result, verdict, _ = engines.hubble(f"synth:{seed}:full", "auto", seed, 100)
    assert len(result["plateaus"]) == 2
    first, second = result["planted_levels"]
    assert first["vs_modules"] >= 0.8 and second["vs_groups"] >= 0.8
    assert result["plateaus"][0]["modules"] > result["plateaus"][1]["modules"] == 2
    assert verdict == "pass"
    cosmetic = {(b["a"], b["b"]) for b in result["boundaries"] if b["cosmetic"]}
    assert ("gen", "store") in cosmetic and ("store", "tools") in cosmetic


def test_variation_of_information_and_plateau_runs():
    a = [0, 0, 1, 1]
    assert variation_of_information(a, [5, 5, 7, 7]) == 0.0
    assert variation_of_information(a, [0, 1, 0, 1]) > 0.4
    parts = [a] * 7 + [[0, 1, 2, 3]] * 2 + [[0, 0, 0, 0]] * 6
    assert plateaus(parts) == [(0, 6), (9, 14)]
