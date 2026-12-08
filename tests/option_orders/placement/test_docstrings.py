"""Each method's docstring states its safety warnings, on both clients and on the page.

Each warning is a phrase the docstring must hold, compared with whitespace collapsed, so a
rewrap doesn't break it. Each Raises section names the exceptions its method raises, each
``_by_id`` method's ``InactiveOptionError`` included.
"""

import importlib.util
import inspect
import re

import pytest

from greenrobin_stocks import (
    AmbiguousOptionError,
    AsyncClient,
    Client,
    DefaultAccountError,
    InactiveOptionError,
    IncompleteResponseError,
    LoginRequiredError,
    NoTradableChainError,
    OptionNotFoundError,
    RequestFailedError,
    UnexpectedResponseError,
    UnknownSymbolError,
    UnreadableFieldError,
)
from tests.client.test_reference_page import build_page, sections, words
from tests.docstring_raises import (
    PLACEMENT_UNEXPECTED_RESPONSE,
    PLACEMENT_UNLISTED_NUMBER,
    PLACEMENT_UNREADABLE_FIELD,
    entries,
    raised,
)
from tests.option_orders.placement.support import (
    CONTRACT_METHODS,
    ID_METHODS,
    MARKET_METHODS,
    METHODS,
    PRICE_METHODS,
    STOP_LIMIT_METHODS,
)

pytestmark = pytest.mark.unit

METHOD = re.compile(r"^   (?:async )?(\w+)\(", re.MULTILINE)

# The RequestFailedError entry's may-have-been-placed warning, with where to look.
MAY_HAVE_BEEN_PLACED = [
    'carries the note "The order may have been placed, so read the open orders and the recent '
    'order history before placing it again."',
    "The recent order history is ``get_all_option_orders``, called with the ``account_number`` "
    "the order was placed with; an order that filled is no longer open, so the open orders "
    "alone won't show it.",
]
# The day-order expiry warnings, in their paragraphs.
LIMIT_EXPIRY = [
    'With the default ``"gfd"`` (good for the day), an order that hasn\'t filled expires at the '
    'close, so an order meant to rest must pass ``time_in_force="gtc"`` (good till cancelled).',
]
STOP_LIMIT_EXPIRY = [
    'With the default ``"gfd"`` (good for the day), an order that hasn\'t filled expires at the '
    "close, so an order meant to rest, a protective stop-limit included, must pass "
    '``time_in_force="gtc"`` (good till cancelled).',
]
EVERY_RAISES: set[type[BaseException]] = {
    LoginRequiredError,
    TypeError,
    ValueError,
    OptionNotFoundError,
    DefaultAccountError,
    IncompleteResponseError,
    RequestFailedError,
    UnexpectedResponseError,
    UnreadableFieldError,
}
CONTRACT_RAISES = EVERY_RAISES | {AmbiguousOptionError, NoTradableChainError, UnknownSymbolError}
ID_RAISES = EVERY_RAISES | {InactiveOptionError}
NOTHING_SENT = "; nothing is sent."
NO_ORDER_SENT = "; no order is sent."


def day_order_expiry(name: str) -> list[str]:
    """The day-order expiry warning in the docstring's paragraphs, before its sections."""
    if name in STOP_LIMIT_METHODS:
        return STOP_LIMIT_EXPIRY
    if name in PRICE_METHODS:
        return LIMIT_EXPIRY
    return []


def refused_before_sending(name: str) -> dict[str, str]:
    """Each Raises entry refused before the order is sent, with the sentence saying so."""
    raises = CONTRACT_RAISES if name in CONTRACT_METHODS else ID_RAISES
    found = {error.__name__: NO_ORDER_SENT for error in raises - {RequestFailedError}}
    found["LoginRequiredError"] = NOTHING_SENT
    found["TypeError"] = NOTHING_SENT
    if name in MARKET_METHODS:
        found["ValueError"] = NOTHING_SENT
    return found


def doc(cls: type, name: str) -> str:
    return words(inspect.getdoc(getattr(cls, name)) or "")


@pytest.mark.parametrize("cls", [Client, AsyncClient], ids=["Client", "AsyncClient"])
@pytest.mark.parametrize("name", PRICE_METHODS)
def test_each_docstring_states_its_day_order_expiry_warning(cls: type, name: str):
    text = doc(cls, name)

    for sentence in day_order_expiry(name):
        assert words(sentence) in text, sentence


@pytest.mark.parametrize("cls", [Client, AsyncClient], ids=["Client", "AsyncClient"])
@pytest.mark.parametrize("name", METHODS)
def test_each_request_failed_entry_warns_the_order_may_have_been_placed(cls: type, name: str):
    entry = words(entries(getattr(cls, name))["RequestFailedError"])

    for warning in MAY_HAVE_BEEN_PLACED:
        assert words(warning) in entry, warning


@pytest.mark.parametrize("cls", [Client, AsyncClient], ids=["Client", "AsyncClient"])
@pytest.mark.parametrize("name", METHODS)
def test_each_entry_refused_before_sending_says_nothing_was_sent(cls: type, name: str):
    found = entries(getattr(cls, name))

    for entry, sentence in refused_before_sending(name).items():
        assert sentence in found[entry], entry


@pytest.mark.parametrize("cls", [Client, AsyncClient], ids=["Client", "AsyncClient"])
@pytest.mark.parametrize("name", ID_METHODS)
def test_each_by_id_method_names_inactive_option_error_in_raises(cls: type, name: str):
    assert InactiveOptionError in raised(getattr(cls, name))


@pytest.mark.parametrize("cls", [Client, AsyncClient], ids=["Client", "AsyncClient"])
@pytest.mark.parametrize("name", METHODS)
def test_each_raises_section_names_each_error_its_method_raises(cls: type, name: str):
    expected = CONTRACT_RAISES if name in CONTRACT_METHODS else ID_RAISES

    assert raised(getattr(cls, name)) == expected


@pytest.mark.parametrize("cls", [Client, AsyncClient], ids=["Client", "AsyncClient"])
@pytest.mark.parametrize("name", METHODS)
def test_each_docstring_states_the_account_entries(cls: type, name: str):
    found = entries(getattr(cls, name))

    assert found["ValueError"].endswith(PLACEMENT_UNLISTED_NUMBER)
    assert found["UnexpectedResponseError"] == PLACEMENT_UNEXPECTED_RESPONSE
    assert found["UnreadableFieldError"] == PLACEMENT_UNREADABLE_FIELD


SPHINX = pytest.mark.skipif(
    importlib.util.find_spec("sphinx") is None,
    reason="Sphinx is in the docs dependency group (uv sync --group docs)",
)


@pytest.fixture(scope="module")
def page(tmp_path_factory: pytest.TempPathFactory) -> dict[str, str]:
    return sections(build_page(tmp_path_factory.mktemp("option-placement"), "greenrobin_stocks"))


@SPHINX
@pytest.mark.parametrize("client", ["Client", "AsyncClient"])
def test_the_reference_page_states_each_day_order_expiry_warning_under_both_clients(
    page: dict[str, str], client: str
):
    section = page[f"greenrobin_stocks.{client}"]
    starts = {match.group(1): match.start() for match in METHOD.finditer(section)}

    for name in METHODS:
        begin = starts[name]
        end = min((start for start in starts.values() if start > begin), default=len(section))
        text = words(section[begin:end])
        for sentence in day_order_expiry(name):
            assert words(sentence) in text, (name, sentence)
