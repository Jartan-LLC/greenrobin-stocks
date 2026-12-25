"""Futures contract lookups and listing.

Payloads keep the shapes of Robinhood's contract lookup and contract listing answers
(``tests/futures/fixtures/futures_payloads.py``). Every case runs on both clients.
"""

import datetime
import re
from collections.abc import Callable
from decimal import Decimal
from typing import Any, cast

import httpx2
import pytest

from greenrobin_stocks import (
    AsyncClient,
    Client,
    FuturesContract,
    IncompleteResponseError,
    RequestFailedError,
    RequestRefusedError,
    UnexpectedResponseError,
    UnknownContractError,
    UnreadableFieldError,
)
from greenrobin_stocks._futures._reads.futures_routines import (
    read_futures_contract,
    read_futures_contract_by_id,
)
from tests.conftest import HttpMock
from tests.futures.fixtures.futures_payloads import (
    CONTRACT_BY_SYMBOL_URL,
    CONTRACT_ID,
    CONTRACTS_URL,
    HEADER,
    PRODUCT_ID,
    SECOND_ID,
    THIRD_ID,
    contract,
    contract_by_id_url,
    contracts_page,
    lookup_answer,
)
from tests.futures.support import (
    FAILURES,
    Failure,
    assert_not_logged_instead,
    on_client,
    sent_header,
    sent_query,
    sent_requests,
    watch_logs,
)
from tests.harness import build_client, run_routine
from tests.support import REMOVED

pytestmark = pytest.mark.unit

ID_URL = contract_by_id_url(CONTRACT_ID)


def _assert_contract(found: FuturesContract, sent: dict[str, Any]) -> None:
    assert isinstance(found, FuturesContract)
    assert found.raw == sent
    assert (found.id, found.product_id) == (CONTRACT_ID, PRODUCT_ID)
    assert (found.symbol, found.display_symbol) == ("/ESZ26:XCME", "/ESZ26")
    assert found.description == "Synthetic E-mini contract"
    assert (found.expiration_mmy, found.tradability, found.state) == (
        "202612",
        "FUTURES_TRADABILITY_TRADABLE",
        "FUTURES_STATE_ACTIVE",
    )
    assert found.raw["syntheticExtra"] == "kept in raw"


# A lookup by symbol, and by id, returns the contract model


def test_a_lookup_by_symbol_reads_the_result_as_a_contract(client: Client, http: HttpMock):
    sent = lookup_answer()
    http.get(CONTRACT_BY_SYMBOL_URL, query={}, json=sent)

    found = client.get_futures_contract(" esz26 ")

    _assert_contract(found, sent["result"])
    assert sent_requests(http) == [("GET", CONTRACT_BY_SYMBOL_URL)]
    assert sent_header(http, HEADER[0]) == [HEADER[1]]


def test_a_lookup_by_id_reads_the_bare_answer_as_a_contract(client: Client, http: HttpMock):
    sent = contract()
    http.get(ID_URL, query={}, json=sent)

    found = client.get_futures_contract_by_id(f" {CONTRACT_ID.upper()} ")

    _assert_contract(found, sent)
    assert sent_requests(http) == [("GET", ID_URL)]
    assert sent_header(http, HEADER[0]) == [HEADER[1]]


# Exact numbers, dates and the time of day


def test_the_multiplier_dates_and_time_of_day_read_exactly(client: Client, http: HttpMock):
    http.get(CONTRACT_BY_SYMBOL_URL, json=lookup_answer(multiplier="0.000001"))

    found = client.get_futures_contract("ESZ26")

    assert found.multiplier == Decimal("0.000001")
    assert cast("Decimal", found.multiplier).as_tuple() == Decimal("0.000001").as_tuple()
    assert found.expiration == datetime.date(2026, 12, 18)
    assert found.settlement_date == datetime.date(2026, 12, 18)
    assert found.customer_last_close_date == datetime.date(2026, 12, 17)
    assert found.first_trade_date == datetime.date(2025, 9, 19)
    assert found.settlement_start_time == datetime.time(8, 30)


# The settlement start is a time of day with no date or zone, as Robinhood sends it

CONTRACT_READS: list[Any] = [
    pytest.param(on_client(lambda c: c.get_futures_contract("ESZ26")), id="by-symbol"),
    pytest.param(on_client(lambda c: c.get_futures_contract_by_id(CONTRACT_ID)), id="by-id"),
    pytest.param(
        on_client(lambda c: c.get_futures_contracts(product_ids=PRODUCT_ID)[0]), id="listing"
    ),
]


@pytest.mark.parametrize("read", CONTRACT_READS)
@pytest.mark.parametrize(
    ("sent", "expected"),
    [
        ("08:30", datetime.time(8, 30)),
        ("16:15:45", datetime.time(16, 15, 45)),
        (None, None),
    ],
    ids=["hh-mm", "hh-mm-ss", "null"],
)
def test_the_settlement_start_reads_as_a_time_of_day(
    client: Client,
    http: HttpMock,
    read: Callable[[Client], object],
    sent: str | None,
    expected: datetime.time | None,
):
    record = contract(settlementStartTime=sent)
    http.get(CONTRACT_BY_SYMBOL_URL, json={"result": record})
    http.get(ID_URL, json=record)
    http.get(CONTRACTS_URL, json=contracts_page(record))

    found = cast("FuturesContract", read(client))

    _assert_contract(found, record)
    assert found.settlement_start_time == expected


@pytest.mark.parametrize(
    "value",
    [
        "8:30",
        "24:00",
        "08:60",
        "08:30:60",
        "08:30:00.5",
        "08:30Z",
        "0830",
        "\uff10\uff18:\uff13\uff10",
        "2026-12-18T14:30:00Z",
        830,
    ],
    ids=[
        "one-digit-hour",
        "hour-24",
        "minute-60",
        "second-60",
        "fraction",
        "zone",
        "no-colon",
        "fullwidth-digits",
        "timestamp",
        "number",
    ],
)
def test_a_settlement_start_that_isnt_a_time_of_day_raises(
    client: Client, http: HttpMock, value: object
):
    http.get(CONTRACT_BY_SYMBOL_URL, json=lookup_answer(settlementStartTime=value))

    with pytest.raises(UnreadableFieldError, match=r"^FuturesContract\.settlement_start_time: "):
        client.get_futures_contract("ESZ26")


# The lookup routines, driven as the futures orders drive them


def test_the_lookup_routines_return_the_contract(client: Client, http: HttpMock):
    http.get(CONTRACT_BY_SYMBOL_URL, json=lookup_answer())
    http.get(ID_URL, json=contract())

    by_symbol = run_routine(client, read_futures_contract(client._state, "ESZ26"))
    by_id = run_routine(client, read_futures_contract_by_id(client._state, CONTRACT_ID))

    assert isinstance(by_symbol, FuturesContract)
    assert isinstance(by_id, FuturesContract)
    assert (by_symbol.id, by_id.id) == (CONTRACT_ID, CONTRACT_ID)


# An unknown contract raises, naming what was asked

UNKNOWN_SYMBOL_ANSWERS: list[Any] = [
    pytest.param({"status": 404, "json": {"detail": "Not found."}}, id="404"),
    pytest.param({"json": {"result": None}}, id="null-result"),
    pytest.param({"json": {}}, id="no-result"),
    pytest.param({"json": {"result": {}}}, id="empty-result"),
]


@pytest.mark.parametrize("reply", UNKNOWN_SYMBOL_ANSWERS)
def test_an_unknown_symbol_raises_naming_it(client: Client, http: HttpMock, reply: dict[str, Any]):
    http.get(CONTRACT_BY_SYMBOL_URL, **reply)

    with pytest.raises(UnknownContractError, match=r"^no futures contract has the symbol 'ESZ26'$"):
        client.get_futures_contract("esz26")


def test_a_404_lookup_chains_the_refusal(client: Client, http: HttpMock):
    http.get(ID_URL, status=404, json={"detail": "Not found."})

    with pytest.raises(UnknownContractError) as raised:
        client.get_futures_contract_by_id(CONTRACT_ID)

    error = raised.value
    assert (error.product, error.symbol, error.contract_id) == ("futures", None, CONTRACT_ID)
    assert isinstance(error.__cause__, RequestRefusedError)
    assert error.__cause__.status == 404


def test_a_lookup_by_id_answered_with_no_contract_raises(client: Client, http: HttpMock):
    http.get(ID_URL, json={})

    with pytest.raises(UnknownContractError, match=r"^no futures contract has the id "):
        client.get_futures_contract_by_id(CONTRACT_ID)


# A contract found with no id raises IncompleteResponseError, naming what was asked

NO_ID_LOOKUPS: list[Any] = [
    pytest.param(on_client(lambda c: c.get_futures_contract("esz26")), "ESZ26", id="by-symbol"),
    pytest.param(
        on_client(lambda c: c.get_futures_contract_by_id(CONTRACT_ID)), CONTRACT_ID, id="by-id"
    ),
    pytest.param(on_client(lambda c: c.get_futures_quote("esz26")), "ESZ26", id="quote"),
]


@pytest.mark.parametrize(("call", "subject"), NO_ID_LOOKUPS)
@pytest.mark.parametrize("missing", [None, "", REMOVED], ids=["null-id", "empty-id", "no-id"])
def test_a_contract_found_with_no_id_raises_incomplete(
    client: Client, http: HttpMock, call: Callable[[Client], object], subject: str, missing: object
):
    record = contract(id=missing)
    http.get(CONTRACT_BY_SYMBOL_URL, json={"result": record})
    http.get(ID_URL, json=record)

    with pytest.raises(IncompleteResponseError) as raised:
        call(client)

    error = raised.value
    assert not isinstance(error, RequestFailedError)
    assert (error.field, error.subject) == ("id", subject)
    assert len(http.calls) == 1


MALFORMED: list[Any] = [
    pytest.param(
        on_client(lambda c: c.get_futures_contract("ESZ26")),
        [],
        "the answer isn't an object",
        id="symbol-list",
    ),
    pytest.param(
        on_client(lambda c: c.get_futures_contract("ESZ26")),
        {"result": []},
        "the answer holds no contract",
        id="symbol-result",
    ),
    pytest.param(
        on_client(lambda c: c.get_futures_contract_by_id(CONTRACT_ID)),
        [],
        "the answer holds no contract",
        id="id-list",
    ),
]


@pytest.mark.parametrize(("call", "answer", "reason"), MALFORMED)
def test_a_lookup_answer_that_isnt_an_object_raises_as_malformed(
    client: Client, http: HttpMock, call: Callable[[Client], object], answer: object, reason: str
):
    http.get(CONTRACT_BY_SYMBOL_URL, json=answer)
    http.get(ID_URL, json=answer)

    with pytest.raises(UnexpectedResponseError, match=f": {reason}$"):
        call(client)


# An identifier is refused before any request


def _shown(value: str) -> str:
    """The refused symbol as its message shows it, escaped for a pattern."""
    return re.escape(repr(value))


REFUSED: list[Any] = [
    pytest.param(5, TypeError, r"^symbol must be a str, not int$", id="int"),
    pytest.param(None, TypeError, r"^symbol must be a str, not NoneType$", id="none"),
    pytest.param("  ", ValueError, r"^symbol must not be empty or blank$", id="blank"),
    *(
        pytest.param(
            f"ES{c}Z26",
            ValueError,
            rf"^symbol must hold none of / \? # , % \\, not {_shown(f'ES{c}Z26')}$",
            id=c,
        )
        for c in "/?#,%\\"
    ),
    *(
        pytest.param(
            f"ES{c}Z26",
            ValueError,
            rf"^symbol must hold no whitespace or control character, not {_shown(f'ES{c}Z26')}$",
            id=name,
        )
        for c, name in (("\n", "newline"), ("\t", "tab"), (" ", "space"), ("\0", "nul"))
    ),
    *(
        pytest.param(dots, ValueError, r"^symbol must not be '\.' or '\.\.'$", id=dots)
        for dots in (".", " .. ")
    ),
]


@pytest.mark.parametrize(("value", "error", "message"), REFUSED)
def test_a_bad_symbol_is_refused_before_sending(
    client: Client, http: HttpMock, value: Any, error: type[Exception], message: str
):
    with pytest.raises(error, match=message):
        client.get_futures_contract(value)

    assert http.calls == []


class _ReprRaises(str):
    """A ``str`` whose own ``__repr__`` raises."""

    __slots__ = ()

    def __repr__(self) -> str:
        raise RuntimeError


def test_a_refused_symbol_is_shown_by_its_text_not_its_own_repr(client: Client, http: HttpMock):
    with pytest.raises(ValueError, match=r"^symbol must hold none of / \? # , % \\, not 'ES/Z26'$"):
        client.get_futures_contract(_ReprRaises("ES/Z26"))

    assert http.calls == []


@pytest.mark.parametrize(
    ("value", "error"),
    [
        (5, TypeError),
        ("", ValueError),
        (f"{CONTRACT_ID}/x", ValueError),
        ("..", ValueError),
        ("%2e%2e", ValueError),
        ("a\\b", ValueError),
        ("a\nb", ValueError),
        ("a\tb", ValueError),
        ("a b", ValueError),
        ("a\0b", ValueError),
    ],
    ids=[
        "int",
        "empty",
        "slash",
        "dot-dot",
        "encoded-dot-dot",
        "backslash",
        "newline",
        "tab",
        "space",
        "nul",
    ],
)
def test_a_bad_id_is_refused_before_sending(
    client: Client, http: HttpMock, value: Any, error: type[Exception]
):
    with pytest.raises(error, match=r"^contract_id "):
        client.get_futures_contract_by_id(value)

    assert http.calls == []


# The listing, by contract ids and by product ids, from every page


def test_the_listing_by_contract_ids_sends_them_comma_separated(client: Client, http: HttpMock):
    http.get(
        CONTRACTS_URL,
        query={"contractIds": f"{CONTRACT_ID},{SECOND_ID}"},
        json=contracts_page(contract(), contract(id=SECOND_ID)),
    )

    found = client.get_futures_contracts(contract_ids=[CONTRACT_ID, SECOND_ID.upper(), CONTRACT_ID])

    assert [c.id for c in found] == [CONTRACT_ID, SECOND_ID]
    assert all(isinstance(c, FuturesContract) for c in found)
    assert sent_header(http, HEADER[0]) == [HEADER[1]]


def test_the_listing_reads_every_page_in_order(client: Client, http: HttpMock):
    link = f"{CONTRACTS_URL}?productIds={PRODUCT_ID}&cursor=2"
    http.get(
        CONTRACTS_URL,
        query={"productIds": PRODUCT_ID},
        json=contracts_page(contract(), contract(id=SECOND_ID), next_link=link),
    )
    http.get(link, json=contracts_page(contract(id=THIRD_ID)))

    found = client.get_futures_contracts(product_ids=PRODUCT_ID)

    assert [c.id for c in found] == [CONTRACT_ID, SECOND_ID, THIRD_ID]
    assert sent_query(http, 1) == {"productIds": PRODUCT_ID, "cursor": "2"}
    assert sent_header(http, HEADER[0]) == [HEADER[1], HEADER[1]]


# Criteria nothing matches return []


def test_criteria_nothing_matches_return_an_empty_list(client: Client, http: HttpMock):
    http.get(CONTRACTS_URL, query={"productIds": PRODUCT_ID}, json=contracts_page())

    assert client.get_futures_contracts(product_ids=PRODUCT_ID) == []
    assert len(http.calls) == 1


@pytest.mark.parametrize(
    "arguments",
    [
        pytest.param({"contract_ids": []}, id="contract-ids"),
        pytest.param({"product_ids": ()}, id="product-ids"),
    ],
)
def test_a_criterion_holding_no_id_returns_an_empty_list_and_sends_nothing(
    client: Client, http: HttpMock, arguments: dict[str, Any]
):
    assert client.get_futures_contracts(**arguments) == []
    assert http.calls == []


# The listing takes exactly one criterion; an empty one counts as given


@pytest.mark.parametrize(
    "arguments",
    [
        pytest.param({}, id="neither"),
        pytest.param({"contract_ids": CONTRACT_ID, "product_ids": [PRODUCT_ID]}, id="both"),
        pytest.param({"contract_ids": [], "product_ids": PRODUCT_ID}, id="empty-contract-ids"),
        pytest.param({"contract_ids": CONTRACT_ID, "product_ids": ()}, id="empty-product-ids"),
        pytest.param({"contract_ids": [], "product_ids": ()}, id="both-empty"),
        pytest.param({"contract_ids": 5, "product_ids": PRODUCT_ID}, id="both-one-malformed"),
    ],
)
def test_the_listing_refuses_anything_but_one_criterion_before_sending(
    client: Client, http: HttpMock, arguments: dict[str, Any]
):
    # Served, so a call that sends gets an answer and only the refusal raises.
    http.get(CONTRACTS_URL, json=contracts_page(contract()))

    with pytest.raises(TypeError, match=r"^give exactly one of contract_ids and product_ids$"):
        client.get_futures_contracts(**arguments)

    assert http.calls == []


@pytest.mark.parametrize(
    ("arguments", "error", "message"),
    [
        ({"contract_ids": 5}, TypeError, r"^contract_ids must be a str or an iterable of str"),
        ({"product_ids": [PRODUCT_ID, 5]}, TypeError, r"^product_ids\[1\] must be a str"),
        ({"product_ids": [" "]}, ValueError, r"^product_ids\[0\] must not be empty or blank$"),
    ],
    ids=["not-iterable", "item", "blank-item"],
)
def test_a_bad_criterion_is_refused_before_sending(
    client: Client,
    http: HttpMock,
    arguments: dict[str, Any],
    error: type[Exception],
    message: str,
):
    with pytest.raises(error, match=message):
        client.get_futures_contracts(**arguments)

    assert http.calls == []


# A later page that fails raises, never the pages read


@pytest.mark.parametrize("failure", FAILURES)
def test_a_failing_later_page_raises(
    client: Client, http: HttpMock, caplog: pytest.LogCaptureFixture, failure: Failure
):
    reply, expected = failure
    watch_logs(caplog)
    link = f"{CONTRACTS_URL}?productIds={PRODUCT_ID}&cursor=2"
    http.get(
        CONTRACTS_URL,
        query={"productIds": PRODUCT_ID},
        json=contracts_page(contract(), next_link=link),
    )
    http.get(link, **reply)

    with pytest.raises(expected):
        client.get_futures_contracts(product_ids=PRODUCT_ID)

    assert len(http.calls) == 2
    assert_not_logged_instead(caplog)


# A failed lookup raises the request path's exception; a bad value names its field

LOOKUPS: list[Any] = [
    pytest.param(on_client(lambda c: c.get_futures_contract("ESZ26")), id="by-symbol"),
    pytest.param(on_client(lambda c: c.get_futures_contract_by_id(CONTRACT_ID)), id="by-id"),
]


@pytest.mark.parametrize("call", LOOKUPS)
@pytest.mark.parametrize("failure", FAILURES)
def test_a_failed_lookup_raises(
    client: Client,
    http: HttpMock,
    caplog: pytest.LogCaptureFixture,
    call: Callable[[Client], object],
    failure: Failure,
):
    reply, expected = failure
    watch_logs(caplog)
    http.get(CONTRACT_BY_SYMBOL_URL, **reply)
    http.get(ID_URL, **reply)

    with pytest.raises(expected) as raised:
        call(client)

    if "status" in reply:
        assert raised.value.status == reply["status"]
    assert_not_logged_instead(caplog)


@pytest.mark.parametrize(
    ("key", "field", "value"),
    [
        ("multiplier", "multiplier", "fifty"),
        ("expiration", "expiration", "2026-13-01"),
        ("productId", "product_id", "not-a-uuid"),
    ],
)
def test_an_unreadable_value_raises_naming_its_field(
    client: Client, http: HttpMock, key: str, field: str, value: str
):
    http.get(CONTRACT_BY_SYMBOL_URL, json=lookup_answer(**{key: value}))

    with pytest.raises(UnreadableFieldError, match=rf"^FuturesContract\.{field}: "):
        client.get_futures_contract("ESZ26")


def test_an_absent_field_reads_none(client: Client, http: HttpMock):
    http.get(CONTRACT_BY_SYMBOL_URL, json=lookup_answer(multiplier=REMOVED, settlementDate=""))

    found = client.get_futures_contract("ESZ26")

    assert (found.multiplier, found.settlement_date) == (None, None)


# Nothing is remembered; each call asks again


def test_a_lookup_asks_again_after_a_success_and_after_a_failure(client: Client, http: HttpMock):
    http.get(CONTRACT_BY_SYMBOL_URL, status=404, json={})
    http.get(CONTRACT_BY_SYMBOL_URL, json=lookup_answer())
    http.get(CONTRACT_BY_SYMBOL_URL, json=lookup_answer(id=SECOND_ID))

    with pytest.raises(UnknownContractError):
        client.get_futures_contract("ESZ26")
    first = client.get_futures_contract("ESZ26")
    second = client.get_futures_contract("ESZ26")

    assert (first.id, second.id) == (CONTRACT_ID, SECOND_ID)
    assert len(http.calls) == 3


def test_two_clients_never_share_an_answer(
    http: HttpMock, harness_clients: tuple[type[Client], type[AsyncClient]]
):
    http.get(CONTRACT_BY_SYMBOL_URL, json=lookup_answer())
    sync_cls, _ = harness_clients
    clients = [build_client(sync_cls, handler=http.handle) for _ in range(2)]

    try:
        assert [c.get_futures_contract("ESZ26").id for c in clients] == [CONTRACT_ID] * 2
    finally:
        for c in clients:
            cast("httpx2.Client", c._state.http).close()

    assert len(http.calls) == 2
