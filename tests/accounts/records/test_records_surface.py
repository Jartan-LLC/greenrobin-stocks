"""The records' surface: sub-package, exports, imports, signatures, docs and login guard.

Each test asserts this sub-package's own names only: a later scope adds its own beside them.
"""

import importlib.util
import inspect
import re
from decimal import Decimal
from pathlib import Path

import pytest

import greenrobin_stocks
import greenrobin_stocks._accounts as accounts_slot
from greenrobin_stocks import (
    AccountSummary,
    AsyncClient,
    Client,
    DividendSummary,
    LoginRequiredError,
)
from greenrobin_stocks._accounts import _records
from greenrobin_stocks._core import AsyncCore, SyncCore
from greenrobin_stocks._core import seam as core_seam
from tests.client.test_core_imports import imported, within
from tests.client.test_reference_page import build_page, sections, words
from tests.client.test_seam import is_slot_import_forbidden
from tests.conftest import HttpMock
from tests.convention import assert_follows_convention

pytestmark = pytest.mark.unit

RECORDS_DIR = Path(_records.__file__).parent
# The siblings _records doesn't read, and the market data only the trading-record modules
# call (test_lots_and_trades_surface.py checks those).
FORBIDDEN_PACKAGES = (
    "greenrobin_stocks._accounts._holdings",
    "greenrobin_stocks._accounts._history",
    "greenrobin_stocks._market_data",
)
LOOKUP_READERS = {"day_trades.py", "margin_calls.py", "tax_lots.py"}
METHOD = re.compile(r"^   (?:async )?(\w+)\(", re.MULTILINE)
EXPORTS = [
    "UserProfile",
    "UserProfileOrigin",
    "BasicProfile",
    "InvestmentProfile",
    "SecurityProfile",
    "StockPosition",
    "Dividend",
    "DividendSummary",
    "AccountSummary",
]
HOLDINGS_ROUTINES = (
    "read_open_positions",
    "read_dividends",
    "dividends_of_account",
    "summarize_dividends",
    "total_dividends",
)
PROFILES = (
    "load_user_profile",
    "load_basic_profile",
    "load_investment_profile",
    "load_security_profile",
)
ACCOUNT_READS = (
    "get_all_positions",
    "get_open_stock_positions",
    "get_dividends",
    "get_total_dividends",
)
METHODS = (*PROFILES, *ACCOUNT_READS, "get_dividends_by_instrument", "build_user_profile")
# Each method's call with its required arguments, for the login guard.
GUARDED_ARGS: dict[str, tuple[object, ...]] = {"get_dividends_by_instrument": ("x", [])}

ALL_ACCOUNTS_RULE = {
    "get_all_positions": (
        "With no account_number, it covers every account Robinhood returns positions for, "
        "and with one, that account only."
    ),
    "get_open_stock_positions": (
        "With no account_number, it covers every account Robinhood returns positions for, "
        "and with one, that account only."
    ),
    "get_dividends": (
        "With no account_number, it covers the dividends of every account Robinhood returns "
        "them for, and with one, that account only"
    ),
    "get_total_dividends": (
        "With no account_number, it covers the dividends of every account Robinhood returns "
        "them for, and with one, that account only."
    ),
}
COUNTED_RULE = "only paid and reinvested dividends count"
ROUNDING_RULE = "nothing is rounded"
NO_REQUEST_RULE = "It sends no request."
SUMMARY_FIGURES_RULE = (
    "dividend_rate and total_dividend are the rate and amount of the stock's first dividend "
    "in dividend_data, whatever its state."
)
DEFAULT_RULE = (
    "With no account_number, the call summarizes the account Robinhood marks as the default, "
    "wherever it is listed, and raises DefaultAccountError when none or several are marked. "
    "With one, it summarizes that account. Every figure belongs to that one account"
)


def in_order(names: list[str], wanted: list[str]) -> bool:
    """Whether every name of ``wanted`` is in ``names``, in ``wanted``'s order."""
    return [name for name in names if name in wanted] == wanted


# The sub-package's shape


def test_the_mixins_derive_from_the_core_bases_and_carry_the_ten_methods():
    assert issubclass(_records.SyncMethods, SyncCore)
    assert issubclass(_records.AsyncMethods, AsyncCore)
    assert set(METHODS) <= core_seam._members(_records.SyncMethods)
    assert set(METHODS) <= core_seam._members(_records.AsyncMethods)


def test_the_sub_package_has_no_hook_and_an_empty_docstring_section():
    assert not hasattr(_records, "construct")
    assert _records.CLIENT_DOC == ""
    assert _records.__doc__
    assert "CAP-007 Scope 2" in _records.__doc__


def test_the_sub_package_exports_its_classes_in_contract_order():
    assert in_order(_records.__all__, EXPORTS)
    for name in EXPORTS:
        assert isinstance(getattr(_records, name), type), name


@pytest.mark.parametrize("name", HOLDINGS_ROUTINES)
def test_each_holdings_routine_is_bound_here_and_exported_nowhere(name: str):
    routine = getattr(_records, name)

    assert callable(routine)
    assert routine.__module__.startswith("greenrobin_stocks._accounts._records.")
    for namespace in (_records, accounts_slot, greenrobin_stocks):
        assert name not in namespace.__all__


# The exports


def test_the_classes_are_exported_from_the_package_in_order_after_the_selection():
    names = greenrobin_stocks.__all__

    assert in_order(names, EXPORTS)
    assert names.index(EXPORTS[0]) > names.index("DefaultAccountError")
    for name in EXPORTS:
        assert getattr(greenrobin_stocks, name) is getattr(_records, name), name


# Imports: never the root, the clients, the slot root, a sibling but _selection, or interim code


def records_modules() -> list[Path]:
    return sorted(path for path in RECORDS_DIR.rglob("*.py") if path.name not in LOOKUP_READERS)


@pytest.mark.parametrize("path", records_modules(), ids=lambda p: p.name)
def test_no_module_imports_what_records_must_not(path: Path):
    names = list(imported(path))

    assert [name for name in names if is_slot_import_forbidden(name)] == []
    assert "greenrobin_stocks._accounts" not in names
    for package in FORBIDDEN_PACKAGES:
        assert not [name for name in names if within(name, package)], package


# Convention and signatures (AC-001-6, AC-002-6, AC-003-6, AC-005-5)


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


@pytest.mark.parametrize("name", PROFILES)
def test_the_profiles_take_no_argument(name: str):
    assert list(inspect.signature(getattr(Client, name)).parameters) == ["self"]


@pytest.mark.parametrize("name", [*ACCOUNT_READS, "build_user_profile"])
def test_the_account_number_is_keyword_only_and_defaults_to_none(name: str):
    parameters = inspect.signature(getattr(Client, name)).parameters

    assert list(parameters) == ["self", "account_number"]
    assert parameters["account_number"].kind is inspect.Parameter.KEYWORD_ONLY
    assert parameters["account_number"].default is None


def test_the_return_annotations():
    hints = {name: inspect.signature(getattr(Client, name)).return_annotation for name in METHODS}

    assert hints["get_total_dividends"] is Decimal
    assert hints["get_dividends_by_instrument"] == DividendSummary | None
    assert hints["build_user_profile"] is AccountSummary


def test_the_instrument_summary_takes_its_two_arguments_by_position():
    parameters = inspect.signature(Client.get_dividends_by_instrument).parameters

    assert list(parameters) == ["self", "instrument", "dividend_data"]
    for name in ("instrument", "dividend_data"):
        assert parameters[name].kind is inspect.Parameter.POSITIONAL_OR_KEYWORD
        assert parameters[name].default is inspect.Parameter.empty


# RD-2: a logged-out client sends nothing


@pytest.mark.parametrize("name", METHODS)
def test_a_logged_out_client_raises_and_sends_nothing(
    logged_out_client: Client, http: HttpMock, name: str
):
    with pytest.raises(LoginRequiredError):
        getattr(logged_out_client, name)(*GUARDED_ARGS.get(name, ()))

    assert http.calls == []


# The docstrings and the reference page (AC-001-7, AC-002-7, AC-003-7, AC-005-6)


def rules() -> dict[str, list[str]]:
    """Each method's rule sentences, as the reference page must show them."""
    dividend_rules = [COUNTED_RULE, ROUNDING_RULE]
    found = {name: [rule] for name, rule in ALL_ACCOUNTS_RULE.items()}
    for name in ("get_dividends", "get_total_dividends"):
        found[name] += dividend_rules
    found["get_dividends_by_instrument"] = [NO_REQUEST_RULE, SUMMARY_FIGURES_RULE, *dividend_rules]
    found["build_user_profile"] = [DEFAULT_RULE]
    return found


def test_the_rule_sentences_are_the_docstrings():
    for name, sentences in rules().items():
        doc = words(inspect.getdoc(getattr(Client, name)) or "").lower()
        for sentence in sentences:
            assert words(sentence).lower() in doc, (name, sentence)


@pytest.fixture(scope="module")
def page(tmp_path_factory: pytest.TempPathFactory) -> dict[str, str]:
    return sections(build_page(tmp_path_factory.mktemp("records"), "greenrobin_stocks"))


def method_text(section: str, name: str) -> str:
    """The part of a client's section documenting ``name``, up to the next method."""
    starts = {match.group(1): match.start() for match in METHOD.finditer(section)}
    begin = starts[name]
    end = min((start for start in starts.values() if start > begin), default=len(section))
    return words(section[begin:end])


SPHINX = pytest.mark.skipif(
    importlib.util.find_spec("sphinx") is None,
    reason="Sphinx is in the docs dependency group (uv sync --group docs)",
)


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
