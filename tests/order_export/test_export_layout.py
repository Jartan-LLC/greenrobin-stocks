"""The export's layout: one prologue, its names with their concern, its checks before its effects.

The routines open through one definition, so the input checks and the CSV's location keep one
order in every export: with a bad ``account_number`` and a folder that doesn't exist, the input
error is raised, not the missing folder's, and nothing is sent.
"""

import ast
from pathlib import Path
from typing import Any

import pytest

from greenrobin_stocks import Client, _order_export
from greenrobin_stocks._inputs import path_input
from greenrobin_stocks._order_export import routines, rows
from tests.conftest import HttpMock
from tests.order_export.support import answer_listing

pytestmark = pytest.mark.unit

PACKAGE = Path(_order_export.__file__).parent


def calls_of(source: Path, name: str) -> int:
    tree = ast.parse(source.read_text(), filename=str(source))
    return sum(
        1
        for node in ast.walk(tree)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == name
    )


def defines(source: Path, name: str) -> bool:
    tree = ast.parse(source.read_text(), filename=str(source))
    return any(
        isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef) and node.name == name
        for node in tree.body
    )


# One prologue: each opening step has one call site


@pytest.mark.parametrize("step", ["check_directory", "check_file_name", "csv_locator"])
def test_the_routines_open_through_one_prologue(step: str):
    assert calls_of(Path(routines.__file__), step) == 1


# The names sit with their concern


def test_the_cell_text_is_private_to_the_rows():
    assert "cell" not in vars(rows)
    assert callable(vars(rows)["_cell"])


def test_the_file_name_check_lives_with_the_other_input_checks():
    exporting = [source.name for source in sorted(PACKAGE.rglob("*.py"))]

    assert defines(Path(path_input.__file__), "check_file_name")
    assert {"files.py", "routines.py"} <= set(exporting)
    assert [name for name in exporting if defines(PACKAGE / name, "check_file_name")] == []


# The account check precedes the locate


ACCOUNT_EXPORTS = [
    pytest.param("export_completed_stock_orders", id="stock"),
    pytest.param("export_completed_option_orders", id="option"),
]


@pytest.mark.parametrize("method", ACCOUNT_EXPORTS)
def test_a_bad_account_number_is_refused_before_a_missing_folder(
    client: Client, http: HttpMock, tmp_path: Path, method: str
):
    answer_listing(http)
    missing: Any = tmp_path / "missing"

    with pytest.raises(TypeError, match=r"^account_number must be a string of ASCII letters"):
        getattr(client, method)(missing, account_number=5)

    assert http.calls == []
    assert not missing.exists()
