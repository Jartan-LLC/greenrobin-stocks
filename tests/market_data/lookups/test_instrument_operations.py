"""The instrument operations other areas call, run on both drivers.

Each operation runs through the harness client's ``_run``, so on the ``AsyncClient`` run
the awaiting driver runs it.
"""

from typing import Any

import pytest

from greenrobin_stocks import (
    Client,
    IncompleteResponseError,
    RequestRefusedError,
    StockInstrument,
    UnexpectedResponseError,
    UnknownSymbolError,
)
from greenrobin_stocks._market_data import (
    NotFound,
    instrument_for_symbol,
    instrument_id_for_symbol,
    instruments_for_ids,
    instruments_for_urls,
)
from greenrobin_stocks._models.base import UnreadableFieldError
from tests.conftest import HttpMock
from tests.market_data.lookups.fixtures import (
    AAPL_ID,
    AAPL_URL,
    EMPTY_PAGE,
    INSTRUMENTS,
    MISSING_ID,
    MISSING_URL,
    MSFT_ID,
    MSFT_URL,
    aapl,
    instrument_page,
    msft,
    page,
)

pytestmark = pytest.mark.unit

PAGE_2 = f"{INSTRUMENTS}?cursor=c2"


def symbols(found: list[StockInstrument | NotFound]) -> list[str | NotFound | None]:
    return [entry.symbol if isinstance(entry, StockInstrument) else entry for entry in found]


# instrument_for_symbol


def test_a_symbols_instrument_record(client: Client, http: HttpMock):
    http.get(INSTRUMENTS, query={"symbol": "AAPL"}, json=instrument_page())

    instrument = client._run(instrument_for_symbol(client._state, " aapl"))

    assert isinstance(instrument, StockInstrument)
    assert instrument.tradable_chain_id == aapl()["tradable_chain_id"]
    assert instrument.min_tick_size is None
    assert [dict(c.request.url.params) for c in http.calls] == [{"symbol": "AAPL"}]


def test_an_unknown_symbols_instrument_raises(client: Client, http: HttpMock):
    http.get(INSTRUMENTS, query={"symbol": "ZZZZ"}, json=EMPTY_PAGE)

    with pytest.raises(UnknownSymbolError) as raised:
        client._run(instrument_for_symbol(client._state, "ZZZZ"))

    assert raised.value.symbol == "ZZZZ"
    assert len(http.calls) == 1


def test_two_instruments_for_one_symbol_raise(client: Client, http: HttpMock):
    answer = page(aapl(), msft())
    http.get(INSTRUMENTS, query={"symbol": "AAPL"}, json=answer)

    with pytest.raises(UnexpectedResponseError, match=r": more than one instrument$") as raised:
        client._run(instrument_for_symbol(client._state, "AAPL"))

    assert (raised.value.url, raised.value.status, raised.value.body) == (INSTRUMENTS, None, answer)


def test_a_bad_symbol_is_refused_before_any_request(client: Client, http: HttpMock):
    with pytest.raises(TypeError, match=r"^symbol must be a str, not int$"):
        client._run(instrument_for_symbol(client._state, 42))  # pyright: ignore[reportArgumentType] -- refused input
    assert http.calls == []


# instrument_id_for_symbol


def test_a_symbols_instrument_id_is_lower_cased(client: Client, http: HttpMock):
    record = aapl()
    record["id"] = AAPL_ID.upper()
    http.get(INSTRUMENTS, query={"symbol": "AAPL"}, json=page(record))

    assert client._run(instrument_id_for_symbol(client._state, "AAPL")) == AAPL_ID
    assert len(http.calls) == 1


def test_an_unknown_symbols_id_raises(client: Client, http: HttpMock):
    http.get(INSTRUMENTS, query={"symbol": "ZZZZ"}, json=EMPTY_PAGE)

    with pytest.raises(UnknownSymbolError):
        client._run(instrument_id_for_symbol(client._state, "zzzz"))


def test_an_instrument_without_an_id_raises_naming_the_symbol(client: Client, http: HttpMock):
    record = aapl()
    del record["id"]
    http.get(INSTRUMENTS, query={"symbol": "AAPL"}, json=page(record))

    with pytest.raises(IncompleteResponseError) as raised:
        client._run(instrument_id_for_symbol(client._state, "AAPL"))

    assert (raised.value.field, raised.value.subject) == ("id", "AAPL")


def test_an_instrument_id_that_isnt_a_uuid_is_unreadable(client: Client, http: HttpMock):
    record = aapl()
    record["id"] = "../accounts"
    http.get(INSTRUMENTS, query={"symbol": "AAPL"}, json=page(record))

    with pytest.raises(UnreadableFieldError, match=r"^StockInstrument\.id: "):
        client._run(instrument_id_for_symbol(client._state, "AAPL"))


# instruments_for_urls


def test_instruments_for_urls_one_request_per_distinct_url_404_marked(
    client: Client, http: HttpMock
):
    http.get(AAPL_URL, json=aapl())
    http.get(MISSING_URL, status=404, json={"detail": "Not found."})

    found = client._run(instruments_for_urls(client._state, [AAPL_URL, MISSING_URL, AAPL_URL]))

    assert symbols(found) == ["AAPL", NotFound(MISSING_URL), "AAPL"]
    assert [str(c.request.url) for c in http.calls] == [AAPL_URL, MISSING_URL]


def test_instruments_for_no_urls_send_nothing(client: Client, http: HttpMock):
    assert client._run(instruments_for_urls(client._state, [])) == []
    assert http.calls == []


def test_another_failure_for_a_url_raises_for_the_whole_call(client: Client, http: HttpMock):
    http.get(AAPL_URL, json=aapl())
    http.get(MSFT_URL, status=500, json={})

    with pytest.raises(RequestRefusedError) as raised:
        client._run(instruments_for_urls(client._state, [AAPL_URL, MSFT_URL]))

    assert raised.value.status == 500


@pytest.mark.parametrize(
    ("bad", "error"),
    [("https://example.com/instruments/" + AAPL_ID + "/", ValueError), (None, TypeError)],
    ids=["other-host", "not-a-str"],
)
def test_a_bad_url_anywhere_is_refused_before_the_first_request(
    client: Client, http: HttpMock, bad: Any, error: type[Exception]
):
    with pytest.raises(error, match=r"^urls\[1\] "):
        client._run(instruments_for_urls(client._state, [AAPL_URL, bad]))
    assert http.calls == []


# instruments_for_ids


def test_instruments_for_ids_across_two_pages_matched_by_id(client: Client, http: HttpMock):
    ids = f"{MSFT_ID},{AAPL_ID},{MISSING_ID}"
    http.get(INSTRUMENTS, query={"ids": ids}, json=page(aapl(), None, link=PAGE_2))
    http.get(PAGE_2, json=page(msft()))

    found = client._run(
        instruments_for_ids(client._state, [MSFT_ID.upper(), AAPL_ID, MISSING_ID, MSFT_ID])
    )

    assert symbols(found) == ["MSFT", "AAPL", NotFound(MISSING_ID), "MSFT"]
    assert [
        (str(c.request.url.copy_with(query=None)), dict(c.request.url.params)) for c in http.calls
    ] == [
        (INSTRUMENTS, {"ids": ids}),
        (INSTRUMENTS, {"cursor": "c2"}),
    ]


def test_a_record_whose_id_is_upper_case_matches_its_id(client: Client, http: HttpMock):
    http.get(INSTRUMENTS, query={"ids": AAPL_ID}, json=page({**aapl(), "id": AAPL_ID.upper()}))

    found = client._run(instruments_for_ids(client._state, [AAPL_ID]))

    assert symbols(found) == ["AAPL"]


def test_instruments_for_no_ids_send_nothing(client: Client, http: HttpMock):
    assert client._run(instruments_for_ids(client._state, [])) == []
    assert http.calls == []


@pytest.mark.parametrize(
    ("bad", "error"), [("not-an-id", ValueError), (42, TypeError)], ids=["form", "not-a-str"]
)
def test_a_bad_id_anywhere_is_refused_before_any_request(
    client: Client, http: HttpMock, bad: Any, error: type[Exception]
):
    with pytest.raises(error, match=r"^ids\[1\] "):
        client._run(instruments_for_ids(client._state, [AAPL_ID, bad]))
    assert http.calls == []


def test_records_not_one_to_one_with_the_ids_raise(client: Client, http: HttpMock):
    http.get(INSTRUMENTS, query={"ids": f"{AAPL_ID},{MSFT_ID}"}, json=page(aapl()))

    with pytest.raises(
        UnexpectedResponseError, match=r": results don't match the values sent one to one$"
    ) as raised:
        client._run(instruments_for_ids(client._state, [AAPL_ID, MSFT_ID]))

    assert (raised.value.url, raised.value.status, raised.value.body) == (
        INSTRUMENTS,
        None,
        [aapl()],
    )


def test_a_record_for_an_id_not_asked_raises_naming_the_id_field(client: Client, http: HttpMock):
    http.get(INSTRUMENTS, query={"ids": AAPL_ID}, json=page(msft()))

    with pytest.raises(UnexpectedResponseError, match=r": a result's id matches no value sent$"):
        client._run(instruments_for_ids(client._state, [AAPL_ID]))


def test_a_failing_page_of_ids_raises(client: Client, http: HttpMock):
    http.get(INSTRUMENTS, query={"ids": AAPL_ID}, status=500, json={})

    with pytest.raises(RequestRefusedError):
        client._run(instruments_for_ids(client._state, [AAPL_ID]))
