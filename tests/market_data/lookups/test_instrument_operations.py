"""The instrument operations other areas call, run on both drivers.

Each operation runs through the harness's ``run_routine``, so on the ``AsyncClient`` run
the awaiting driver runs it.
"""

import re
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
)
from greenrobin_stocks._models.base import UnreadableFieldError
from tests.conftest import HttpMock
from tests.harness import run_routine
from tests.market_data.lookups.fixtures import (
    AAPL_ID,
    EMPTY_PAGE,
    INSTRUMENTS,
    MISSING_ID,
    MSFT_ID,
    aapl,
    instrument_page,
    msft,
    page,
)
from tests.support import ANSWER_CLAUSE

pytestmark = pytest.mark.unit

PAGE_2 = f"{INSTRUMENTS}?cursor=c2"


def symbols(found: list[StockInstrument | NotFound]) -> list[str | NotFound | None]:
    return [entry.symbol if isinstance(entry, StockInstrument) else entry for entry in found]


# instrument_for_symbol


def test_a_symbols_instrument_record(client: Client, http: HttpMock):
    http.get(INSTRUMENTS, query={"symbol": "AAPL"}, json=instrument_page())

    instrument = run_routine(client, instrument_for_symbol(client._state, " aapl"))

    assert isinstance(instrument, StockInstrument)
    assert instrument.tradable_chain_id == aapl()["tradable_chain_id"]
    assert instrument.min_tick_size is None
    assert [dict(c.request.url.params) for c in http.calls] == [{"symbol": "AAPL"}]


def test_an_unknown_symbols_instrument_raises(client: Client, http: HttpMock):
    http.get(INSTRUMENTS, query={"symbol": "ZZZZ"}, json=EMPTY_PAGE)

    with pytest.raises(UnknownSymbolError) as raised:
        run_routine(client, instrument_for_symbol(client._state, "ZZZZ"))

    assert raised.value.symbol == "ZZZZ"
    assert len(http.calls) == 1


def test_two_instruments_for_one_symbol_raise(client: Client, http: HttpMock):
    answer = page(aapl(), msft())
    http.get(INSTRUMENTS, query={"symbol": "AAPL"}, json=answer)

    with pytest.raises(
        UnexpectedResponseError,
        match=rf": the answer holds more than one instrument; {re.escape(ANSWER_CLAUSE)}$",
    ) as raised:
        run_routine(client, instrument_for_symbol(client._state, "AAPL"))

    assert (raised.value.url, raised.value.status, raised.value.body) == (INSTRUMENTS, None, answer)


def test_a_bad_symbol_is_refused_before_any_request(client: Client, http: HttpMock):
    with pytest.raises(TypeError, match=r"^symbol must be a str, not int$"):
        run_routine(client, instrument_for_symbol(client._state, 42))  # pyright: ignore[reportArgumentType] -- refused input
    assert http.calls == []


# instrument_id_for_symbol


def test_a_symbols_instrument_id_is_lower_cased(client: Client, http: HttpMock):
    record = aapl()
    record["id"] = AAPL_ID.upper()
    http.get(INSTRUMENTS, query={"symbol": "AAPL"}, json=page(record))

    assert run_routine(client, instrument_id_for_symbol(client._state, "AAPL")) == AAPL_ID
    assert len(http.calls) == 1


def test_an_unknown_symbols_id_raises(client: Client, http: HttpMock):
    http.get(INSTRUMENTS, query={"symbol": "ZZZZ"}, json=EMPTY_PAGE)

    with pytest.raises(UnknownSymbolError):
        run_routine(client, instrument_id_for_symbol(client._state, "zzzz"))


def test_an_instrument_without_an_id_raises_naming_the_symbol(client: Client, http: HttpMock):
    record = aapl()
    del record["id"]
    http.get(INSTRUMENTS, query={"symbol": "AAPL"}, json=page(record))

    with pytest.raises(IncompleteResponseError) as raised:
        run_routine(client, instrument_id_for_symbol(client._state, "AAPL"))

    assert (raised.value.field, raised.value.subject) == ("id", "AAPL")


def test_an_instrument_id_that_isnt_a_uuid_is_unreadable(client: Client, http: HttpMock):
    record = aapl()
    record["id"] = "../accounts"
    http.get(INSTRUMENTS, query={"symbol": "AAPL"}, json=page(record))

    with pytest.raises(UnreadableFieldError, match=r"^StockInstrument\.id: "):
        run_routine(client, instrument_id_for_symbol(client._state, "AAPL"))


# instruments_for_ids


def test_instruments_for_ids_across_two_pages_matched_by_id(client: Client, http: HttpMock):
    ids = f"{MSFT_ID},{AAPL_ID},{MISSING_ID}"
    http.get(INSTRUMENTS, query={"ids": ids}, json=page(aapl(), None, link=PAGE_2))
    http.get(PAGE_2, json=page(msft()))

    found = run_routine(
        client, instruments_for_ids(client._state, [MSFT_ID.upper(), AAPL_ID, MISSING_ID, MSFT_ID])
    )

    assert symbols(found) == ["MSFT", "AAPL", NotFound(MISSING_ID), "MSFT"]
    assert [
        (str(c.request.url.copy_with(query=None)), dict(c.request.url.params)) for c in http.calls
    ] == [
        (INSTRUMENTS, {"ids": ids}),
        (INSTRUMENTS, {"cursor": "c2"}),
    ]


def many_ids(count: int) -> list[str]:
    """``count`` synthetic instrument ids."""
    return [f"facade08-0000-4000-8000-{n:012}" for n in range(count)]


def record(instrument_id: str) -> dict[str, Any]:
    """A synthetic instrument record for ``instrument_id``, whose symbol ends in its number."""
    return {
        **aapl(),
        "id": instrument_id,
        "url": f"{INSTRUMENTS}{instrument_id}/",
        "symbol": f"S{int(instrument_id[-12:]):04}",
    }


def requests_sent(http: HttpMock) -> list[dict[str, str]]:
    return [dict(c.request.url.params) for c in http.calls]


@pytest.mark.parametrize(("count", "sizes"), [(75, [75]), (76, [75, 1])], ids=["75", "76"])
def test_instruments_for_ids_go_in_requests_of_at_most_75_ids(
    client: Client, http: HttpMock, count: int, sizes: list[int]
):
    ids = many_ids(count)
    http.get(INSTRUMENTS, query={"ids": ",".join(ids[:75])}, json=page(*map(record, ids[:75])))
    http.get(INSTRUMENTS, query={"ids": ",".join(ids[75:])}, json=page(*map(record, ids[75:])))

    found = run_routine(client, instruments_for_ids(client._state, ids))

    assert [entry.id for entry in found if isinstance(entry, StockInstrument)] == ids
    assert [len(params["ids"].split(",")) for params in requests_sent(http)] == sizes


def test_batches_of_ids_are_paged_and_joined_in_the_order_asked(client: Client, http: HttpMock):
    ids = many_ids(76)
    first = ",".join(ids[:75])
    # The first batch is answered over two pages, in reverse order.
    backwards = [record(value) for value in reversed(ids[:75])]
    http.get(INSTRUMENTS, query={"ids": first}, json=page(*backwards[:40], link=PAGE_2))
    http.get(PAGE_2, json=page(*backwards[40:]))
    http.get(INSTRUMENTS, query={"ids": ids[75]}, json=page(None))

    found = run_routine(client, instruments_for_ids(client._state, [*ids, ids[3].upper()]))

    assert symbols(found) == [
        *(f"S{n:04}" for n in range(75)),
        NotFound(ids[75]),
        "S0003",
    ]
    assert requests_sent(http) == [{"ids": first}, {"cursor": "c2"}, {"ids": ids[75]}]


def test_a_failed_second_batch_of_ids_fails_the_whole_call(client: Client, http: HttpMock):
    ids = many_ids(76)
    http.get(INSTRUMENTS, query={"ids": ",".join(ids[:75])}, json=page(*map(record, ids[:75])))
    http.get(INSTRUMENTS, query={"ids": ids[75]}, status=500, json={})

    with pytest.raises(RequestRefusedError) as raised:
        run_routine(client, instruments_for_ids(client._state, ids))

    assert raised.value.status == 500
    assert len(http.calls) == 2


def test_a_record_whose_id_is_upper_case_matches_its_id(client: Client, http: HttpMock):
    http.get(INSTRUMENTS, query={"ids": AAPL_ID}, json=page({**aapl(), "id": AAPL_ID.upper()}))

    found = run_routine(client, instruments_for_ids(client._state, [AAPL_ID]))

    assert symbols(found) == ["AAPL"]


def test_instruments_for_no_ids_send_nothing(client: Client, http: HttpMock):
    assert run_routine(client, instruments_for_ids(client._state, [])) == []
    assert http.calls == []


@pytest.mark.parametrize(
    ("bad", "error"), [("not-an-id", ValueError), (42, TypeError)], ids=["form", "not-a-str"]
)
def test_a_bad_id_anywhere_is_refused_before_any_request(
    client: Client, http: HttpMock, bad: Any, error: type[Exception]
):
    with pytest.raises(error, match=r"^ids\[1\] "):
        run_routine(client, instruments_for_ids(client._state, [AAPL_ID, bad]))
    assert http.calls == []


def test_records_not_one_to_one_with_the_ids_raise(client: Client, http: HttpMock):
    http.get(INSTRUMENTS, query={"ids": f"{AAPL_ID},{MSFT_ID}"}, json=page(aapl()))

    with pytest.raises(
        UnexpectedResponseError,
        match=rf": the results don't match the values sent one to one; {re.escape(ANSWER_CLAUSE)}$",
    ) as raised:
        run_routine(client, instruments_for_ids(client._state, [AAPL_ID, MSFT_ID]))

    assert (raised.value.url, raised.value.status, raised.value.body) == (
        INSTRUMENTS,
        None,
        [aapl()],
    )


def test_a_record_for_an_id_not_asked_raises_naming_the_id_field(client: Client, http: HttpMock):
    http.get(INSTRUMENTS, query={"ids": AAPL_ID}, json=page(msft()))

    with pytest.raises(
        UnexpectedResponseError,
        match=rf": a result's id matches no value sent; {re.escape(ANSWER_CLAUSE)}$",
    ):
        run_routine(client, instruments_for_ids(client._state, [AAPL_ID]))


def test_a_failing_page_of_ids_raises(client: Client, http: HttpMock):
    http.get(INSTRUMENTS, query={"ids": AAPL_ID}, status=500, json={})

    with pytest.raises(RequestRefusedError):
        run_routine(client, instruments_for_ids(client._state, [AAPL_ID]))
