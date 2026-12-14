"""The four cancel-alls' stop note and other-account refusal have one definition (A-1)."""

import ast
from pathlib import Path

import pytest

import greenrobin_stocks

pytestmark = pytest.mark.unit

PACKAGE = Path(greenrobin_stocks.__file__).parent


def _definitions(name: str) -> list[str]:
    return sorted(
        path.relative_to(PACKAGE).as_posix()
        for path in sorted(PACKAGE.rglob("*.py"))
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8")))
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef) and node.name == name
    )


def test_the_stop_note_is_defined_once_in_the_shared_run():
    assert _definitions("_stopped_note") == ["_orders/cancel_all.py"]


def test_no_area_keeps_its_own_other_account_refusal():
    assert _definitions("_refuse_other_accounts") == []
