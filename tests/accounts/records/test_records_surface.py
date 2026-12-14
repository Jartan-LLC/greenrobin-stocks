"""The records' surface: sub-package, exports, imports, signatures, docs and login guard.

Each test asserts this sub-package's own names only: other sub-packages add their own beside them.
"""

import importlib
import importlib.util
import inspect
from collections.abc import Sequence
from decimal import Decimal
from pathlib import Path
from types import ModuleType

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
from tests.client.test_seam import is_slot_import_forbidden
from tests.conftest import HttpMock
from tests.convention import assert_follows_convention
from tests.docstring_raises import raised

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
    "read_positions",
    "read_dividends_of",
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
# Each records method, in its order on the clients, with the topic module holding the routine
# it runs and that routine's name.
TOPIC_ROUTINES: dict[str, tuple[str, str]] = {
    "load_user_profile": ("user_profiles", "read_profile"),
    "load_basic_profile": ("user_profiles", "read_profile"),
    "load_investment_profile": ("user_profiles", "read_profile"),
    "load_security_profile": ("user_profiles", "read_profile"),
    "get_all_positions": ("positions", "read_all_positions"),
    "get_open_stock_positions": ("positions", "read_open_positions"),
    "get_dividends": ("dividends", "account_dividends"),
    "get_total_dividends": ("dividends", "account_dividend_total"),
    "get_dividends_by_instrument": ("dividends", "instrument_summary"),
    "build_user_profile": ("summary", "account_summary"),
    "get_day_trades": ("day_trades", "read_day_trades"),
    "get_margin_calls": ("margin_calls", "read_margin_calls"),
    "get_tax_lots": ("tax_lots", "read_open_lots"),
    "get_selected_tax_lots": ("tax_lots", "read_order_lots"),
    "get_closed_tax_lots": ("tax_lots", "read_order_lots"),
    "load_phoenix_account": ("unified_account", "read_unified_account"),
}
TOPICS = list(dict.fromkeys(topic for topic, _ in TOPIC_ROUTINES.values()))
# Each method's call with its required arguments, for the login guard.
GUARDED_ARGS: dict[str, tuple[object, ...]] = {"get_dividends_by_instrument": ("x", [])}


def in_order(names: list[str], wanted: list[str]) -> bool:
    """Whether every name of ``wanted`` is in ``names``, in ``wanted``'s order."""
    return [name for name in names if name in wanted] == wanted


# The sub-package's shape


def topic(name: str) -> ModuleType:
    return importlib.import_module(f"{_records.__name__}.{name}")


def own_methods(mixin: type) -> list[str]:
    """The members ``mixin`` defines itself, in definition order."""
    members = core_seam._members(mixin)
    return [name for name in vars(mixin) if name in members]


def test_the_mixins_derive_from_the_core_bases_and_carry_the_ten_methods():
    assert issubclass(_records.SyncMethods, SyncCore)
    assert issubclass(_records.AsyncMethods, AsyncCore)
    for composed in (_records.SyncMethods, _records.AsyncMethods):
        assert set(METHODS) <= {name for mixin in composed.__bases__ for name in own_methods(mixin)}


def test_the_mixins_compose_the_topics_in_order_and_define_no_member_of_their_own():
    assert _records.SyncMethods.__bases__ == tuple(topic(name).SyncMethods for name in TOPICS)
    assert _records.AsyncMethods.__bases__ == tuple(topic(name).AsyncMethods for name in TOPICS)
    assert core_seam._members(_records.SyncMethods) == set()
    assert core_seam._members(_records.AsyncMethods) == set()


@pytest.mark.parametrize("composed", [_records.SyncMethods, _records.AsyncMethods])
def test_the_topics_define_their_methods_in_todays_order(composed: type):
    assert [name for mixin in composed.__bases__ for name in own_methods(mixin)] == list(
        TOPIC_ROUTINES
    )


@pytest.mark.parametrize(("cls", "mixin"), [(Client, "SyncMethods"), (AsyncClient, "AsyncMethods")])
@pytest.mark.parametrize("name", TOPIC_ROUTINES)
def test_each_method_is_defined_beside_its_routine(cls: type, mixin: str, name: str):
    module = topic(TOPIC_ROUTINES[name][0])
    routine = getattr(module, TOPIC_ROUTINES[name][1])
    owner = next(base for base in cls.__mro__ if name in vars(base))

    assert routine.__module__ == module.__name__
    assert owner is getattr(module, mixin)


def test_the_records_methods_module_is_gone():
    assert importlib.util.find_spec(f"{_records.__name__}.methods") is None


def test_the_sub_package_has_no_hook_and_an_empty_docstring_section():
    assert not hasattr(_records, "construct")
    assert _records.CLIENT_DOC == ""
    assert _records.__doc__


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


# Imports: never the root, the clients, the slot root, a sibling but _selection, or a public module


def records_modules() -> list[Path]:
    return sorted(path for path in RECORDS_DIR.rglob("*.py") if path.name not in LOOKUP_READERS)


@pytest.mark.parametrize("path", records_modules(), ids=lambda p: p.name)
def test_no_module_imports_what_records_must_not(path: Path):
    names = list(imported(path))

    assert [name for name in names if is_slot_import_forbidden(name)] == []
    assert "greenrobin_stocks._accounts" not in names
    for package in FORBIDDEN_PACKAGES:
        assert not [name for name in names if within(name, package)], package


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


@pytest.mark.parametrize("name", PROFILES)
def test_the_profiles_take_no_argument(name: str):
    assert list(inspect.signature(getattr(Client, name)).parameters) == ["self"]


@pytest.mark.parametrize("name", [*ACCOUNT_READS, "build_user_profile"])
def test_the_account_number_is_keyword_only_and_defaults_to_none(name: str):
    parameters = inspect.signature(getattr(Client, name)).parameters

    assert list(parameters) == ["self", "account_number"]
    assert parameters["account_number"].kind is inspect.Parameter.KEYWORD_ONLY
    assert parameters["account_number"].default is None


@pytest.mark.parametrize("name", ACCOUNT_READS)
def test_the_collection_reads_take_a_number_or_a_sequence_of_them(name: str):
    parameters = inspect.signature(getattr(Client, name)).parameters

    assert parameters["account_number"].annotation == str | Sequence[str] | None


def test_build_user_profile_takes_one_number():
    parameters = inspect.signature(Client.build_user_profile).parameters

    assert parameters["account_number"].annotation == str | None


# The texts every collection read shares, each on one line once the docstring's own line breaks
# are joined.
COLLECTION_TEXTS = (
    "account_number: The account or accounts to read (a ``str``, or a sequence of ``str``); "
    "``None`` reads the default account.",
    "TypeError: ``account_number`` isn't a ``str``, or a sequence of ``str``; a set or a "
    "generator raises it too.",
    "ValueError: A number in ``account_number`` isn't ASCII letters and digits, the sequence is "
    "empty, or a number isn't one the listing holds, or matches two listed numbers only when "
    "letter case is ignored; a sequence's entry is named ``account_number[i]``.",
    "DefaultAccountError: Without ``account_number``, Robinhood lists no account, or lists "
    "several and marks none or several as the default.",
    "a listed entry isn't a JSON object, or, without ``account_number``, has an ``is_default`` "
    'other than ``true``, ``false``, ``null`` or ``""``, or, given ``account_number``, has an '
    "``account_number`` that isn't a "
    "string; or, without ``account_number``, the default account has no number or one that "
    "isn't ASCII letters and digits",
    "UnexpectedResponseError: A page isn't a page of results, or links off Robinhood's hosts",
)


def joined(text: str) -> str:
    return " ".join(text.split())


@pytest.mark.parametrize("cls", [Client, AsyncClient])
@pytest.mark.parametrize("name", ACCOUNT_READS)
def test_each_collection_read_states_the_shared_texts(cls: type, name: str):
    doc = joined(inspect.getdoc(getattr(cls, name)) or "")

    for text in COLLECTION_TEXTS:
        assert text in doc, text
    assert "every account" not in doc


@pytest.mark.parametrize("cls", [Client, AsyncClient])
@pytest.mark.parametrize(
    ("name", "case"),
    [
        ("get_all_positions", "or a position is of an account not asked for, or names none."),
        (
            "get_open_stock_positions",
            "or a position is of an account not asked for, or names none.",
        ),
        ("get_dividends", "or a dividend is of an account not asked for."),
        ("get_total_dividends", "or a dividend is of an account not asked for."),
        (
            "build_user_profile",
            "UnexpectedResponseError: A page isn't a page of results, or links off Robinhood's "
            "hosts, or a dividend is of another account.",
        ),
    ],
    ids=lambda value: value if value in METHODS else "",
)
def test_each_read_names_a_record_of_an_account_not_asked_for(cls: type, name: str, case: str):
    assert case in joined(inspect.getdoc(getattr(cls, name)) or "")


@pytest.mark.parametrize("cls", [Client, AsyncClient])
@pytest.mark.parametrize(
    ("name", "cases"),
    [
        ("get_dividends", ("a dividend isn't a JSON object or its ``account`` isn't text",)),
        (
            "get_total_dividends",
            (
                "a dividend isn't a JSON object or its ``account`` isn't text",
                "a paid or reinvested one has no amount",
            ),
        ),
        (
            "build_user_profile",
            (
                "a dividend isn't a JSON object or its ``account`` isn't text",
                "or a paid or reinvested dividend has no amount",
            ),
        ),
    ],
)
def test_each_dividend_read_names_its_unreadable_dividends(
    cls: type, name: str, cases: tuple[str, ...]
):
    doc = joined(inspect.getdoc(getattr(cls, name)) or "")

    for case in cases:
        assert case in doc, case
    assert "with ``account_number``, any dividend" not in doc


@pytest.mark.parametrize("cls", [Client, AsyncClient])
@pytest.mark.parametrize("name", ["get_all_positions", "get_open_stock_positions", "get_dividends"])
def test_each_collection_read_returns_in_the_order_of_the_accounts_given(cls: type, name: str):
    doc = joined(inspect.getdoc(getattr(cls, name)) or "")

    assert (
        "in the order of the accounts given, each account's records in Robinhood's order; ``[]`` "
        "when there is none." in doc
    )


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


# The Raises sections

READ = {"LoginRequiredError", "RequestFailedError", "UnreadableFieldError"}
ACCOUNT_READ = {*READ, "TypeError", "ValueError", "UnexpectedResponseError"}
RAISES: dict[str, set[str]] = {
    **dict.fromkeys(PROFILES, READ),
    **{name: {*ACCOUNT_READ, "DefaultAccountError"} for name in ACCOUNT_READS},
    "get_dividends_by_instrument": {"LoginRequiredError", "TypeError", "UnreadableFieldError"},
    "build_user_profile": {
        *READ,
        "TypeError",
        "ValueError",
        "DefaultAccountError",
        "UnexpectedResponseError",
    },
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


SPHINX = pytest.mark.skipif(
    importlib.util.find_spec("sphinx") is None,
    reason="Sphinx is in the docs dependency group (uv sync --group docs)",
)


@SPHINX
def test_the_page_documents_the_models(reference_page: dict[str, str]):
    for name in EXPORTS:
        assert f"greenrobin_stocks.{name}" in reference_page, name
