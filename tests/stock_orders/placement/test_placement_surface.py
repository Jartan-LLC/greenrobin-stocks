"""Placement's surface: docstrings, the reference page, no records or state, and module rules."""

import importlib.util
import inspect
import logging
import re
from pathlib import Path

import pytest

from greenrobin_stocks import AsyncClient, Client
from greenrobin_stocks._core import REMOVED_NAMES, AsyncCore, SyncCore
from greenrobin_stocks._stock_orders import _placement
from greenrobin_stocks._stock_orders._placement import methods
from tests.client.test_core_imports import imported, within
from tests.client.test_reference_page import build_page, sections, words
from tests.conftest import HttpMock
from tests.harness import HarnessRun
from tests.stock_orders.placement.support import CALLS, METHODS, answer_placement

pytestmark = pytest.mark.unit

PLACEMENT_DIR = Path(_placement.__file__).parent
MODULES = sorted(PLACEMENT_DIR.glob("*.py"))
METHOD = re.compile(r"^   (?:async )?(\w+)\(", re.MULTILINE)

EVERY_METHOD = [
    "With no account_number, the order goes to the account Robinhood marks as the default; "
    "DefaultAccountError is raised when the listing marks none or several.",
    "Each argument is checked on its own before anything is sent. The checks that need "
    "Robinhood's records, the instrument's tick or the quote, run after those reads and before "
    "the order is sent.",
    "market_hours picks the session the order trades in",
    "Each number is a Decimal, a str or an int, sent exactly as given, and must be greater "
    "than zero; a float or a bool raises TypeError.",
    "The order Robinhood accepted, as a StockOrder.",
    "LoginRequiredError: The client isn't logged in; nothing is sent.",
    "DefaultAccountError: Without account_number, the listing marks none or several accounts "
    "as the default; no order is sent.",
    "UnknownSymbolError: Robinhood doesn't know the symbol; no order is sent.",
    "ValueError: The symbol is empty or holds a comma; a number isn't a finite number greater "
    "than zero; a choice isn't one of its accepted values; account_number isn't ASCII letters "
    "and digits",
    "RequestFailedError: A request failed, the order's one POST included: RequestRefusedError "
    "gives Robinhood's status and body.",
    "A failure of the POST after it was sent, such as a 5xx, a read or write timeout or a "
    'dropped connection, carries the note "The order may have been placed, so read the open '
    'orders and the recent order history before placing it again." in __notes__; a 4xx refusal '
    "and a POST never sent, such as a refused connection, carry none.",
    "A success reply to the POST that can't be read as an order, or has no order id, raises "
    "UnexpectedResponseError with the status and the reply as body, its message ending with the "
    "same advice.",
    "Only a 401 resends the POST, once, with the same body and ref_id, after the session is "
    "renewed. The recent order history is get_all_stock_orders; an order that filled is no "
    "longer open, so the open orders alone won't show it.",
    "UnreadableFieldError: A read before the order's POST answered with a value a field can't "
    "read; no order is sent.",
]
PRICE_RULE = [
    "A price below $1 takes at most 4 decimal places and a price from $1 up at most 2; when "
    "the instrument has a min_tick_size, a price is also a whole multiple of it.",
    "A price off its increment is refused with ValueError and never rounded.",
]
REGULAR_ONLY = [
    "this method accepts only regular_hours and refuses any other session before anything is "
    "sent, since the library sends only limit orders outside regular hours."
]
EVERY_SESSION = [
    "regular_hours, extended_hours or all_day_hours, each accepted here, since a limit order "
    "trades in every session."
]
GFD_OR_GTC = ["time_in_force is gfd (good for the day), the default, or gtc (good till cancelled)."]
LIMIT_EXPIRY = [
    "With gfd an order that hasn't filled expires at the close; pass gtc to keep it open."
]
STOP_EXPIRY = [
    "With gfd an order that hasn't filled expires at the close, so a protective stop must pass gtc "
    "to stay in place."
]
GFD_ONLY = [
    "time_in_force is gfd (good for the day); this method refuses gtc (good till cancelled), so a "
    "market order that hasn't filled expires at the close instead of resting and filling on a "
    "later day."
]
COLLAR = ["A market buy is sent as a limit order at the ask rounded up to its increment"]
TRAILING = ["The trail is sent as written.", "trail_type is percentage"]
TRAILING_BUY = [
    "The stop price is the last regular-hours trade price plus the trail, rounded down to its "
    "increment, toward the market, so the trail is never wider than asked.",
    "The limit price is the stop price times 1.05, rounded up.",
    "The order is refused when the last trade price isn't above zero, and when the rounded stop "
    "price isn't above the last trade price",
]
TRAILING_SELL = [
    "The stop price is the last regular-hours trade price less the trail, rounded up to its "
    "increment, toward the market, so the trail is never wider than asked.",
    "The order is refused when the last trade price isn't above zero, when the stop price would "
    "be at or below zero, and when the rounded stop price isn't below the last trade price",
]
TRAILING_BOTH = [
    "The stop price is computed from the last regular-hours trade price: less the trail for a "
    "sell, plus the trail for a buy.",
    "It is rounded toward the market to its increment, up for a sell and down for a buy, so "
    "the trail is never wider than asked.",
    "A buy's limit price is its stop price times 1.05, rounded up.",
    "The order is refused when the last trade price isn't above zero, when a sell's stop price "
    "would be at or below zero, and when the rounded stop price isn't below the last trade price "
    "for a sell or above it for a buy",
]
DOLLAR = [
    "rounded up to 6 decimal places, so the order is never under the amount and is over it "
    "by at most one 0.000001-share step times the price. An amount under $1 is refused.",
]
SIDE = ["side is buy or sell."]
NONE_NUMBER = ["a number is None, a float, a bool or another refused type; nothing is sent."]
NONE_PRICE = [
    *NONE_NUMBER,
    "A None price raises TypeError; only order reads a None price as none given.",
]

RULES: dict[str, list[str]] = {
    "order_buy_market": [*REGULAR_ONLY, *COLLAR, *GFD_ONLY],
    "order_sell_market": [*REGULAR_ONLY, *GFD_ONLY],
    "order_buy_fractional_by_quantity": [*REGULAR_ONLY, *COLLAR, *GFD_ONLY],
    "order_sell_fractional_by_quantity": [*REGULAR_ONLY, *GFD_ONLY],
    "order_buy_fractional_by_price": [
        *REGULAR_ONLY,
        *COLLAR,
        *GFD_ONLY,
        *DOLLAR,
        "divided by the ask",
    ],
    "order_sell_fractional_by_price": [
        *REGULAR_ONLY,
        *GFD_ONLY,
        *DOLLAR,
        "divided by the bid",
        "The rounded-up quantity can exceed the shares held, in which case Robinhood refuses "
        "the order.",
    ],
    "order_buy_limit": [*EVERY_SESSION, *GFD_OR_GTC, *LIMIT_EXPIRY, *PRICE_RULE, *NONE_PRICE],
    "order_sell_limit": [*EVERY_SESSION, *GFD_OR_GTC, *LIMIT_EXPIRY, *PRICE_RULE, *NONE_PRICE],
    "order_buy_stop_loss": [*REGULAR_ONLY, *GFD_OR_GTC, *STOP_EXPIRY, *PRICE_RULE, *NONE_PRICE],
    "order_sell_stop_loss": [*REGULAR_ONLY, *GFD_OR_GTC, *STOP_EXPIRY, *PRICE_RULE, *NONE_PRICE],
    "order_buy_stop_limit": [*REGULAR_ONLY, *GFD_OR_GTC, *STOP_EXPIRY, *PRICE_RULE, *NONE_PRICE],
    "order_sell_stop_limit": [*REGULAR_ONLY, *GFD_OR_GTC, *STOP_EXPIRY, *PRICE_RULE, *NONE_PRICE],
    "order_buy_trailing_stop": [
        *REGULAR_ONLY,
        *GFD_OR_GTC,
        *STOP_EXPIRY,
        *TRAILING,
        *TRAILING_BUY,
        *NONE_NUMBER,
    ],
    "order_sell_trailing_stop": [
        *REGULAR_ONLY,
        *GFD_OR_GTC,
        *STOP_EXPIRY,
        *TRAILING,
        *TRAILING_SELL,
        *NONE_NUMBER,
        "the stop price would be at or below zero",
    ],
    "order_trailing_stop": [
        *REGULAR_ONLY,
        *GFD_OR_GTC,
        *STOP_EXPIRY,
        *TRAILING,
        *TRAILING_BOTH,
        *SIDE,
        *NONE_NUMBER,
    ],
    "order": [
        *GFD_OR_GTC,
        *STOP_EXPIRY,
        *PRICE_RULE,
        *COLLAR,
        *SIDE,
        "This method accepts regular_hours, extended_hours or all_day_hours for a limit order; "
        "for any other kind it accepts only regular_hours and refuses any other session before "
        "anything is sent, since the library sends only limit orders outside regular hours.",
        "gtc is refused for a market order, buy or sell, so one can't rest and fill on a later day.",
        "The kind follows from the prices given",
    ],
}


def doc(cls: type, name: str) -> str:
    return words(inspect.getdoc(getattr(cls, name)) or "")


def test_the_rules_cover_every_method():
    assert sorted(RULES) == sorted(METHODS)


@pytest.mark.parametrize("cls", [Client, AsyncClient], ids=["Client", "AsyncClient"])
@pytest.mark.parametrize("name", METHODS)
def test_each_docstring_states_the_rules_that_apply_to_its_method(cls: type, name: str):
    text = doc(cls, name)

    for rule in [*EVERY_METHOD, *RULES[name]]:
        assert words(rule) in text, rule


@pytest.mark.parametrize("name", METHODS)
def test_the_twins_docstrings_are_equal(name: str):
    assert getattr(Client, name).__doc__ == getattr(AsyncClient, name).__doc__


SPHINX = pytest.mark.skipif(
    importlib.util.find_spec("sphinx") is None,
    reason="Sphinx is in the docs dependency group (uv sync --group docs)",
)


@pytest.fixture(scope="module")
def page(tmp_path_factory: pytest.TempPathFactory) -> dict[str, str]:
    return sections(build_page(tmp_path_factory.mktemp("placement"), "greenrobin_stocks"))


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
        assert words(EVERY_METHOD[0]) in text, name
        for rule in RULES[name]:
            assert words(rule) in text, (name, rule)


# No records of the sub-package's own, nothing remembered


def test_a_placement_and_a_refusal_emit_no_record_of_placements_own(
    client: Client, http: HttpMock, caplog: pytest.LogCaptureFixture, harness_run: HarnessRun
):
    caplog.set_level(logging.DEBUG)
    slots_before = dict(harness_run.client._state._slots)
    answer_placement(http)

    client.order_buy_limit("OCGN", 10, "0.3800")
    with pytest.raises(ValueError, match=r"^quantity"):
        client.order_buy_limit("OCGN", "2.5", "0.3800")

    assert [r for r in caplog.records if within(r.name, _placement.__name__)] == []
    assert harness_run.client._state._slots == slots_before
    assert len(http.calls) == 4


def test_the_sub_package_exports_nothing_and_adds_no_client_docs_or_hook():
    assert _placement.__all__ == []
    assert _placement.CLIENT_DOC == ""
    assert not hasattr(_placement, "construct")


def test_the_mixins_derive_from_the_core_bases():
    assert issubclass(_placement.SyncMethods, SyncCore)
    assert issubclass(_placement.AsyncMethods, AsyncCore)
    assert _placement.SyncMethods is methods.SyncMethods
    assert _placement.AsyncMethods is methods.AsyncMethods


def test_the_calls_place_every_method():
    assert [name for name, _, _ in CALLS] == list(METHODS)


# No removed 3.4.16 name at module level


@pytest.mark.parametrize("path", MODULES, ids=lambda p: p.name)
def test_no_module_level_name_is_a_removed_3_4_16_name(path: Path):
    module = importlib.import_module(f"{_placement.__name__}.{path.stem}")
    if path.stem == "__init__":
        module = _placement

    assert sorted(set(vars(module)) & set(REMOVED_NAMES)) == []


# Imports: the named providers, the sub-package's own modules, nothing else

ALLOWED_PACKAGES = (
    "greenrobin_stocks._core",
    "greenrobin_stocks._request",
    "greenrobin_stocks._models.numeric_input",
    # UnreadableFieldError, which the pipeline's account-URL guard raises.
    "greenrobin_stocks._models.base",
    "greenrobin_stocks._market_data",
    "greenrobin_stocks._accounts",
    "greenrobin_stocks._stock_orders._history",
    "greenrobin_stocks._stock_orders._placement",
)


@pytest.mark.parametrize("path", MODULES, ids=lambda p: p.name)
def test_each_module_imports_only_the_named_providers(path: Path):
    for name in imported(path):
        if within(name, "greenrobin_stocks"):
            assert any(within(name, allowed) for allowed in ALLOWED_PACKAGES), name
        assert name.split(".")[-1] not in ("orders", "globals"), name


@pytest.mark.parametrize("path", MODULES, ids=lambda p: p.name)
def test_no_module_catches_an_exception(path: Path):
    assert not re.search(r"^\s*except\b", path.read_text(encoding="utf-8"), re.MULTILINE)
