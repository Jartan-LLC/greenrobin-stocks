"""#19's login part: no file of the sessions slot silences one of ruff's size rules.

The scan reads every ``.py`` file under ``src/greenrobin_stocks/_sessions/``. The planted
cases run the same scan over a temporary copy, so they show it flags each rule's ``noqa``.
"""

import re
import shutil
from pathlib import Path

import pytest

from greenrobin_stocks import _sessions

pytestmark = pytest.mark.unit

SESSIONS_DIR = Path(_sessions.__file__).parent
SIZE_RULES = ("PLR0911", "PLR0912", "PLR0913", "PLR0915")
SIZE_RULE_NOQA = re.compile(rf"noqa:.*\b({'|'.join(SIZE_RULES)})\b", re.IGNORECASE)


def size_rule_noqa_lines(directory: Path) -> list[str]:
    """Return ``path:line`` for each line under ``directory`` whose noqa names a size rule."""
    modules = sorted(directory.rglob("*.py"))
    assert modules, f"no .py file under {directory}"
    return [
        f"{path}:{number}"
        for path in modules
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1)
        if SIZE_RULE_NOQA.search(line)
    ]


@pytest.fixture
def sessions_copy(tmp_path: Path) -> Path:
    copy = tmp_path / "_sessions"
    shutil.copytree(SESSIONS_DIR, copy, ignore=shutil.ignore_patterns("__pycache__"))
    return copy


def test_no_file_of_the_sessions_slot_silences_a_size_rule() -> None:
    assert size_rule_noqa_lines(SESSIONS_DIR) == []


@pytest.mark.parametrize("rule", SIZE_RULES)
def test_the_scan_flags_a_planted_noqa_for_each_size_rule(sessions_copy: Path, rule: str) -> None:
    login = sessions_copy / "login.py"
    clean_lines = len(login.read_text(encoding="utf-8").splitlines())
    with login.open("a", encoding="utf-8") as file:
        file.write(f"def planted(a, b, c, d, e, f):  # noqa: E501, {rule}\n    pass\n")

    assert size_rule_noqa_lines(sessions_copy) == [f"{login}:{clean_lines + 1}"]


def test_the_scan_ignores_a_noqa_naming_another_rule(sessions_copy: Path) -> None:
    with (sessions_copy / "login.py").open("a", encoding="utf-8") as file:
        file.write("x = 1  # noqa: PLR2004, E501\n")

    assert size_rule_noqa_lines(sessions_copy) == []


def test_the_scan_refuses_a_directory_with_no_python_file(tmp_path: Path) -> None:
    with pytest.raises(AssertionError, match=r"no \.py file under"):
        size_rule_noqa_lines(tmp_path)
