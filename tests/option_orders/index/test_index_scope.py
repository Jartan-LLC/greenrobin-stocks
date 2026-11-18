"""The index branch's shape: one routine body, two imports, no own name and no own log record.

The rule stays the generator function spreads froze, re-imported by ``_spreads``; its module
imports CAP-009's two index operations at module level and nothing interim; it defines no
3.4.16 inventory name (operator ruling R-35 item 3); and an index spread with a leg by id
emits no record from the option-order slot's loggers.
"""

import ast
import inspect
import logging
from pathlib import Path

import pytest

import greenrobin_stocks
from greenrobin_stocks import Client
from greenrobin_stocks._core.removed import REMOVED_NAMES
from greenrobin_stocks._option_orders import _spreads
from greenrobin_stocks._option_orders._spreads import underlying
from tests.conftest import HttpMock
from tests.option_orders.index.payloads import (
    SPX_CHAIN,
    SPXW_CALL,
    SPXW_CALL_2,
    SPXW_CHAIN,
    answer_by_id,
    answer_index,
    answer_placement,
    id_leg,
)

pytestmark = pytest.mark.unit

UNDERLYING_PY = Path(greenrobin_stocks.__file__).parent / "_option_orders/_spreads/underlying.py"
INTERIM = {"option_orders", "options", "profiles", "request", "globals"}


def module() -> ast.Module:
    return ast.parse(UNDERLYING_PY.read_text(encoding="utf-8"))


def test_the_rule_is_one_generator_function_re_imported_by_spreads():
    assert inspect.isgeneratorfunction(underlying.check_leg_underlyings)
    assert _spreads.check_leg_underlyings is underlying.check_leg_underlyings


def test_the_module_imports_the_two_index_operations_from_options_at_module_level():
    imported = {
        alias.name
        for node in module().body
        if isinstance(node, ast.ImportFrom) and node.module == "greenrobin_stocks._options"
        for alias in node.names
    }

    assert {"is_index_symbol", "index_chain_ids"} <= imported


def test_the_module_imports_no_logging_and_no_interim_module():
    modules = [
        name
        for node in ast.walk(module())
        for name in (
            [alias.name for alias in node.names]
            if isinstance(node, ast.Import)
            else [node.module or ""]
            if isinstance(node, ast.ImportFrom)
            else []
        )
    ]

    assert "logging" not in modules
    assert not [
        name
        for name in modules
        if name.startswith("greenrobin_stocks.") and name.split(".")[1] in INTERIM
    ]


def test_the_module_defines_no_3_4_16_inventory_name():
    defined: set[str] = set()
    for node in module().body:
        if isinstance(node, ast.FunctionDef | ast.ClassDef):
            defined.add(node.name)
        elif isinstance(node, ast.Assign):
            defined |= {target.id for target in node.targets if isinstance(target, ast.Name)}
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            defined.add(node.target.id)
        elif isinstance(node, ast.ImportFrom | ast.Import):
            defined |= {(alias.asname or alias.name).split(".")[0] for alias in node.names}

    assert "check_leg_underlyings" in defined
    assert defined & REMOVED_NAMES == set()


def test_an_index_spread_with_an_id_leg_logs_nothing_of_the_slot_s_own(
    client: Client, http: HttpMock, caplog: pytest.LogCaptureFixture
):
    answer_by_id(http, SPXW_CALL)
    answer_by_id(http, SPXW_CALL_2)
    answer_index(http, "SPX", [SPX_CHAIN, SPXW_CHAIN])
    answer_placement(http)
    caplog.set_level(logging.DEBUG)

    client.order_option_spread(
        "SPX", 2, "debit", "0.35", spread=[id_leg(SPXW_CALL), id_leg(SPXW_CALL_2, "sell")]
    )

    assert caplog.records
    assert [
        record.name
        for record in caplog.records
        if record.name.startswith("greenrobin_stocks._option_orders")
    ] == []
