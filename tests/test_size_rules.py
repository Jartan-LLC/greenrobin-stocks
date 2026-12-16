"""No module of the scanned families silences one of ruff's size rules.

The scan reads every ``.py`` file of each family in ``FAMILIES`` under
``src/greenrobin_stocks/``, with the slot root's ``__init__.py`` above a family that is a
sub-package, and the ``per-file-ignores`` of ``pyproject.toml``. The planted cases run the same
scans over a temporary copy, so they show each flags what it looks for.
"""

import re
import shutil
import tomllib
from fnmatch import fnmatch
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[1]
PACKAGE = ROOT / "src" / "greenrobin_stocks"
FAMILIES = (
    "_sessions",
    "_option_orders/_cancels",
    "_option_orders/_history",
    "_stock_orders/_cancels",
    "_stock_orders/_history",
)
SIZE_RULES = ("PLR0911", "PLR0912", "PLR0913", "PLR0915", "C901")
SIZE_RULE_NOQA = re.compile(rf"noqa:.*\b({'|'.join(SIZE_RULES)})\b", re.IGNORECASE)


def family_modules(package: Path, family: str) -> list[Path]:
    """Return the ``.py`` files under ``package / family``, after its slot root's ``__init__.py``.

    A family directly under ``package`` is a whole slot and has no slot root above it.
    """
    directory = package / family
    modules = sorted(directory.rglob("*.py"))
    assert modules, f"no .py file under {directory}"
    if directory.parent == package:
        return modules
    return [directory.parent / "__init__.py", *modules]


def scanned_modules(package: Path) -> list[Path]:
    """Return the union of every family's modules under ``package``."""
    return sorted({path for family in FAMILIES for path in family_modules(package, family)})


def size_rule_noqa_lines(modules: list[Path]) -> list[str]:
    """Return ``path:line`` for each line of ``modules`` whose noqa names a size rule."""
    return [
        f"{path}:{number}"
        for path in modules
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1)
        if SIZE_RULE_NOQA.search(line)
    ]


def size_rule_ignores(pyproject: Path) -> list[str]:
    """Return each ``per-file-ignores`` pattern that matches a scanned file and a size rule.

    A rule matches a size rule it names or is a prefix of (``PLR``, ``C9``), or ``ALL``. A
    pattern matches a file by its path from the repository root or by its name, as ruff
    matches either.
    """
    lint = tomllib.loads(pyproject.read_text(encoding="utf-8"))["tool"]["ruff"]["lint"]
    files = [path.relative_to(ROOT).as_posix() for path in scanned_modules(PACKAGE)]
    return [
        pattern
        for pattern, rules in lint.get("per-file-ignores", {}).items()
        if any(rule == "ALL" or size.startswith(rule) for rule in rules for size in SIZE_RULES)
        and any(fnmatch(file, pattern) or fnmatch(Path(file).name, pattern) for file in files)
    ]


def plant(module: Path, rule: str) -> str:
    """Append a function whose noqa names ``rule`` to ``module``; return its ``path:line``."""
    clean_lines = len(module.read_text(encoding="utf-8").splitlines())
    with module.open("a", encoding="utf-8") as file:
        file.write(f"def planted(a, b, c, d, e, f):  # noqa: E501, {rule}\n    pass\n")
    return f"{module}:{clean_lines + 1}"


@pytest.fixture
def package_copy(tmp_path: Path) -> Path:
    """A copy of each family, and of the slot root above a sub-package family."""
    copy = tmp_path / "greenrobin_stocks"
    for family in FAMILIES:
        source = PACKAGE / family
        shutil.copytree(source, copy / family, ignore=shutil.ignore_patterns("__pycache__"))
        if source.parent != PACKAGE:
            shutil.copy2(source.parent / "__init__.py", (copy / family).parent / "__init__.py")
    return copy


def test_no_scanned_module_silences_a_size_rule() -> None:
    assert size_rule_noqa_lines(scanned_modules(PACKAGE)) == []
    assert size_rule_ignores(ROOT / "pyproject.toml") == []


@pytest.mark.parametrize(
    ("pattern", "rule"),
    [
        ("src/greenrobin_stocks/_sessions/*", "PLR0913"),
        ("src/**", "PLR"),
        ("login.py", "ALL"),
        ("src/greenrobin_stocks/_stock_orders/_cancels/*.py", "C901"),
        ("src/greenrobin_stocks/_option_orders/__init__.py", "C9"),
    ],
)
def test_the_scan_flags_a_planted_per_file_ignore_of_a_size_rule(
    tmp_path: Path, pattern: str, rule: str
) -> None:
    pyproject = tmp_path / "pyproject.toml"
    pyproject.write_text(
        (ROOT / "pyproject.toml")
        .read_text(encoding="utf-8")
        .replace(
            "[tool.ruff.lint.per-file-ignores]\n",
            f'[tool.ruff.lint.per-file-ignores]\n"{pattern}" = ["{rule}"]\n',
        ),
        encoding="utf-8",
    )

    assert size_rule_ignores(pyproject) == [pattern]


@pytest.mark.parametrize(
    "module",
    [
        "_sessions/login.py",
        "_option_orders/__init__.py",
        "_option_orders/_cancels/__init__.py",
        "_option_orders/_history/__init__.py",
        "_stock_orders/__init__.py",
        "_stock_orders/_cancels/__init__.py",
        "_stock_orders/_history/__init__.py",
    ],
)
def test_the_scan_flags_a_planted_noqa_in_each_family_and_slot_root(
    package_copy: Path, module: str
) -> None:
    planted = plant(package_copy / module, "C901")

    assert size_rule_noqa_lines(scanned_modules(package_copy)) == [planted]


@pytest.mark.parametrize("rule", SIZE_RULES)
def test_the_scan_flags_a_planted_noqa_for_each_size_rule(package_copy: Path, rule: str) -> None:
    planted = plant(package_copy / "_sessions" / "login.py", rule)

    assert size_rule_noqa_lines(scanned_modules(package_copy)) == [planted]


def test_the_scan_ignores_a_noqa_naming_another_rule(package_copy: Path) -> None:
    with (package_copy / "_sessions" / "login.py").open("a", encoding="utf-8") as file:
        file.write("x = 1  # noqa: PLR2004, E501\n")

    assert size_rule_noqa_lines(scanned_modules(package_copy)) == []


def test_the_scan_refuses_a_family_with_no_python_file(tmp_path: Path) -> None:
    (tmp_path / "_empty").mkdir()

    with pytest.raises(AssertionError, match=r"no \.py file under"):
        family_modules(tmp_path, "_empty")
