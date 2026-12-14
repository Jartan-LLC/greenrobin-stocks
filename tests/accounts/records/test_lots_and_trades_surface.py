"""The trading records' surface: exports, imports, signatures, docs and login guard.

The day-trade, margin-call and tax-lot reads complete the records' methods. Each test
asserts these methods and their classes, or the records' exports by a subset check, so
other code can add its own beside them.
"""

import inspect
import typing
from collections.abc import Sequence
from pathlib import Path

import pytest

import greenrobin_stocks
from greenrobin_stocks import (
    AsyncClient,
    Client,
    ClosedTaxLot,
    DayTradeHistory,
    LoginRequiredError,
    MarginCall,
    SelectedTaxLot,
    TaxLot,
)
from greenrobin_stocks._accounts import _records
from greenrobin_stocks._accounts._records.urls import OrderLotKind
from tests.accounts.records.test_records_surface import COLLECTION_TEXTS, SPHINX, in_order, joined
from tests.client.test_core_imports import imported, within
from tests.client.test_seam import is_slot_import_forbidden
from tests.conftest import HttpMock
from tests.convention import assert_follows_convention
from tests.docstring_raises import raised

pytestmark = pytest.mark.unit

RECORDS_DIR = Path(_records.__file__).parent
# The whole sub-package's exports, in order.
EXPECTED_EXPORTS = [
    "UserProfile",
    "UserProfileOrigin",
    "BasicProfile",
    "InvestmentProfile",
    "SecurityProfile",
    "StockPosition",
    "Dividend",
    "DividendSummary",
    "DayTradeHistory",
    "DayTrade",
    "MarginCall",
    "AccountSummary",
    "TaxLot",
    "SelectedTaxLot",
    "ClosedTaxLot",
]
EXPORTS = ["DayTradeHistory", "DayTrade", "MarginCall", "TaxLot", "SelectedTaxLot", "ClosedTaxLot"]
# The modules allowed to import the stock lookups.
LOOKUP_READERS = {"day_trades.py", "margin_calls.py", "tax_lots.py"}
FORBIDDEN_PACKAGES = (
    "greenrobin_stocks._accounts._holdings",
    "greenrobin_stocks._accounts._history",
)
MARKET_DATA = "greenrobin_stocks._market_data"
ORDER_LOT_READS = ("get_selected_tax_lots", "get_closed_tax_lots")
METHODS = ("get_day_trades", "get_margin_calls", "get_tax_lots", *ORDER_LOT_READS)
GUARDED_ARGS: dict[str, tuple[object, ...]] = {
    "get_tax_lots": ("ABCD",),
    "get_selected_tax_lots": ("order",),
    "get_closed_tax_lots": ("order",),
}
RETURNS = {
    "get_day_trades": DayTradeHistory,
    "get_margin_calls": list[MarginCall],
    "get_tax_lots": list[TaxLot],
    "get_selected_tax_lots": list[SelectedTaxLot],
    "get_closed_tax_lots": list[ClosedTaxLot],
}

# The exports


def test_the_sub_package_exports_its_classes_in_order():
    assert in_order(_records.__all__, EXPECTED_EXPORTS)
    for name in EXPORTS:
        assert isinstance(getattr(_records, name), type), name


def test_the_classes_are_exported_from_the_package_in_order():
    assert in_order(greenrobin_stocks.__all__, EXPECTED_EXPORTS)
    for name in EXPORTS:
        assert getattr(greenrobin_stocks, name) is getattr(_records, name), name


# Imports: the stock lookups only in the modules allowed them


@pytest.mark.parametrize("path", sorted(RECORDS_DIR.rglob("*.py")), ids=lambda p: p.name)
def test_no_module_imports_what_records_must_not(path: Path):
    names = list(imported(path))

    assert [name for name in names if is_slot_import_forbidden(name)] == []
    assert "greenrobin_stocks._accounts" not in names
    for package in FORBIDDEN_PACKAGES:
        assert not [name for name in names if within(name, package)], package
    if path.name not in LOOKUP_READERS:
        assert not [name for name in names if within(name, MARKET_DATA)]


def test_the_lookups_are_read_through_the_slot_package():
    for name in ("margin_calls.py", "tax_lots.py"):
        assert MARKET_DATA in imported(RECORDS_DIR / name), name


# Convention and signatures


@pytest.mark.parametrize("cls", [Client, AsyncClient])
@pytest.mark.parametrize("name", METHODS)
def test_each_method_follows_the_convention(cls: type, name: str):
    assert_follows_convention(getattr(cls, name))


@pytest.mark.parametrize("name", METHODS)
def test_each_method_has_one_signature_on_both_clients(name: str):
    sync, coroutine = getattr(Client, name), getattr(AsyncClient, name)

    assert inspect.signature(sync) == inspect.signature(coroutine)
    assert not inspect.iscoroutinefunction(sync)
    assert inspect.iscoroutinefunction(coroutine)
    assert "info" not in inspect.signature(sync).parameters


def keyword_only_none(parameter: inspect.Parameter) -> bool:
    return parameter.kind is inspect.Parameter.KEYWORD_ONLY and parameter.default is None


def positional_required(parameter: inspect.Parameter) -> bool:
    return (
        parameter.kind is inspect.Parameter.POSITIONAL_OR_KEYWORD
        and parameter.default is inspect.Parameter.empty
    )


def parameters(name: str) -> dict[str, inspect.Parameter]:
    return dict(inspect.signature(getattr(Client, name)).parameters)


def test_day_trades_take_the_account_number_keyword_only():
    found = parameters("get_day_trades")

    assert list(found) == ["self", "account_number"]
    assert keyword_only_none(found["account_number"])


def test_margin_calls_take_the_symbol_keyword_only():
    found = parameters("get_margin_calls")

    assert list(found) == ["self", "symbol"]
    assert keyword_only_none(found["symbol"])


@pytest.mark.parametrize(
    ("name", "subject"),
    [
        ("get_tax_lots", "symbol"),
        ("get_selected_tax_lots", "order_id"),
        ("get_closed_tax_lots", "order_id"),
    ],
)
def test_the_tax_lot_reads_take_their_subject_by_position(name: str, subject: str):
    found = parameters(name)

    assert list(found) == ["self", subject, "account_number"]
    assert positional_required(found[subject])
    assert keyword_only_none(found["account_number"])


def test_the_open_lots_take_a_number_or_a_sequence_of_them():
    annotation = parameters("get_tax_lots")["account_number"].annotation

    assert annotation == str | Sequence[str] | None


@pytest.mark.parametrize("name", ORDER_LOT_READS)
def test_the_order_lot_reads_take_one_number(name: str):
    assert parameters(name)["account_number"].annotation == str | None


def test_the_order_lot_read_takes_the_kind_with_one_overload_per_kind():
    read = _records.tax_lots.read_order_lots
    parameters = list(inspect.signature(read).parameters.values())

    assert [parameter.name for parameter in parameters] == [
        "state",
        "order_id",
        "account_number",
        "kind",
    ]
    assert parameters[3].annotation == OrderLotKind
    overloads = {
        typing.get_args(inspect.signature(overload).parameters["kind"].annotation): typing.get_args(
            inspect.signature(overload).return_annotation
        )[-1]
        for overload in typing.get_overloads(read)
    }
    assert overloads == {("selected",): list[SelectedTaxLot], ("closed",): list[ClosedTaxLot]}


@pytest.mark.parametrize("cls", [Client, AsyncClient])
def test_the_open_lots_state_the_collection_reads_texts(cls: type[Client | AsyncClient]):
    doc = joined(inspect.getdoc(cls.get_tax_lots) or "")

    for text in COLLECTION_TEXTS:
        assert text in doc, text
    assert (
        "Read one stock's open tax lots in the default account, or the account or accounts given"
        in doc
    )
    assert "in the order of the accounts given, each account's records in Robinhood's order" in doc
    assert "or a lot is of an account not asked for, or names none." in doc
    assert "``symbol`` is empty after trimming or holds a comma" in doc


@pytest.mark.parametrize("cls", [Client, AsyncClient])
def test_the_margin_calls_name_the_lookups_cases_and_no_account(
    cls: type[Client | AsyncClient],
):
    doc = joined(inspect.getdoc(cls.get_margin_calls) or "")

    assert "It covers every account." not in doc
    assert "IncompleteResponseError: The symbol's instrument has no id." in doc
    assert "ValueError: ``symbol`` is empty after trimming or holds a comma." in doc
    assert (
        "or the instrument lookup's answer has no ``results`` list, more than one instrument, or "
        "a result that isn't an object." in doc
    )


@pytest.mark.parametrize("name", METHODS)
def test_the_return_annotation(name: str):
    assert inspect.signature(getattr(Client, name)).return_annotation == RETURNS[name]


# The Raises sections

READ = {
    "LoginRequiredError",
    "RequestFailedError",
    "UnreadableFieldError",
    "TypeError",
    "ValueError",
    "UnexpectedResponseError",
}
RAISES: dict[str, set[str]] = {
    "get_day_trades": {*READ, "DefaultAccountError"},
    "get_margin_calls": {*READ, "UnknownSymbolError", "IncompleteResponseError"},
    "get_tax_lots": {
        *READ,
        "DefaultAccountError",
        "UnknownSymbolError",
        "IncompleteResponseError",
    },
    **{name: {*READ, "DefaultAccountError", "RequestRefusedError"} for name in ORDER_LOT_READS},
}


@pytest.mark.parametrize("cls", [Client, AsyncClient])
@pytest.mark.parametrize("name", METHODS)
def test_each_docstring_names_the_exceptions_it_raises(cls: type, name: str):
    assert {exception.__name__ for exception in raised(getattr(cls, name))} == RAISES[name]


# A logged-out client sends nothing


@pytest.mark.parametrize("name", METHODS)
def test_a_logged_out_client_raises_and_sends_nothing(
    logged_out_client: Client, http: HttpMock, name: str
):
    with pytest.raises(LoginRequiredError):
        getattr(logged_out_client, name)(*GUARDED_ARGS.get(name, ()))

    assert http.calls == []


# The reference page


@SPHINX
def test_the_page_documents_the_models(reference_page: dict[str, str]):
    for name in EXPORTS:
        assert f"greenrobin_stocks.{name}" in reference_page, name
