"""The float caveat is gone: no source file and no CHANGELOG line says a JSON number is read
through a float, since a model's number field now reads it exactly.
"""

import re
from pathlib import Path

import pytest

import greenrobin_stocks

pytestmark = pytest.mark.unit

CAVEAT = re.compile(r"through a float|arrives? as a float|arrive as floats", re.IGNORECASE)
PACKAGE = Path(greenrobin_stocks.__file__).parent
CHANGELOG = Path(__file__).parent.parent.parent / "CHANGELOG.md"


def caveats(path: Path) -> list[str]:
    lines = path.read_text(encoding="utf-8").splitlines()
    return [f"{path.name}:{number}" for number, line in enumerate(lines, 1) if CAVEAT.search(line)]


def test_no_source_file_states_the_float_caveat():
    found = [hit for path in sorted(PACKAGE.rglob("*.py")) for hit in caveats(path)]

    assert found == []


def test_the_changelog_doesnt_state_the_float_caveat():
    assert caveats(CHANGELOG) == []
