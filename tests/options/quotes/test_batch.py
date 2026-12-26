"""The batched market-data routine, on both drivers.

The routine runs through the harness's ``run_routine``, so each case runs on the sync and
the async driver, and asserts every market-data request it sends.
"""

import math
import re
from typing import Any

import httpx2
import pytest

from greenrobin_stocks import (
    Client,
    OptionNotFoundError,
    OptionQuote,
    RequestRefusedError,
    RequestTimeoutError,
    UnexpectedResponseError,
    UnreadableFieldError,
)
from greenrobin_stocks._options._quotes import MARKET_DATA_BATCH, quotes_for_options
from tests.conftest import HttpMock
from tests.harness import run_routine
from tests.options.quotes.fixtures import (
    answer_market_data,
    assert_no_option_record_read,
    batch,
    entry,
    instrument_url,
    market_data_request,
    market_data_requests,
    sent,
    synthetic_id,
)
from tests.support import ANSWER_CLAUSE

pytestmark = pytest.mark.unit


def read_or_none(client: Client, option_ids: list[str]) -> list[OptionQuote | None]:
    return run_routine(client, quotes_for_options(client._state, option_ids))


def read(client: Client, option_ids: list[str]) -> list[OptionQuote]:
    """The quotes of ``option_ids``, failing the case if one is ``None``."""
    quotes = read_or_none(client, option_ids)
    present = [quote for quote in quotes if quote is not None]
    assert len(present) == len(quotes)
    return present


def ids(count: int, start: int = 0) -> list[str]:
    return [synthetic_id(n) for n in range(start, start + count)]


def answer_in_chunks(http: HttpMock, option_ids: list[str]) -> None:
    for start in range(0, len(option_ids), MARKET_DATA_BATCH):
        answer_market_data(http, option_ids[start : start + MARKET_DATA_BATCH])


@pytest.mark.parametrize(("count", "requests"), [(0, 0), (1, 1), (17, 1), (18, 2), (35, 3)])
def test_n_options_take_one_request_per_seventeen(
    client: Client, http: HttpMock, count: int, requests: int
):
    asked = ids(count)
    answer_in_chunks(http, asked)

    quotes = read(client, asked)

    sent_urls = market_data_requests(http)
    assert len(sent_urls) == requests == math.ceil(count / MARKET_DATA_BATCH)
    assert all(len(urls) <= MARKET_DATA_BATCH for urls in sent_urls)
    assert [url for urls in sent_urls for url in urls] == [instrument_url(i) for i in asked]
    assert len(http.calls) == requests
    assert [quote.instrument_id for quote in quotes] == asked
    assert all(isinstance(quote, OptionQuote) for quote in quotes)
    assert_no_option_record_read(http)


def test_a_repeated_or_upper_case_id_is_sent_once_lower_cased(client: Client, http: HttpMock):
    first, second = ids(2)
    answer_market_data(http, [first, second])

    quotes = read(client, [first, first.upper(), second, first])

    assert sent(http) == [market_data_request([first, second])]
    assert [quote.instrument_id for quote in quotes] == [first, first, second, first]
    assert quotes[0] is quotes[1]


def test_each_quote_is_the_entry_naming_its_option_whatever_the_order(
    client: Client, http: HttpMock
):
    asked = ids(3)
    entries = [entry(option_id, ask_price=f"{n}.25") for n, option_id in enumerate(asked)]
    answer_market_data(http, asked, json=batch(*reversed(entries)))

    quotes = read(client, asked)

    assert [quote.instrument_id for quote in quotes] == asked
    assert [str(quote.ask_price) for quote in quotes] == ["0.25", "1.25", "2.25"]


def test_an_entry_naming_its_option_in_upper_case_matches(client: Client, http: HttpMock):
    [asked] = ids(1)
    answer_market_data(http, [asked], json=batch(entry(asked, instrument_id=asked.upper())))

    [quote] = read(client, [asked])

    assert quote.raw["instrument_id"] == asked.upper()


@pytest.mark.parametrize(
    "filler",
    [[], [{"ask_price": "1.00"}], [None, None]],
    ids=["missing", "unnamed-in-its-place", "null-with-one-entry-too-many"],
)
def test_an_option_without_its_entry_fails_the_whole_call(
    client: Client, http: HttpMock, filler: list[Any]
):
    first, second, third = ids(3)
    answer_market_data(
        http, [first, second, third], json=batch(entry(first), *filler, entry(third))
    )

    with pytest.raises(OptionNotFoundError) as raised:
        read(client, [first, second, third])

    assert raised.value.option_id == second
    assert str(raised.value) == f"no market-data entry for option_id='{second}'"


# A null entry: Robinhood has no market data for the option yet


def test_a_null_entry_for_the_only_option_gives_it_no_quote(client: Client, http: HttpMock):
    [asked] = ids(1)
    answer_market_data(http, [asked], json=batch(None))

    assert read_or_none(client, [asked]) == [None]


@pytest.mark.parametrize(
    "order", ["asked", "others-swapped"], ids=["in-order", "others-out-of-order"]
)
def test_a_null_entry_in_a_batch_gives_only_its_option_no_quote(
    client: Client, http: HttpMock, order: str
):
    first, second, third = ids(3)
    named = [entry(first, ask_price="1.25"), entry(third, ask_price="3.25")]
    if order == "others-swapped":
        named.reverse()
    answer_market_data(http, [first, second, third], json=batch(named[0], None, named[1]))

    quotes = read_or_none(client, [first, second, third])

    assert quotes[1] is None
    assert [(q.instrument_id, str(q.ask_price)) for q in quotes if q is not None] == [
        (first, "1.25"),
        (third, "3.25"),
    ]


def test_a_null_entry_is_placed_within_its_own_batch(client: Client, http: HttpMock):
    asked = ids(18)
    answer_market_data(http, asked[:17])
    answer_market_data(http, asked[17:], json=batch(None))

    quotes = read_or_none(client, asked)

    assert quotes[17] is None
    assert [q.instrument_id for q in quotes[:17] if q is not None] == asked[:17]


def test_a_repeated_id_with_a_null_entry_has_no_quote_each_time(client: Client, http: HttpMock):
    first, second = ids(2)
    answer_market_data(http, [second, first], json=batch(None, entry(first)))

    quotes = read_or_none(client, [second, first, second.upper()])

    assert quotes[0] is None
    assert quotes[2] is None
    assert quotes[1] is not None
    assert quotes[1].instrument_id == first


def test_a_null_entry_where_its_option_has_a_named_entry_is_unexpected(
    client: Client, http: HttpMock
):
    first, second = ids(2)
    answer = batch(None, entry(first))
    answer_market_data(http, [first, second], json=answer)

    with pytest.raises(
        UnexpectedResponseError,
        match=rf": the answer holds two entries for one option; {re.escape(ANSWER_CLAUSE)}$",
    ) as raised:
        read_or_none(client, [first, second])

    assert raised.value.body == answer


def test_the_first_option_without_an_entry_in_asked_order_is_named(client: Client, http: HttpMock):
    asked = ids(4)
    answer_market_data(http, asked, json=batch(entry(asked[3]), entry(asked[0])))

    with pytest.raises(OptionNotFoundError) as raised:
        read(client, asked)

    assert raised.value.option_id == asked[1]


def test_a_chunk_missing_an_entry_sends_no_later_chunk(client: Client, http: HttpMock):
    asked = ids(18)
    answer_market_data(http, asked[:17], json=batch(*(entry(i) for i in asked[:16])))
    answer_market_data(http, asked[17:])

    with pytest.raises(OptionNotFoundError) as raised:
        read(client, asked)

    assert raised.value.option_id == asked[16]
    assert sent(http) == [market_data_request(asked[:17])]


@pytest.mark.parametrize(
    "stray",
    [entry(synthetic_id(99)), 5, "text", {"ask_price": "1.00"}, {"instrument_id": 7}],
    ids=["other-option", "number", "string", "no-instrument-id", "non-string-id"],
)
def test_an_item_naming_no_option_asked_is_ignored(client: Client, http: HttpMock, stray: Any):
    first, second = ids(2)
    answer_market_data(http, [first, second], json=batch(entry(first), stray, entry(second)))

    quotes = read(client, [first, second])

    assert [quote.instrument_id for quote in quotes] == [first, second]


def test_a_later_batchs_entry_for_an_earlier_option_is_ignored(client: Client, http: HttpMock):
    asked = ids(18)
    answer_market_data(
        http, asked[:17], json=batch(*(entry(i, ask_price="1.00") for i in asked[:17]))
    )
    answer_market_data(
        http,
        asked[17:],
        json=batch(
            entry(asked[0], ask_price="9.00"), entry(asked[0], ask_price="8.00"), entry(asked[17])
        ),
    )

    quotes = read(client, asked)

    assert str(quotes[0].ask_price) == "1.00"


def test_two_entries_for_one_option_are_unexpected(client: Client, http: HttpMock):
    first, second = ids(2)
    answer = batch(entry(first), entry(second), entry(first))
    answer_market_data(http, [first, second], json=answer)

    with pytest.raises(
        UnexpectedResponseError,
        match=rf": the answer holds two entries for one option; {re.escape(ANSWER_CLAUSE)}$",
    ) as raised:
        read(client, [first, second])

    assert (raised.value.status, raised.value.body) == (None, answer)


@pytest.mark.parametrize(
    "answer", [[], {}, {"results": {}}, {"results": None}], ids=["list", "empty", "dict", "null"]
)
def test_an_answer_without_a_results_list_fails(client: Client, http: HttpMock, answer: Any):
    [asked] = ids(1)
    answer_market_data(http, [asked], json=answer)

    with pytest.raises(UnexpectedResponseError) as raised:
        read(client, [asked])

    assert str(raised.value).endswith(
        f"/marketdata/options/: the answer has no results list; {ANSWER_CLAUSE}"
    )
    assert (raised.value.status, raised.value.body) == (None, answer)


@pytest.mark.parametrize(
    ("reply", "error"),
    [
        ({"status": 500, "json": {"detail": "synthetic"}}, RequestRefusedError),
        ({"body": httpx2.ReadTimeout("synthetic")}, RequestTimeoutError),
        ({"body": "<html>not json</html>"}, UnexpectedResponseError),
    ],
    ids=["500", "timeout", "not-json"],
)
def test_a_failed_second_batch_fails_the_whole_call(
    client: Client, http: HttpMock, reply: dict[str, Any], error: type[Exception]
):
    asked = ids(18)
    answer_market_data(http, asked[:17])
    answer_market_data(http, asked[17:], **reply)

    with pytest.raises(error):
        read(client, asked)

    assert sent(http) == [market_data_request(asked[:17]), market_data_request(asked[17:])]


def test_an_unreadable_entry_fails_the_whole_call(client: Client, http: HttpMock):
    first, second = ids(2)
    answer_market_data(
        http, [first, second], json=batch(entry(first), entry(second, ask_price="x"))
    )

    with pytest.raises(UnreadableFieldError, match="ask_price"):
        read(client, [first, second])
