"""Each method's docstring states its rules, equal on both clients and on the reference page.

Each rule is a phrase the docstring must hold, compared with whitespace collapsed, so a rewrap
doesn't break it. Each ``_by_id`` method's Raises section also names ``InactiveOptionError``.
"""

import importlib.util
import inspect
import re

import pytest

from greenrobin_stocks import AsyncClient, Client, InactiveOptionError
from tests.client.test_reference_page import build_page, sections, words
from tests.option_orders.placement.support import (
    CONTRACT_METHODS,
    ID_METHODS,
    MARKET_METHODS,
    METHODS,
    PRICE_METHODS,
    STOP_LIMIT_METHODS,
)
from tests.sessions.test_renewal_raises import raised

pytestmark = pytest.mark.unit

METHOD = re.compile(r"^   (?:async )?(\w+)\(", re.MULTILINE)

EVERY_METHOD = [
    "``quantity`` must be a positive whole number of contracts",
    "a ``float`` or a ``bool`` raises ``TypeError``",
    '``position_effect`` must be ``"open"`` or ``"close"``',
    'a buy marked ``"credit"`` or a sell marked ``"debit"`` is refused, since a buy pays a '
    "premium and a sell receives one",
    "With no ``account_number``, the order goes to the account Robinhood marks as the default; "
    "``DefaultAccountError`` is raised when the listing marks none or several.",
    "A failure of the order's POST after it was sent, except a 4xx refusal, doesn't mean nothing "
    "was placed, and the exception says so: a 5xx, a timeout or a dropped connection in a note, "
    "an unreadable answer in its message. Read the open orders and the recent order history "
    "(``get_all_option_orders``) before trying again. An order that filled is no longer open, "
    "so the open orders alone won't show it.",
    "Only a 401 resends the POST, once, with the same body and ``ref_id``, after the session "
    "is renewed.",
    "A failure of the POST after it was sent, such as a 5xx, a read or write timeout or a "
    'dropped connection, carries the note "The order may have been placed, so read the open '
    'orders and the recent order history before placing it again." in ``__notes__``; a 4xx '
    "refusal and a POST never sent, such as a refused connection, carry none.",
    "The order Robinhood sends back, as an ``OptionOrder`` with ``.raw``.",
    "LoginRequiredError: The client isn't logged in; nothing is sent.",
    "OptionNotFoundError:",
    "RequestFailedError:",
    "UnreadableFieldError:",
    "TypeError: A number is ``None``, a ``float``, a ``bool`` or another refused type",
]
PRICE_ARGS = ['time_in_force: ``"gtc"``, ``"gfd"``, ``"ioc"`` or ``"opg"``; ``"gfd"`` by default.']
MARKET_ARGS = ['time_in_force: ``"gfd"``, ``"ioc"`` or ``"opg"``; ``"gfd"`` by default.']
# The rules stated in the Args, Returns and Raises sections, which the page renders differently.
SECTION_RULES = [*EVERY_METHOD[6:], *PRICE_ARGS, *MARKET_ARGS]
PRICE_RULES = [
    "Every argument but the tick is checked before the first request.",
    "Each price must be a positive whole number of cents and a multiple of the option's tick: of "
    "its ``below_tick`` for a price under its ``cutoff_price``, and of its ``above_tick`` at or "
    "above it.",
    "Where the option gives no tick for the price, a whole number of cents is the whole rule.",
    "The library never rounds a price",
    "The tick check needs the option's record, so it runs after the lookup's reads",
    '``time_in_force`` must be ``"gtc"``, ``"gfd"``, ``"ioc"`` or ``"opg"``',
    *PRICE_ARGS,
]
LIMIT_RULES = [
    'With the default ``"gfd"`` (good for the day), an order that hasn\'t filled expires at the '
    'close, so an order meant to rest must pass ``time_in_force="gtc"`` (good till cancelled).',
]
STOP_LIMIT_RULES = [
    "The limit price and the stop price are each checked against the tick of their own band.",
    'With the default ``"gfd"`` (good for the day), an order that hasn\'t filled expires at the '
    "close, so an order meant to rest, a protective stop-limit included, must pass "
    '``time_in_force="gtc"`` (good till cancelled).',
]
MARKET_RULES = [
    "Every argument is checked before the first request.",
    "The order is sent as a market order with no price of the library's own",
    "it fills at the market price",
    'It defaults to good-for-day (``time_in_force="gfd"``), and ``"gtc"`` is refused for it.',
    '``time_in_force`` must be ``"gfd"``, ``"ioc"`` or ``"opg"``',
    *MARKET_ARGS,
]
CONTRACT_RULES = [
    "The option is the one the option lookup finds for ``symbol``, ``expiration_date``, "
    "``strike`` and ``option_type``",
    "(``OptionNotFoundError``, ``AmbiguousOptionError``, ``NoTradableChainError``, "
    "``UnknownSymbolError``)",
    '``option_type`` must be ``"call"`` or ``"put"``',
    '``expiration_date`` is a ``datetime.date`` or a ``"YYYY-MM-DD"`` string naming a day that '
    "exists, and is sent as ``YYYY-MM-DD``; a string in another form raises ``ValueError``.",
    "A ``datetime`` raises ``TypeError``: the day it falls on depends on its time zone",
]
ID_RULES = [
    "The option is the one the option lookup reads for ``option_id``",
]


def rules(name: str) -> list[str]:
    found = list(EVERY_METHOD)
    found += PRICE_RULES if name in PRICE_METHODS else MARKET_RULES
    if name in STOP_LIMIT_METHODS:
        found += STOP_LIMIT_RULES
    elif name in PRICE_METHODS:
        found += LIMIT_RULES
    found += CONTRACT_RULES if name in CONTRACT_METHODS else ID_RULES
    return found


def prose_rules(name: str) -> list[str]:
    """The rules stated in the docstring's paragraphs, before its sections."""
    return [rule for rule in rules(name) if rule not in SECTION_RULES]


def doc(cls: type, name: str) -> str:
    return words(inspect.getdoc(getattr(cls, name)) or "")


@pytest.mark.parametrize("cls", [Client, AsyncClient], ids=["Client", "AsyncClient"])
@pytest.mark.parametrize("name", METHODS)
def test_each_docstring_states_the_rules_that_apply_to_its_method(cls: type, name: str):
    text = doc(cls, name)

    for rule in rules(name):
        assert words(rule) in text, rule


@pytest.mark.parametrize("name", METHODS)
def test_the_twins_docstrings_are_equal(name: str):
    assert getattr(Client, name).__doc__ == getattr(AsyncClient, name).__doc__


@pytest.mark.parametrize("name", MARKET_METHODS)
def test_a_market_docstring_states_no_tick_rule(name: str):
    assert "below_tick" not in doc(Client, name)


@pytest.mark.parametrize("name", ID_METHODS)
def test_a_by_id_docstring_takes_no_contract_choice(name: str):
    text = doc(Client, name)

    assert "option_type" not in text
    assert "AmbiguousOptionError" not in text


@pytest.mark.parametrize("cls", [Client, AsyncClient], ids=["Client", "AsyncClient"])
@pytest.mark.parametrize("name", ID_METHODS)
def test_each_by_id_method_names_inactive_option_error_in_raises(cls: type, name: str):
    assert InactiveOptionError in raised(getattr(cls, name))


SPHINX = pytest.mark.skipif(
    importlib.util.find_spec("sphinx") is None,
    reason="Sphinx is in the docs dependency group (uv sync --group docs)",
)


@pytest.fixture(scope="module")
def page(tmp_path_factory: pytest.TempPathFactory) -> dict[str, str]:
    return sections(build_page(tmp_path_factory.mktemp("option-placement"), "greenrobin_stocks"))


@SPHINX
@pytest.mark.parametrize("client", ["Client", "AsyncClient"])
def test_the_reference_page_documents_each_method_with_its_rules_under_both_clients(
    page: dict[str, str], client: str
):
    section = page[f"greenrobin_stocks.{client}"]
    starts = {match.group(1): match.start() for match in METHOD.finditer(section)}

    for name in METHODS:
        begin = starts[name]
        end = min((start for start in starts.values() if start > begin), default=len(section))
        text = words(section[begin:end])
        for rule in prose_rules(name):
            assert words(rule) in text, (name, rule)
