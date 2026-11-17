"""The trading records' surface: exports, imports, signatures, docs and login guard.

The day-trade, margin-call and tax-lot reads complete the records' fifteen methods. Each
test asserts these five methods and six classes, or the records' exports by a subset check,
so a later scope can add its own beside them.
"""

import inspect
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
from tests.accounts.records.test_records_surface import SPHINX, in_order, method_text
from tests.client.test_core_imports import imported, within
from tests.client.test_reference_page import build_page, sections, words
from tests.client.test_seam import is_slot_import_forbidden
from tests.conftest import HttpMock
from tests.convention import assert_follows_convention

pytestmark = pytest.mark.unit

RECORDS_DIR = Path(_records.__file__).parent
# The CONTRACT's export order for the whole sub-package.
CONTRACT_EXPORTS = [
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
# The modules that read symbols through the stock lookups.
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

DEFAULT_RULE = (
    "With no account_number, the call reads the account Robinhood marks as the default, "
    "wherever it is listed, and raises DefaultAccountError when none or several are marked. "
    "With one, it reads that account."
)
MARGIN_RULES = [
    "It covers every account.",
    "the call raises UnknownSymbolError for an unknown symbol",
]
PRICE_RULE = (
    "It sends the stock's latest price, which Robinhood requires: written with 2 decimal "
    "places at or above $1 and 4 below, rounded half up."
)
SETTLEMENT_RULE = "The closed lots are empty until the order settles."


# The exports


def test_the_sub_package_exports_the_contracts_fifteen_in_order():
    assert in_order(_records.__all__, CONTRACT_EXPORTS)
    for name in EXPORTS:
        assert isinstance(getattr(_records, name), type), name


def test_the_classes_are_exported_from_the_package_in_the_contracts_order():
    assert in_order(greenrobin_stocks.__all__, CONTRACT_EXPORTS)
    for name in EXPORTS:
        assert getattr(greenrobin_stocks, name) is getattr(_records, name), name


# Imports: the stock lookups only where symbols are read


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


# Convention and signatures (AC-004-6, AC-006-7)


@pytest.mark.parametrize("cls", [Client, AsyncClient])
@pytest.mark.parametrize("name", METHODS)
def test_each_method_follows_the_convention(cls: type, name: str):
    assert_follows_convention(getattr(cls, name))


@pytest.mark.parametrize("name", METHODS)
def test_each_method_has_one_signature_and_one_docstring_on_both_clients(name: str):
    sync, coroutine = getattr(Client, name), getattr(AsyncClient, name)

    assert inspect.signature(sync) == inspect.signature(coroutine)
    assert not inspect.iscoroutinefunction(sync)
    assert inspect.iscoroutinefunction(coroutine)
    assert sync.__doc__
    assert sync.__doc__ == coroutine.__doc__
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


@pytest.mark.parametrize("name", METHODS)
def test_the_return_annotation(name: str):
    assert inspect.signature(getattr(Client, name)).return_annotation == RETURNS[name]


# RD-2: a logged-out client sends nothing


@pytest.mark.parametrize("name", METHODS)
def test_a_logged_out_client_raises_and_sends_nothing(
    logged_out_client: Client, http: HttpMock, name: str
):
    with pytest.raises(LoginRequiredError):
        getattr(logged_out_client, name)(*GUARDED_ARGS.get(name, ()))

    assert http.calls == []


# The docstrings and the reference page (AC-004-7, AC-006-8)


def rules() -> dict[str, list[str]]:
    """Each method's rule sentences, as the reference page must show them."""
    found = {name: [DEFAULT_RULE] for name in ("get_day_trades", "get_tax_lots", *ORDER_LOT_READS)}
    found["get_margin_calls"] = MARGIN_RULES
    found["get_tax_lots"].append(PRICE_RULE)
    for name in ORDER_LOT_READS:
        found[name].append(SETTLEMENT_RULE)
    return found


def test_the_rule_sentences_are_the_docstrings():
    for name, sentences in rules().items():
        doc = words(inspect.getdoc(getattr(Client, name)) or "").lower()
        for sentence in sentences:
            assert words(sentence).lower() in doc, (name, sentence)


@pytest.fixture(scope="module")
def page(tmp_path_factory: pytest.TempPathFactory) -> dict[str, str]:
    return sections(build_page(tmp_path_factory.mktemp("lots"), "greenrobin_stocks"))


@SPHINX
def test_the_page_documents_the_models(page: dict[str, str]):
    for name in EXPORTS:
        assert f"greenrobin_stocks.{name}" in page, name


@SPHINX
@pytest.mark.parametrize("client", ["Client", "AsyncClient"])
def test_the_page_states_each_methods_rules_under_both_clients(page: dict[str, str], client: str):
    section = page[f"greenrobin_stocks.{client}"]

    for name, sentences in rules().items():
        text = method_text(section, name).lower()
        for sentence in sentences:
            assert words(sentence).lower() in text, (name, sentence)
