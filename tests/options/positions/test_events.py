"""``get_events`` on both clients: the accounts' events of one stock, kept locally.

Every case runs on ``Client`` and ``AsyncClient`` through the harness, and asserts the exact
requests sent: the account listing, the stock's instrument lookup, then every page of the
stock's events, read once whatever the number of accounts.
"""

import datetime
from decimal import Decimal
from typing import Any

import httpx2
import pytest

import greenrobin_stocks
from greenrobin_stocks import (
    Client,
    DefaultAccountError,
    IncompleteResponseError,
    LoginRequiredError,
    OptionEvent,
    RequestRefusedError,
    UnexpectedResponseError,
    UnknownSymbolError,
)
from tests.accounts.selection.support import ABSENT, edited
from tests.conftest import HttpMock
from tests.options.positions.fixtures import (
    ACCOUNT_A,
    ACCOUNT_B,
    ACCOUNTS,
    CAPTURED,
    EVENTS,
    EVENTS_REQUEST,
    INSTRUMENTS,
    LETTERED,
    LISTING_REQUEST,
    LOOKUP_REQUEST,
    answer_events,
    answer_listing,
    answer_lookup_of_aapl,
    event,
    listing,
    load,
    page,
    sent,
)

pytestmark = pytest.mark.unit

UTC = datetime.UTC
SECOND_PAGE = f"{EVENTS}?cursor=e2"
READ = [LISTING_REQUEST, LOOKUP_REQUEST, EVENTS_REQUEST]
UNLISTED = "isn't one of the accounts Robinhood lists for this login"


def answer_read(http: HttpMock, *events: dict[str, Any], **reply: Any) -> None:
    """Answer the listing, the lookup, then one events page holding ``events``."""
    answer_listing(http)
    answer_lookup_of_aapl(http)
    answer_events(http, **(reply or {"json": page(*events)}))


# Which events are kept, and in which order


def test_without_account_number_only_the_default_accounts_events_are_kept(
    client: Client, http: HttpMock
):
    first, second = event(CAPTURED, 1), event(CAPTURED, 2)
    answer_read(http, event(ACCOUNT_A, 3), first, event(ACCOUNT_B, 4), second)

    found = client.get_events("AAPL")

    assert [item.raw for item in found] == [first, second]
    assert sent(http) == READ


def test_a_sequence_keeps_those_accounts_events_in_the_order_given(client: Client, http: HttpMock):
    a1, b1, a2, b2 = (
        event(ACCOUNT_A, 1),
        event(ACCOUNT_B, 2),
        event(ACCOUNT_A, 3),
        event(ACCOUNT_B, 4),
    )
    answer_read(http, a1, b1, event(CAPTURED, 5), a2, b2)

    found = client.get_events("AAPL", account_number=[ACCOUNT_B, ACCOUNT_A])

    assert [item.raw for item in found] == [b1, b2, a1, a2]
    assert sent(http) == READ


def test_an_event_spelling_a_listed_number_in_another_case_sorts_with_that_account(
    client: Client, http: HttpMock
):
    a1, a2 = event(ACCOUNT_A, 1), event(ACCOUNT_A, 2)
    lower, exact = event(LETTERED.lower(), 3), event(LETTERED, 4)
    answer_listing(http, listing(CAPTURED, ACCOUNT_A, LETTERED))
    answer_lookup_of_aapl(http)
    answer_events(http, json=page(a1, lower, a2, exact))

    found = client.get_events("AAPL", account_number=(LETTERED, ACCOUNT_A))

    assert [item.raw for item in found] == [lower, exact, a1, a2]


def test_an_event_of_one_of_two_numbers_differing_only_in_case_isnt_the_other(
    client: Client, http: HttpMock
):
    kept = event(LETTERED, 1)
    answer_listing(http, listing(CAPTURED, LETTERED, LETTERED.lower()))
    answer_lookup_of_aapl(http)
    answer_events(http, json=page(event(LETTERED.lower(), 2), kept))

    found = client.get_events("AAPL", account_number=LETTERED)

    assert [item.raw for item in found] == [kept]


def test_one_events_read_serves_every_account_every_page(client: Client, http: HttpMock):
    first, second = event(ACCOUNT_A, 1), event(CAPTURED, 2)
    answer_listing(http)
    answer_lookup_of_aapl(http)
    answer_events(http, json=page(first, link=SECOND_PAGE))
    http.get(SECOND_PAGE, json=page(second))

    found = client.get_events("AAPL", account_number=[CAPTURED, ACCOUNT_A, ACCOUNT_B])

    assert [item.raw for item in found] == [second, first]
    assert sent(http) == [*READ, ("GET", EVENTS, {"cursor": "e2"})]


def test_an_empty_events_answer_is_an_empty_list(client: Client, http: HttpMock):
    answer_read(http, json=load("get_events", 2))

    assert client.get_events("aapl") == []
    assert sent(http) == READ


def test_an_event_reads_as_a_model_with_its_kinds(client: Client, http: HttpMock):
    payload = event()
    answer_read(http, payload)

    [found] = client.get_events("AAPL")

    assert isinstance(found, OptionEvent)
    assert found.quantity == Decimal("1.0000")
    assert found.total_cash_amount == Decimal("12255.5500")
    assert found.underlying_price == Decimal("122.5555")
    assert found.event_date == datetime.date(2026, 1, 2)
    assert found.created_at == datetime.datetime(2026, 1, 2, 3, 4, 5, 123456, tzinfo=UTC)
    assert found.updated_at == datetime.datetime(2026, 1, 2, 3, 4, 5, tzinfo=UTC)
    assert (found.type, found.state, found.direction) == ("assignment", "confirmed", "credit")
    assert found.id == payload["id"]
    assert found.chain_id == payload["chain_id"]
    assert (found.account, found.option, found.position) == (
        payload["account"],
        payload["option"],
        payload["position"],
    )
    assert found.raw["cash_component"] is None
    assert found.raw["equity_components"] == payload["equity_components"]


# An event whose account isn't an account URL raises, on every path


@pytest.mark.parametrize(
    "account",
    [
        ABSENT,
        None,
        "",
        f"{ACCOUNTS}5111-1111/",
        f"{ACCOUNTS}",
        "https://api.robinhood.com/positions/511111111/",
        "http://[::1",
    ],
    ids=["absent", "null", "empty", "bad-number", "no-number", "not-accounts", "unparsable"],
)
@pytest.mark.parametrize("given", [None, [ACCOUNT_A, ACCOUNT_B]], ids=["default", "sequence"])
def test_an_event_whose_account_isnt_an_account_url_raises(
    client: Client, http: HttpMock, account: object, given: list[str] | None
):
    stray = edited(event(ACCOUNT_B, 2), account=account)
    answer_read(http, event(CAPTURED, 1), event(ACCOUNT_A, 3), stray)

    with pytest.raises(UnexpectedResponseError) as raised:
        client.get_events("AAPL", account_number=given)

    error = raised.value
    assert (error.method, error.url, error.status, error.body) == ("GET", EVENTS, None, stray)
    assert str(error).endswith(": an event's account isn't an account URL")
    assert sent(http) == READ


# Checked before anything is sent


@pytest.mark.parametrize(
    "case",
    [
        (5, TypeError, "symbol must be a str, not int"),
        ("  ", ValueError, "symbol is empty after trimming"),
    ],
    ids=["not-a-str", "blank"],
)
@pytest.mark.parametrize("given", [None, ACCOUNT_A])
def test_a_bad_symbol_raises_before_any_request(
    client: Client, http: HttpMock, case: tuple[object, type[Exception], str], given: object
):
    symbol, error, message = case
    with pytest.raises(error) as raised:
        client.get_events(symbol, account_number=given)  # pyright: ignore[reportArgumentType]

    assert str(raised.value) == message
    assert http.calls == []


@pytest.mark.parametrize(
    ("value", "error", "message"),
    [
        ("a/b", ValueError, "account_number must be a non-empty string of ASCII letters and"),
        (
            5,
            TypeError,
            "account_number must be a string of ASCII letters and digits, or a sequence",
        ),
        ({ACCOUNT_A}, TypeError, "account_number must be a string of ASCII letters and digits, "),
        ([], ValueError, "account_number must name at least one account when it is a sequence"),
        (
            [ACCOUNT_A, "a/b"],
            ValueError,
            r"account_number\[1\] must be a non-empty string of ASCII letters and digits only$",
        ),
    ],
    ids=["str", "int", "set", "empty-list", "entry"],
)
def test_a_refused_account_number_raises_before_any_request(
    client: Client, http: HttpMock, value: object, error: type[Exception], message: str
):
    with pytest.raises(error, match=f"^{message}"):
        client.get_events("AAPL", account_number=value)  # pyright: ignore[reportArgumentType]

    assert http.calls == []


def test_a_client_not_logged_in_raises_naming_get_events_with_no_request(
    logged_out_client: Client, http: HttpMock
):
    with pytest.raises(LoginRequiredError, match=r"^get_events "):
        logged_out_client.get_events("AAPL")

    assert http.calls == []


# Refused after the listing alone


@pytest.mark.parametrize(
    ("value", "label"),
    [("599999999", "account_number"), ([ACCOUNT_A, "599999999"], r"account_number\[1\]")],
    ids=["str", "list"],
)
def test_an_unlisted_number_raises_after_the_listing_alone(
    client: Client, http: HttpMock, value: object, label: str
):
    answer_listing(http)

    with pytest.raises(ValueError, match=f"^{label} {UNLISTED}$"):
        client.get_events("AAPL", account_number=value)  # pyright: ignore[reportArgumentType]

    assert sent(http) == [LISTING_REQUEST]


def test_without_a_marked_default_it_raises_after_the_listing_alone(client: Client, http: HttpMock):
    answer_listing(http, [edited(entry, is_default=False) for entry in listing()])

    with pytest.raises(DefaultAccountError):
        client.get_events("AAPL")

    assert sent(http) == [LISTING_REQUEST]


# The lookup's failures


def test_an_unknown_symbol_raises_after_the_listing_and_the_lookup(client: Client, http: HttpMock):
    answer_listing(http)
    http.get(INSTRUMENTS, query={"symbol": "ZZZZ"}, json=load("get_events", 2))

    with pytest.raises(UnknownSymbolError) as raised:
        client.get_events("zzzz")

    assert raised.value.symbol == "ZZZZ"
    assert sent(http) == [LISTING_REQUEST, ("GET", INSTRUMENTS, {"symbol": "ZZZZ"})]


def test_an_instrument_without_an_id_raises_naming_the_symbol(client: Client, http: HttpMock):
    lookup = load("get_events", 1)
    del lookup["results"][0]["id"]
    answer_listing(http)
    answer_lookup_of_aapl(http, json=lookup)

    with pytest.raises(IncompleteResponseError) as raised:
        client.get_events("AAPL")

    assert (raised.value.field, raised.value.subject) == ("id", "AAPL")
    assert sent(http) == [LISTING_REQUEST, LOOKUP_REQUEST]


def test_the_symbol_is_sent_trimmed_and_upper_cased(client: Client, http: HttpMock):
    answer_read(http, event())

    client.get_events(" aapl ")

    assert sent(http) == READ


# A failure at any request raises the request path's exception


FAILURES: list[tuple[dict[str, Any], type[Exception]]] = [
    ({"status": 500, "json": {"detail": "x"}}, greenrobin_stocks.RequestRefusedError),
    ({"status": 404, "json": {"detail": "x"}}, greenrobin_stocks.RequestRefusedError),
    ({"body": httpx2.ReadTimeout("synthetic")}, greenrobin_stocks.RequestTimeoutError),
    ({"body": "not json"}, greenrobin_stocks.UnexpectedResponseError),
]
FAILURE_IDS = ["500", "404", "timeout", "not-json"]


@pytest.mark.parametrize(("reply", "error"), FAILURES, ids=FAILURE_IDS)
def test_a_failing_events_read_raises(
    client: Client, http: HttpMock, reply: dict[str, Any], error: type[Exception]
):
    answer_read(http, **reply)

    with pytest.raises(Exception) as raised:  # noqa: PT011 -- the class is checked exactly
        client.get_events("AAPL")

    assert type(raised.value) is error


@pytest.mark.parametrize(("reply", "error"), FAILURES, ids=FAILURE_IDS)
def test_a_failing_lookup_raises_with_no_events_read(
    client: Client, http: HttpMock, reply: dict[str, Any], error: type[Exception]
):
    answer_listing(http)
    answer_lookup_of_aapl(http, **reply)

    with pytest.raises(Exception) as raised:  # noqa: PT011 -- the class is checked exactly
        client.get_events("AAPL")

    assert type(raised.value) is error
    assert sent(http) == [LISTING_REQUEST, LOOKUP_REQUEST]


def test_a_failing_later_page_raises(client: Client, http: HttpMock):
    answer_read(http, json=page(event(), link=SECOND_PAGE))
    http.get(SECOND_PAGE, status=500, json={"detail": "x"})

    with pytest.raises(RequestRefusedError) as raised:
        client.get_events("AAPL")

    assert raised.value.status == 500


def test_a_repeated_call_sends_its_requests_again(client: Client, http: HttpMock):
    answer_read(http, event())

    first = client.get_events("AAPL")
    again = client.get_events("AAPL")

    assert sent(http) == READ * 2
    assert first is not again
