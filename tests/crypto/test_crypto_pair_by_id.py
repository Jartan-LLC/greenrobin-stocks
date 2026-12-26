"""A caller's ``crypto_id`` is checked once, before any request, by one rule.

``get_crypto_info_by_id`` refuses what ``get_crypto_quote_by_id`` refuses, with nothing sent,
and both messages show the id given.
"""

from collections.abc import Callable
from typing import Any

import pytest

from greenrobin_stocks import Client, UnknownCryptoPairError
from greenrobin_stocks._crypto import reads
from tests.conftest import HttpMock
from tests.crypto.support import (
    PAIRS_URL,
    REFUSED_IDS,
    assert_nothing_logged,
    fixture,
    on_symbol,
    register_pages,
    sent_requests,
    watch_logs,
)

pytestmark = pytest.mark.unit


def message(crypto_id: str) -> str:
    return f"crypto_id must be one or more ASCII letters, digits or '-', not {crypto_id!r}"


# A well-formed hyphenated UUID no listed pair has.
UNLISTED_ID = "0e0e0000-0000-4000-8000-0000000000aa"

BY_ID: list[Any] = [
    pytest.param(
        on_symbol(lambda c, crypto_id: c.get_crypto_info_by_id(crypto_id)),
        id="get_crypto_info_by_id",
    ),
    pytest.param(
        on_symbol(lambda c, crypto_id: c.get_crypto_quote_by_id(crypto_id)),
        id="get_crypto_quote_by_id",
    ),
]

# The malformed ids both by-id methods refuse: a slash, an empty id, a space, a non-ASCII letter,
# then the shared refusals.
REFUSED = list(dict.fromkeys(["abc/def", "", "a b", "é", *REFUSED_IDS]))


# A malformed id is refused before any request, by the pair lookup as by the quote


@pytest.mark.parametrize("crypto_id", REFUSED)
def test_the_pair_lookup_refuses_a_malformed_id_before_any_request(
    client: Client, http: HttpMock, caplog: pytest.LogCaptureFixture, crypto_id: str
):
    watch_logs(caplog)

    with pytest.raises(ValueError, match=r"^crypto_id must be") as raised:
        client.get_crypto_info_by_id(crypto_id)

    assert str(raised.value) == message(crypto_id)
    assert http.calls == []
    assert_nothing_logged(caplog)


@pytest.mark.parametrize("lookup", BY_ID)
@pytest.mark.parametrize("crypto_id", REFUSED)
def test_both_by_id_methods_refuse_the_id_with_one_message(
    client: Client,
    http: HttpMock,
    lookup: Callable[[Client, Any], object],
    crypto_id: str,
):
    with pytest.raises(ValueError, match=r"^crypto_id must be") as raised:
        lookup(client, crypto_id)

    assert str(raised.value) == message(crypto_id)
    assert http.calls == []


@pytest.mark.parametrize("lookup", BY_ID)
def test_a_non_str_id_is_still_a_type_error_with_nothing_sent(
    client: Client, http: HttpMock, lookup: Callable[[Client, Any], object]
):
    with pytest.raises(TypeError, match=r"^crypto_id must be a str, not int$"):
        lookup(client, 5)

    assert http.calls == []


# A well-formed id no pair has still reads every page, then names the id


def test_a_well_formed_unknown_id_reads_every_page_then_raises(client: Client, http: HttpMock):
    items = fixture("get_crypto_currency_pairs")["results"]
    register_pages(http, PAIRS_URL, items, per_page=4, query={})
    pages = -(-len(items) // 4)

    with pytest.raises(UnknownCryptoPairError) as raised:
        client.get_crypto_info_by_id(UNLISTED_ID)

    assert raised.value.crypto_id == UNLISTED_ID
    assert pages > 1
    assert sent_requests(http) == [("GET", PAIRS_URL)] * pages


# A well-formed id passes the check unchanged


@pytest.mark.parametrize("crypto_id", ["0e0e0000-0000-4000-8000-0000000000aa", "abc-DEF-1"])
def test_a_well_formed_id_is_returned_unchanged(crypto_id: str):
    assert reads.checked_crypto_id(crypto_id) == crypto_id
