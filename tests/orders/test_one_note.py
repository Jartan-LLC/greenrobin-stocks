"""Every cancel-all's stop note and other-account refusal have one definition."""

import ast
from pathlib import Path

import pytest

import greenrobin_stocks

pytestmark = pytest.mark.unit

PACKAGE = Path(greenrobin_stocks.__file__).parent
SHARED_RUN = "greenrobin_stocks._orders.cancel_all"


def _trees() -> dict[str, ast.Module]:
    return {
        path.relative_to(PACKAGE).as_posix(): ast.parse(path.read_text(encoding="utf-8"))
        for path in sorted(PACKAGE.rglob("*.py"))
    }


def _definitions(name: str) -> list[str]:
    return sorted(
        module
        for module, tree in _trees().items()
        for node in ast.walk(tree)
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef) and node.name == name
    )


def _imports_the_shared_run(tree: ast.Module) -> bool:
    return any(
        isinstance(node, ast.ImportFrom)
        and (
            node.module == SHARED_RUN
            or (
                node.module == "greenrobin_stocks._orders"
                and any(alias.name == "cancel_all" for alias in node.names)
            )
        )
        for node in ast.walk(tree)
    )


def _names_used(tree: ast.Module) -> set[str]:
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Name):
            names.add(node.id)
        elif isinstance(node, ast.Attribute):
            names.add(node.attr)
        elif isinstance(node, ast.Import | ast.ImportFrom):
            names.update(alias.name for alias in node.names)
    return names


def test_the_stop_note_is_defined_once_in_the_shared_run():
    assert _definitions("_stopped_note") == ["_orders/cancel_all.py"]


def test_only_the_shared_run_checks_an_open_orders_account():
    # GIVEN every module built on the shared cancel-all run
    trees = _trees()
    areas = [module for module, tree in trees.items() if _imports_the_shared_run(tree)]
    assert areas, "no module imports the shared cancel-all run"

    # THEN none of them checks an order's account with the library's rule itself
    checking = sorted(
        module
        for module in areas
        if any("account_of_read" in name for name in _names_used(trees[module]))
    )
    assert checking == []
