"""In-process checks of the accounts, stock-order and option-order case modules.

Each case runs on an autospec stand-in for ``Client``, which records its calls and checks
their arguments against the real signatures, so nothing is sent and nothing is logged in.
The checks name only these three modules' cases and entries.
"""

from types import ModuleType
from typing import Any
from unittest.mock import call, create_autospec

import pytest

from greenrobin_stocks import Client, Dividend, OptionOrder, StockOrder, StockPosition
from greenrobin_stocks._models.model import build
from tests.integration.cases import accounts, option_orders, stock_orders
from tests.integration.registry import CaseContext, Kind, NeverCall, ReadCase, Registry

pytestmark = pytest.mark.unit

_MODULES = (accounts, stock_orders, option_orders)

_OWN_CASES = [(module, case) for module in _MODULES for case in module.CASES]
_OWN_ENTRIES = [(module, entry) for module in _MODULES for entry in module.NEVER_CALL]

_ORDER_A = "0a1b2c3d-0000-4000-8000-00000000000a"
_ORDER_B = "0a1b2c3d-0000-4000-8000-00000000000b"
_INSTRUMENT_A = "https://api.robinhood.com/instruments/aaaa0000-0000-4000-8000-000000000001/"
_INSTRUMENT_B = "https://api.robinhood.com/instruments/bbbb0000-0000-4000-8000-000000000002/"

# Two items each, so a case that took any item but the first would fail.
_POSITIONS = [build(StockPosition, {"symbol": "ZZQA"}), build(StockPosition, {"symbol": "ZZQB"})]
_DIVIDENDS = [
    build(Dividend, {"instrument": _INSTRUMENT_A}),
    build(Dividend, {"instrument": _INSTRUMENT_B}),
]
_STOCK_ORDERS = [build(StockOrder, {"id": _ORDER_A}), build(StockOrder, {"id": _ORDER_B})]
_OPTION_ORDERS = [build(OptionOrder, {"id": _ORDER_A}), build(OptionOrder, {"id": _ORDER_B})]

# method -> (its source, the source's value, the one call the case must make)
_SOURCED: dict[str, tuple[str, list[Any], Any]] = {
    "get_tax_lots": ("get_open_stock_positions", _POSITIONS, call.get_tax_lots("ZZQA")),
    "get_dividends_by_instrument": (
        "get_dividends",
        _DIVIDENDS,
        call.get_dividends_by_instrument(_INSTRUMENT_A, _DIVIDENDS),
    ),
    "get_closed_tax_lots": ("find_stock_orders", _STOCK_ORDERS, call.get_closed_tax_lots(_ORDER_A)),
    "get_selected_tax_lots": (
        "find_stock_orders",
        _STOCK_ORDERS,
        call.get_selected_tax_lots(_ORDER_A),
    ),
    "get_stock_order_info": (
        "get_all_stock_orders",
        _STOCK_ORDERS,
        call.get_stock_order_info(_ORDER_A),
    ),
    "get_option_order_info": (
        "get_all_option_orders",
        _OPTION_ORDERS,
        call.get_option_order_info(_ORDER_A),
    ),
}

# The unsourced cases whose call passes arguments; every other one passes none.
_ARGUMENTS: dict[str, Any] = {
    "find_stock_orders": call.find_stock_orders(side="sell", state="filled"),
}

# The one source that crosses modules: the tax-lot reads of a filled sell order.
_CROSS_MODULE = {
    ("get_closed_tax_lots", "find_stock_orders"),
    ("get_selected_tax_lots", "find_stock_orders"),
}

_MONEY = {"deposit_funds_to_robinhood_account", "withdraw_funds_to_bank_account"}
_ACCOUNT_EDITS = {
    "unlink_bank_account",
    "create_watchlist",
    "rename_watchlist",
    "delete_watchlist",
    "post_symbols_to_watchlist",
    "delete_symbols_from_watchlist",
}
_SESSION = {"login", "login_with_tokens", "logout", "refresh_token", "close"}


def _kind_by_name(method: str) -> Kind | None:
    """The kind ``method``'s name gives it, or ``None`` for a read."""
    if method == "order" or method.startswith(("order_", "cancel_")):
        return Kind.ORDER
    if method in _MONEY:
        return Kind.MONEY
    if method in _ACCOUNT_EDITS:
        return Kind.ACCOUNT_EDIT
    if method in _SESSION:
        return Kind.SESSION
    return None


def _ids(
    pairs: list[tuple[ModuleType, ReadCase]] | list[tuple[ModuleType, NeverCall]],
) -> list[str]:
    return [item.method for _, item in pairs]


def _run(case: ReadCase, source_value: object, tmp_path: Any) -> tuple[Any, object]:
    client = create_autospec(Client, instance=True)
    value = case.call(CaseContext(client, source_value, tmp_path))
    return client, value


@pytest.mark.parametrize(("module", "case"), _OWN_CASES, ids=_ids(_OWN_CASES))
def test_each_case_calls_exactly_its_method_once(
    module: ModuleType, case: ReadCase, tmp_path: Any
) -> None:
    # GIVEN the case's source value, when the table gives it one
    sourced = _SOURCED.get(case.method)
    source_value = sourced[1] if sourced else None

    # WHEN the case runs on the stand-in
    client, value = _run(case, source_value, tmp_path)

    # THEN it called its own method once, with the table's arguments, and returns its value
    if sourced:
        assert case.source == sourced[0]
        expected = sourced[2]
    else:
        assert case.source is None
        expected = _ARGUMENTS.get(case.method, getattr(call, case.method)())
    assert client.method_calls == [expected]
    assert value is getattr(client, case.method).return_value


@pytest.mark.parametrize("method", sorted(_SOURCED))
def test_each_sourced_case_is_declared_with_its_source(method: str) -> None:
    # GIVEN the three modules' cases
    cases = {case.method: case for _, case in _OWN_CASES}

    # THEN the table's sourced read is a case taking its input from the table's source
    assert cases[method].source == _SOURCED[method][0]


@pytest.mark.parametrize("method", sorted(_SOURCED))
@pytest.mark.parametrize(
    "source_value", [[object()], {"id": _ORDER_A}], ids=["other-model", "not-a-list"]
)
def test_a_sourced_case_refuses_a_source_of_another_shape(
    method: str, source_value: object, tmp_path: Any
) -> None:
    # GIVEN a sourced case and a source value that isn't a list of its model
    case = next(case for _, case in _OWN_CASES if case.method == method)
    client = create_autospec(Client, instance=True)

    # WHEN it runs, THEN it raises TypeError before calling anything
    with pytest.raises(TypeError, match="the source holds no"):
        case.call(CaseContext(client, source_value, tmp_path))
    assert client.method_calls == []


@pytest.mark.parametrize(("module", "case"), _OWN_CASES, ids=_ids(_OWN_CASES))
def test_each_case_names_a_public_client_read_and_a_source_in_reach(
    module: ModuleType, case: ReadCase
) -> None:
    # THEN the case is a ReadCase on a public Client method that reads
    assert isinstance(case, ReadCase)
    assert not case.method.startswith("_")
    assert callable(getattr(Client, case.method, None))
    assert _kind_by_name(case.method) is None

    # AND its source is a case of its own module, or the documented cross-module pair
    if case.source is not None:
        own = {c.method for c in module.CASES}
        crossing = (case.method, case.source) in _CROSS_MODULE
        assert case.source in own or (
            crossing and case.source in {c.method for c in stock_orders.CASES}
        )


@pytest.mark.parametrize(("module", "entry"), _OWN_ENTRIES, ids=_ids(_OWN_ENTRIES))
def test_each_entry_names_a_public_client_method_with_the_kind_its_name_gives(
    module: ModuleType, entry: NeverCall
) -> None:
    # THEN the entry is a NeverCall on a public Client method of its name's kind
    assert isinstance(entry, NeverCall)
    assert not entry.method.startswith("_")
    assert callable(getattr(Client, entry.method, None))
    assert entry.kind is not None
    assert entry.kind == _kind_by_name(entry.method)


def test_the_three_modules_form_a_registry() -> None:
    # WHEN the three modules' declarations are built into one registry
    built = Registry(
        tuple(case for _, case in _OWN_CASES),
        tuple(entry for _, entry in _OWN_ENTRIES),
    )

    # THEN no method is declared twice and every source resolves inside them
    assert {c.method for c in built.cases} >= set(_SOURCED)
