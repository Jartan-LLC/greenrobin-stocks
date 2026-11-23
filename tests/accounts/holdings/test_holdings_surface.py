"""The holdings' surface: sub-package, export, imports, signatures, docs and login guard.

Each test asserts this sub-package's own names only: other sub-packages add their own beside them.
"""

import importlib.util
import inspect
import re
import sys
from pathlib import Path

import pytest

import greenrobin_stocks
import greenrobin_stocks._accounts as accounts_slot
from greenrobin_stocks import AsyncClient, Client, Holding, LoginRequiredError
from greenrobin_stocks._accounts import _holdings
from greenrobin_stocks._accounts._holdings import routines
from greenrobin_stocks._core import AsyncCore, SyncCore
from greenrobin_stocks._core import seam as core_seam
from greenrobin_stocks._market_data._company.fundamentals import FUNDAMENTALS_BATCH
from greenrobin_stocks._market_data._lookups.instruments import INSTRUMENTS_BATCH
from greenrobin_stocks._market_data._lookups.quotes import QUOTES_BATCH
from greenrobin_stocks._models.base import Model
from tests.client.test_core_imports import imported, within
from tests.client.test_reference_page import words
from tests.conftest import HttpMock
from tests.convention import assert_follows_convention

pytestmark = pytest.mark.unit

HOLDINGS_DIR = Path(_holdings.__file__).parent
HOLDINGS = "greenrobin_stocks._accounts._holdings"
# The only package modules ``_holdings`` may import, besides its own.
ALLOWED = frozenset(
    {
        "greenrobin_stocks._core",
        "greenrobin_stocks._models.base",
        "greenrobin_stocks._accounts._selection",
        "greenrobin_stocks._accounts._records",
        "greenrobin_stocks._market_data",
        "greenrobin_stocks._market_data._company",
    }
)
METHODS = ("build_holdings", "build_all_holdings")
METHOD = re.compile(r"^   (?:async )?(\w+)\(", re.MULTILINE)

INACTIVE_RULE = (
    "An inactive holding has no price, equity, equity_change, percent_change, "
    "intraday_percent_change, percentage or pe_ratio, and neither has one with no symbol or one "
    "whose quote names another instrument, as when another stock takes a delisted stock's "
    "ticker. A holding "
    "whose quote has no trade price or no instrument id, or whose quote Robinhood reports "
    "unknown, lacks the same values but pe_ratio."
)
PERCENTAGE_RULE = (
    "percentage is absent from every holding of an account whose cash, uncleared_deposits or "
    "portfolio equity is absent, or whose total equity less cash is 0."
)
ZERO_BASE_RULE = (
    "percent_change is absent from a holding whose average_buy_price is 0, and "
    "intraday_percent_change from one whose average price paid today is 0."
)
ROUNDING_RULE = (
    "Sums, differences and products are exact; percent_change, intraday_percent_change and "
    "percentage are rounded to 28 significant digits."
)
RULES = {
    "build_holdings": [
        "With no account_number, the call builds the holdings of the account Robinhood marks "
        "as the default, wherever it is listed, and raises DefaultAccountError when none or "
        "several are marked. With one, it builds that account's holdings.",
        "The holdings are those of one account, each measured against that account's own "
        "portfolio and cash",
        INACTIVE_RULE,
        PERCENTAGE_RULE,
        ZERO_BASE_RULE,
        ROUNDING_RULE,
    ],
    "build_all_holdings": [
        "Every account the listing returns is covered, deactivated ones included.",
        "Each holding names its account in account_number and is measured against that "
        "account's own portfolio and cash.",
        "No total across accounts is computed.",
        INACTIVE_RULE,
        PERCENTAGE_RULE,
        ZERO_BASE_RULE,
        ROUNDING_RULE,
    ],
}


# The sub-package's shape


def test_the_mixins_derive_from_the_core_bases_and_carry_the_two_methods():
    assert issubclass(_holdings.SyncMethods, SyncCore)
    assert issubclass(_holdings.AsyncMethods, AsyncCore)
    assert set(METHODS) <= core_seam._members(_holdings.SyncMethods)
    assert set(METHODS) <= core_seam._members(_holdings.AsyncMethods)


def test_the_sub_package_exports_holding_and_has_no_hook():
    assert _holdings.__all__ == ["Holding"]
    assert _holdings.CLIENT_DOC == ""
    assert not hasattr(_holdings, "construct")
    assert _holdings.__doc__


def test_the_slot_root_binds_no_other_name_of_holdings():
    from_holdings = [
        name
        for name, value in vars(accounts_slot).items()
        if getattr(value, "__module__", "").startswith(f"{HOLDINGS}.")
    ]

    assert from_holdings == ["Holding"]


# The export


def test_holding_is_exported_from_the_package():
    assert "Holding" in greenrobin_stocks.__all__
    assert greenrobin_stocks.Holding is _holdings.Holding
    assert issubclass(Holding, Model)


# Imports


def holdings_modules() -> list[Path]:
    return sorted(HOLDINGS_DIR.rglob("*.py"))


@pytest.mark.parametrize("path", holdings_modules(), ids=lambda p: p.name)
def test_each_module_imports_only_the_stdlib_its_own_modules_and_the_consumed_ones(path: Path):
    names = list(imported(path))

    refused = [
        name
        for name in names
        if not (
            name.split(".", maxsplit=1)[0] in sys.stdlib_module_names
            and not within(name, "greenrobin_stocks")
        )
        and name not in ALLOWED
        and not within(name, HOLDINGS)
    ]
    assert refused == []


def test_the_import_rule_refuses_the_slot_root_request_path_and_lookups():
    for name in (
        "greenrobin_stocks",
        "greenrobin_stocks._accounts",
        "greenrobin_stocks._request",
        "greenrobin_stocks._accounts._history",
        "greenrobin_stocks._market_data._lookups",
        "greenrobin_stocks.account",
    ):
        assert name not in ALLOWED
        assert not within(name, HOLDINGS)


# Convention and signatures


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


def test_build_holdings_takes_two_keyword_only_options():
    signature = inspect.signature(Client.build_holdings)
    parameters = signature.parameters

    assert list(parameters) == ["self", "account_number", "with_dividends"]
    assert parameters["account_number"].kind is inspect.Parameter.KEYWORD_ONLY
    assert parameters["account_number"].default is None
    assert parameters["with_dividends"].kind is inspect.Parameter.KEYWORD_ONLY
    assert parameters["with_dividends"].default is False
    assert signature.return_annotation == dict[str, Holding]


def test_build_all_holdings_takes_no_account_number():
    signature = inspect.signature(Client.build_all_holdings)
    parameters = signature.parameters

    assert list(parameters) == ["self", "with_dividends"]
    assert parameters["with_dividends"].kind is inspect.Parameter.KEYWORD_ONLY
    assert parameters["with_dividends"].default is False
    assert signature.return_annotation == list[Holding]


# A logged-out client sends nothing


@pytest.mark.parametrize("name", METHODS)
def test_a_logged_out_client_raises_and_sends_nothing(
    logged_out_client: Client, http: HttpMock, name: str
):
    with pytest.raises(LoginRequiredError):
        getattr(logged_out_client, name)()

    assert http.calls == []


# The docstrings and the reference page


@pytest.mark.parametrize("cls", [Client, AsyncClient])
def test_the_rule_sentences_are_the_docstrings(cls: type[Client] | type[AsyncClient]):
    for name, sentences in RULES.items():
        doc = words(inspect.getdoc(getattr(cls, name)) or "")
        for sentence in sentences:
            assert words(sentence) in doc, (name, sentence)


def test_the_holding_docstring_states_the_methods_absent_value_rules():
    doc = words(inspect.getdoc(Holding) or "")
    for sentence in (INACTIVE_RULE, PERCENTAGE_RULE, ZERO_BASE_RULE, ROUNDING_RULE):
        assert words(sentence) in doc, sentence


METHOD_BATCHES = {
    "instruments": f"per {INSTRUMENTS_BATCH} ids.",
    "quotes": f"The quotes follow, one request per {QUOTES_BATCH} symbols,",
    "fundamentals": f"then the fundamentals, one request per {FUNDAMENTALS_BATCH} symbols,",
}


@pytest.mark.parametrize(
    ("doc", "phrase"),
    [
        *(
            pytest.param(getattr(cls, name).__doc__, phrase, id=f"{cls.__name__}.{name}-{read}")
            for cls in (Client, AsyncClient)
            for name in METHODS
            for read, phrase in METHOD_BATCHES.items()
        ),
        pytest.param(
            routines.__doc__,
            f"in batches of {INSTRUMENTS_BATCH} ids, {QUOTES_BATCH} symbols and "
            f"{FUNDAMENTALS_BATCH} symbols,",
            id="routines",
        ),
    ],
)
def test_the_batch_sizes_stated_are_the_market_data_lookups_own(doc: str | None, phrase: str):
    assert phrase in words(doc or "")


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
def test_the_page_documents_holding(reference_page: dict[str, str]):
    section = words(reference_page["greenrobin_stocks.Holding"])

    assert "computes it" in section
    assert "no key for an absent value" in section


@SPHINX
@pytest.mark.parametrize("client", ["Client", "AsyncClient"])
def test_the_page_states_each_methods_rules_under_both_clients(
    reference_page: dict[str, str], client: str
):
    section = reference_page[f"greenrobin_stocks.{client}"]

    for name, sentences in RULES.items():
        text = method_text(section, name)
        for sentence in sentences:
            assert words(sentence) in text, (name, sentence)
