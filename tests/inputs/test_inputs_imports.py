"""The caller-input package sits outside the response models and imports no slot.

``greenrobin_stocks._inputs`` holds the rules for the numbers, dates, times, texts, flags and paths
a caller passes.
Every slot and ``_models`` import it, so it imports nothing else of the package, which keeps
any of them free to import it without a cycle.
"""

import ast
import importlib.util
from pathlib import Path

import pytest

import greenrobin_stocks._inputs as inputs

pytestmark = pytest.mark.unit

PACKAGE = "greenrobin_stocks"
INPUTS = "greenrobin_stocks._inputs"
INPUTS_DIR = Path(inputs.__file__).parent


def imported_modules(path: Path) -> list[str]:
    """Every module an ``import`` or absolute ``from`` statement in ``path`` names."""
    names: list[str] = []
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            names.extend(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            assert node.level == 0, f"{path.name} uses a relative import"
            assert node.module is not None
            names.append(node.module)
    return names


def test_the_package_holds_the_input_modules() -> None:
    assert sorted(path.name for path in INPUTS_DIR.glob("*.py")) == [
        "__init__.py",
        "flag_input.py",
        "numeric_input.py",
        "path_input.py",
        "text_input.py",
        "time_input.py",
    ]


def test_no_module_of_the_package_imports_another_package_of_the_library() -> None:
    outside = {
        (path.name, name)
        for path in INPUTS_DIR.glob("*.py")
        for name in imported_modules(path)
        if (name == PACKAGE or name.startswith(f"{PACKAGE}."))
        and name != INPUTS
        and not name.startswith(f"{INPUTS}.")
    }
    assert outside == set()


@pytest.mark.parametrize("module", ["numeric_input", "time_input"])
def test_the_models_package_no_longer_holds_the_module(module: str) -> None:
    assert importlib.util.find_spec(f"greenrobin_stocks._models.{module}") is None
    assert importlib.util.find_spec(f"{INPUTS}.{module}") is not None
