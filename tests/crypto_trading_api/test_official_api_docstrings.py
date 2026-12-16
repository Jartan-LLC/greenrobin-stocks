"""The official API's docstrings, its keys-missing guide entry and R-9 state what the code does.

Each docstring check reads both clients' copies, so a twin that drifts fails on its own. The
checks hold structure and numbers, not phrases: an entry mentions a comma, a figure equals the
constant it echoes, a section names a method or an exception.
"""

import re
from collections.abc import Callable
from decimal import Decimal
from pathlib import Path

import pytest

from greenrobin_stocks import AsyncClient, Client, CryptoApiKeysMissingError
from greenrobin_stocks._crypto_trading_api.order_reads import OPEN_ORDERS_PAGE_SIZE, OrderFilters
from greenrobin_stocks._crypto_trading_api.reads import SYMBOLS_PER_REQUEST
from greenrobin_stocks._crypto_trading_api.signed import signed_post_noting_outcome
from tests.conftest import HttpMock
from tests.crypto_trading_api.support import keyed
from tests.docs_build import NO_DOCS, WITHOUT_DOCS
from tests.docstring_raises import entries, raised, text_at

pytestmark = pytest.mark.unit

ROOT = Path(__file__).parents[2]
CLIENTS = (Client, AsyncClient)

# The methods taking a symbol whose ValueError entry gives the comma refusal.
SYMBOL_METHODS = (
    "get_crypto_api_trading_pairs_by_symbols",
    "get_crypto_api_best_bid_ask",
    "get_crypto_api_estimated_price",
    "get_all_crypto_api_orders",
)
# The batched reads whose docstring gives the most symbols one request carries.
BATCHED_READS = ("get_crypto_api_trading_pairs_by_symbols", "get_crypto_api_best_bid_ask")


def _section(page: str, heading: str) -> str:
    """The body of the level-3 section whose heading starts with ``heading``."""
    match = re.search(rf"^### {re.escape(heading)}.*$", page, re.MULTILINE)
    assert match is not None, f"no ### {heading} heading"
    return re.split(r"^#{1,3} ", page[match.end() :], maxsplit=1, flags=re.MULTILINE)[0]


def _figure_after(text: str, words: str) -> int:
    """The whole number written right after ``words`` in ``text``; fails if there is none."""
    match = re.search(rf"{re.escape(words)} (\d+)\b", text)
    assert match is not None, f"no number after {words!r}"
    return int(match.group(1))


def _pairs(client: Client) -> object:
    return client.get_crypto_api_trading_pairs_by_symbols(["BTC-USD", "A,B"])


def _bid_ask(client: Client) -> object:
    return client.get_crypto_api_best_bid_ask(["A,B"])


def _estimated_price(client: Client) -> object:
    return client.get_crypto_api_estimated_price("A,B", Decimal(1), "ask")


def _orders(client: Client) -> object:
    return client.get_all_crypto_api_orders(symbol="A,B")


@pytest.mark.parametrize("call", [_pairs, _bid_ask, _estimated_price, _orders], ids=SYMBOL_METHODS)
def test_a_symbol_holding_a_comma_raises_value_error_with_nothing_sent(
    client: Client, http: HttpMock, call: Callable[[Client], object]
):
    keyed(client)

    with pytest.raises(ValueError, match="holds a comma"):
        call(client)

    assert http.calls == []


@pytest.mark.parametrize("cls", CLIENTS)
@pytest.mark.parametrize("name", SYMBOL_METHODS)
def test_each_symbol_methods_value_error_entry_mentions_a_comma(
    cls: type[Client] | type[AsyncClient], name: str
):
    assert "comma" in entries(getattr(cls, name))["ValueError"]


def test_the_order_filters_value_error_entry_mentions_a_comma():
    assert "comma" in entries(OrderFilters.query)["ValueError"]


@pytest.mark.parametrize("cls", CLIENTS)
def test_loading_the_key_file_states_the_warning_a_file_not_private_logs(
    cls: type[Client] | type[AsyncClient],
):
    docstring = text_at(cls.load_crypto_api_keys, "docstring")

    assert "WARNING" in docstring
    assert "chmod 600" in docstring
    assert "without a warning" not in docstring.lower()


def test_the_keys_missing_error_names_the_signing_method():
    assert "sign_crypto_api_request" in (CryptoApiKeysMissingError.__doc__ or "")


def test_the_error_guide_entry_for_missing_keys_names_the_signing_method():
    page = (ROOT / "tests" / "examples" / "pages" / "error-handling.md").read_text(encoding="utf-8")

    assert "sign_crypto_api_request" in _section(page, "CryptoApiKeysMissingError")


@pytest.mark.parametrize("cls", CLIENTS)
@pytest.mark.parametrize("name", BATCHED_READS)
def test_a_batched_reads_figure_is_the_symbols_per_request(
    cls: type[Client] | type[AsyncClient], name: str
):
    docstring = text_at(getattr(cls, name), "docstring")

    assert _figure_after(docstring, "requests of at most") == SYMBOLS_PER_REQUEST


@pytest.mark.parametrize("cls", CLIENTS)
def test_the_open_orders_figure_is_the_first_page_size(cls: type[Client] | type[AsyncClient]):
    docstring = text_at(cls.get_all_open_crypto_api_orders, "docstring")

    assert _figure_after(docstring, "asks for") == OPEN_ORDERS_PAGE_SIZE


def test_the_signed_post_lists_the_keys_missing_error_it_raises():
    assert CryptoApiKeysMissingError in raised(signed_post_noting_outcome)


@pytest.mark.skipif(WITHOUT_DOCS, reason=NO_DOCS)
def test_r9_carves_out_the_official_apis_placements():
    page = (ROOT / "docs" / "api-convention.md").read_text(encoding="utf-8")
    rule = _section(page, "R-9 ")

    assert "CryptoApiOrderSentError" in rule
    assert "client_order_id" in rule
