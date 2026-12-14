"""No module under ``tests/`` imports a ``test_*`` module.

A helper another module needs lives in a non-test support module in its directory, so pytest
collects each test module once and a test module can be read or moved on its own.
"""

import ast
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

TESTS = Path(__file__).parent


def imports_of_test_modules(tree: Path) -> list[str]:
    """Each import under ``tree`` whose target is a ``test_*`` module file, as ``path:line``.

    The three forms count: ``import tests.….test_x``, ``from tests.….test_x import …`` and
    ``from tests.… import test_x``. ``tree`` is the ``tests`` package; a dotted name resolves
    against its parent directory.
    """

    def is_test_module(dotted: str) -> bool:
        path = tree.parent.joinpath(*dotted.split("."))
        return path.name.startswith("test_") and path.with_suffix(".py").is_file()

    found: list[str] = []
    for path in sorted(tree.rglob("*.py")):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"), str(path))):
            if isinstance(node, ast.Import):
                targets = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom) and node.module:
                targets = [node.module, *(f"{node.module}.{alias.name}" for alias in node.names)]
            else:
                continue
            if any(is_test_module(target) for target in targets):
                found.append(f"{path.relative_to(tree.parent).as_posix()}:{node.lineno}")
    return found


def test_no_module_under_tests_imports_a_test_module():
    assert imports_of_test_modules(TESTS) == []


def test_each_import_form_of_a_test_module_is_found(tmp_path: Path):
    # GIVEN a package holding a test module and a support module, and importers of each
    tree = tmp_path / "tests"
    (tree / "area").mkdir(parents=True)
    for name in ("__init__.py", "area/__init__.py", "area/support.py", "area/test_x.py"):
        (tree / name).write_text("VALUE = 1\n")
    (tree / "area" / "test_importers.py").write_text(
        "import tests.area.test_x\n"
        "from tests.area.test_x import VALUE\n"
        "from tests.area import test_x\n"
        "import tests.area.support\n"
        "from tests.area.support import VALUE as SUPPORTED\n"
        "from tests.area import support\n"
    )

    # WHEN the tree is walked
    found = imports_of_test_modules(tree)

    # THEN each test-module import form is found, and no support-module import
    assert found == [
        "tests/area/test_importers.py:1",
        "tests/area/test_importers.py:2",
        "tests/area/test_importers.py:3",
    ]
