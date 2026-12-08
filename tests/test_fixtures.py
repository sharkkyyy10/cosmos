import json
import math
from pathlib import Path

from cosmos.fixtures import build


def _same(a: object, b: object, at: str = "$") -> None:
    """Structure, integers and strings exactly; floats to 1e-12 relative (last-bit BLAS/libm differences
    between machines are not staleness)."""
    if isinstance(a, float) or isinstance(b, float):
        assert isinstance(a, (int, float)) and isinstance(b, (int, float)), at
        assert math.isclose(a, b, rel_tol=1e-12, abs_tol=1e-12), f"{at}: {a} != {b}"
    elif isinstance(a, dict):
        assert isinstance(b, dict) and a.keys() == b.keys(), at
        for k in a:
            _same(a[k], b[k], f"{at}.{k}")
    elif isinstance(a, list):
        assert isinstance(b, list) and len(a) == len(b), at
        for i, (x, y) in enumerate(zip(a, b, strict=True)):
            _same(x, y, f"{at}[{i}]")
    else:
        assert a == b, f"{at}: {a!r} != {b!r}"


def test_cross_language_fixtures_are_current():
    """If this fails, run: cosmos fixtures write tests/fixtures"""
    path = Path(__file__).parent / "fixtures" / "kernels.json"
    _same(json.loads(path.read_text()), json.loads(json.dumps(build(), sort_keys=True)))


def test_the_comparison_catches_real_changes():
    import pytest

    with pytest.raises(AssertionError):
        _same({"x": [1.0, 2.0]}, {"x": [1.0, 2.0000001]})
    with pytest.raises(AssertionError):
        _same({"x": [1, 2]}, {"x": [1, 2, 3]})
    _same({"x": 1.0}, {"x": 1.0 + 1e-15})
