import json
from pathlib import Path

from cosmos.fixtures import build


def test_cross_language_fixtures_are_current():
    path = Path(__file__).parent / "fixtures" / "kernels.json"
    assert json.loads(path.read_text()) == json.loads(json.dumps(build(), sort_keys=True)), (
        "run: cosmos fixtures write tests/fixtures"
    )
