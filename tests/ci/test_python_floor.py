"""Tests that every `ci/` script parses as Python 3.11.

`tests/ci/` runs these scripts with the suite's own interpreter, and the unit suite
runs on Python 3.11 to 3.14, so a 3.12-only form such as a `type` statement or a
type-parameter list breaks it on 3.11. Ruff and pyright check `ci/` at 3.11 too, but
from settings an edit can raise to the 3.12 that CI runs `ci/` on; this check holds
whatever they say. It parses each script for 3.11 under any interpreter; it doesn't
catch a standard-library name newer than 3.11.
"""

import ast
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

CI = Path(__file__).resolve().parents[2] / "ci"
SCRIPTS = sorted(CI.glob("*.py"))


def test_finds_the_ci_scripts() -> None:
    assert SCRIPTS


@pytest.mark.parametrize("path", SCRIPTS, ids=lambda path: path.name)
def test_parses_for_python_3_11(path: Path) -> None:
    try:
        ast.parse(path.read_text(encoding="utf-8"), filename=str(path), feature_version=(3, 11))
    except SyntaxError as error:
        pytest.fail(f"{path}:{error.lineno}: {error.msg}")
