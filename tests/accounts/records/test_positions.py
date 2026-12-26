"""Positions as models, the default account's or the accounts given; and ``read_positions``.

Every case runs on ``Client`` and ``AsyncClient`` through the harness and asserts the exact
requests sent: the account listing, then one read per account. ``read_positions``, the seam
the holdings call, runs through the harness's ``run_routine``, so both drivers run it.
"""

import datetime
from collections.abc import Callable
from decimal import Decimal
from typing import Any

import pytest

from greenrobin_stocks import (
    Client,
    DefaultAccountError,
    RequestRefusedError,
    StockPosition,
    UnexpectedResponseError,
    UnreadableFieldError,
)
from greenrobin_stocks._accounts import _records
from greenrobin_stocks._accounts._selection import AccountsAsked
from greenrobin_stocks._models.base import build
from tests.accounts.records.support import (
    FIRST,
    LISTING_REQUEST,
    NUMBERS,
    POSITIONS,
    SECOND,
    THIRD,
    accounts,
    answer_listing,
    answer_pages,
    get,
    lettered,
    marked,
    open_positions,
    page_link,
    positions,
    renumbered,
    sent,
)
from tests.conftest import HttpMock
from tests.declared_keys import assert_kept_in_raw
from tests.harness import run_routine
from tests.support import ANSWER_CLAUSE, LETTERED, LETTERED_LOWER, REMOVED, edited

pytestmark = pytest.mark.unit

UPDATED = datetime.datetime(2026, 1, 2, 3, 4, 5, tzinfo=datetime.UTC)
OPEN = {"nonzero": "true"}
NO_QUERY: dict[str, str] = {}
SHARES_FIELDS = (
    "shares_available_for_exercise",
    "shares_available_for_sells",
    "shares_held_for_buys",
    "shares_held_for_sells",
    "shares_held_for_stock_grants",
    "shares_held_for_options_collateral",
    "shares_held_for_options_events",
    "shares_held_for_asset_transfer",
    "shares_pending_from_options_events",
    "shares_available_for_closing_short_position",
)
# (the argument, built afresh for each case; the error; the start of its message)
REFUSED = [
    pytest.param(lambda: "", ValueError, "account_number must be ", id="empty"),
    pytest.param(lambda: "../orders", ValueError, "account_number must be ", id="path"),
    pytest.param(lambda: "AB 12", ValueError, "account_number must be ", id="space"),
    pytest.param(lambda: 12345, TypeError, "account_number must be ", id="int"),
    pytest.param(lambda: {FIRST}, TypeError, "account_number must be ", id="set"),
    pytest.param(
        lambda: (n for n in [FIRST]), TypeError, "account_number must be ", id="generator"
    ),
    pytest.param(list, ValueError, "account_number must name ", id="empty-list"),
    pytest.param(lambda: [FIRST, 12], TypeError, "account_number[1] must be ", id="int-entry"),
    pytest.param(
        lambda: (FIRST, "../x"), ValueError, "account_number[1] must be ", id="malformed-entry"
    ),
]
NOT_ASKED = (
    "unexpected answer: GET https://api.robinhood.com/positions/: a position names no account, or "
    "an account not asked for"
)
# (method, the query every page request carries besides the number)
READS = [
    pytest.param(("get_all_positions", NO_QUERY), id="all"),
    pytest.param(("get_open_stock_positions", OPEN), id="open"),
]
Read = tuple[str, dict[str, str]]


def ids(result: list[StockPosition]) -> list[str | None]:
    return [position.instrument_id for position in result]


def answer_default(http: HttpMock, query: dict[str, str], *pages: list[dict[str, Any]]) -> None:
    """Register the listing, ``FIRST`` the default, and ``FIRST``'s positions on ``pages``."""
    answer_listing(http, accounts())
    answer_pages(http, POSITIONS, *pages, **query, account_number=FIRST)


# The default account, then the accounts given


def test_all_positions_read_the_default_accounts_after_the_listing(client: Client, http: HttpMock):
    entries = positions()
    answer_default(http, NO_QUERY, positions())

    result = client.get_all_positions()

    assert all(isinstance(position, StockPosition) for position in result)
    assert ids(result) == [entry["instrument_id"] for entry in entries]
    assert [position.quantity for position in result] == [
        Decimal(0),
        Decimal("1.55555555"),
        Decimal(0),
    ]
    assert sent(http) == [LISTING_REQUEST, get(POSITIONS, account_number=FIRST)]


def test_open_positions_send_nonzero_and_the_default(client: Client, http: HttpMock):
    answer_default(http, OPEN, open_positions())

    result = client.get_open_stock_positions()

    assert len(result) == 1
    assert result[0].quantity == Decimal("1.55555555")
    assert sent(http) == [LISTING_REQUEST, get(POSITIONS, **OPEN, account_number=FIRST)]


@pytest.mark.parametrize("read", READS)
def test_a_given_number_goes_on_every_page_request_after_the_listing(
    client: Client, http: HttpMock, read: Read
):
    method, query = read
    first, second, third = renumbered(positions(), SECOND)
    answer_listing(http, accounts())
    answer_pages(http, POSITIONS, [first], [second, third], **query, account_number=SECOND)

    result = getattr(client, method)(account_number=SECOND)

    assert ids(result) == [entry["instrument_id"] for entry in (first, second, third)]
    assert sent(http) == [
        LISTING_REQUEST,
        get(POSITIONS, **query, account_number=SECOND),
        get(POSITIONS, cursor="page2"),
    ]


@pytest.mark.parametrize("read", READS)
def test_a_list_reads_each_account_once_in_the_order_given(
    client: Client, http: HttpMock, read: Read
):
    method, query = read
    first, second, third = positions()
    answer_listing(http, accounts())
    answer_pages(http, POSITIONS, renumbered([first], THIRD), **query, account_number=THIRD)
    answer_pages(http, POSITIONS, [second, third], **query, account_number=FIRST)

    result = getattr(client, method)(account_number=[THIRD, FIRST, THIRD])

    assert ids(result) == [entry["instrument_id"] for entry in (first, second, third)]
    assert [position.account_number for position in result] == [THIRD, FIRST, FIRST]
    assert sent(http) == [
        LISTING_REQUEST,
        get(POSITIONS, **query, account_number=THIRD),
        get(POSITIONS, **query, account_number=FIRST),
    ]


@pytest.mark.parametrize("read", READS)
@pytest.mark.parametrize("given", [SECOND, [SECOND], (SECOND,)], ids=["str", "list", "tuple"])
def test_a_number_and_a_one_element_sequence_send_the_same_requests(
    client: Client, http: HttpMock, read: Read, given: object
):
    method, query = read
    answer_listing(http, accounts())
    answer_pages(http, POSITIONS, renumbered(positions(), SECOND), **query, account_number=SECOND)

    assert len(getattr(client, method)(account_number=given)) == len(positions())
    assert sent(http) == [LISTING_REQUEST, get(POSITIONS, **query, account_number=SECOND)]


@pytest.mark.parametrize("read", READS)
def test_a_number_in_another_letter_case_is_read_in_the_listings_spelling(
    client: Client, http: HttpMock, read: Read
):
    method, query = read
    answer_listing(http, lettered())
    held = renumbered(positions(), LETTERED_LOWER)
    answer_pages(http, POSITIONS, held, **query, account_number=LETTERED)

    result = getattr(client, method)(account_number=LETTERED_LOWER)

    assert ids(result) == [entry["instrument_id"] for entry in held]
    assert sent(http) == [LISTING_REQUEST, get(POSITIONS, **query, account_number=LETTERED)]


# Refusals: the argument's form before anything is sent, the listing's before any position


@pytest.mark.parametrize("read", READS)
@pytest.mark.parametrize(("value", "error", "message"), REFUSED)
def test_a_refused_argument_raises_and_sends_nothing(  # noqa: PLR0913, PLR0917 -- pytest fixtures and parameters
    client: Client,
    http: HttpMock,
    read: Read,
    value: Callable[[], object],
    error: type[Exception],
    message: str,
):
    method, _ = read

    with pytest.raises(error) as raised:
        getattr(client, method)(account_number=value())

    assert str(raised.value).startswith(message)
    assert http.calls == []


@pytest.mark.parametrize("read", READS)
@pytest.mark.parametrize(
    ("given", "name"),
    [
        pytest.param("900000009", "account_number", id="str"),
        pytest.param([FIRST, "900000009"], "account_number[1]", id="list"),
    ],
)
def test_an_unlisted_number_raises_naming_it_after_the_listing_only(
    client: Client, http: HttpMock, read: Read, given: object, name: str
):
    answer_listing(http, accounts())

    with pytest.raises(ValueError, match=r"isn't one of the accounts") as raised:
        getattr(client, read[0])(account_number=given)

    assert str(raised.value).startswith(f"{name} isn't one of the accounts")
    for number in (*NUMBERS, "900000009"):
        assert number not in str(raised.value)
    assert sent(http) == [LISTING_REQUEST]


@pytest.mark.parametrize("read", READS)
@pytest.mark.parametrize(
    "markers",
    [pytest.param((False, False, False), id="none"), pytest.param((True, True, False), id="two")],
)
def test_no_single_default_raises_after_the_listing_only(
    client: Client, http: HttpMock, read: Read, markers: tuple[bool, ...]
):
    answer_listing(http, marked(*markers))

    with pytest.raises(DefaultAccountError):
        getattr(client, read[0])()

    assert sent(http) == [LISTING_REQUEST]


# A position of an account not asked for, or naming none, raises


@pytest.mark.parametrize("read", READS)
@pytest.mark.parametrize(
    ("number", "given"),
    [
        pytest.param(SECOND, None, id="default-asked"),
        pytest.param(THIRD, [FIRST, SECOND], id="list-asked"),
        pytest.param(REMOVED, None, id="absent"),
        pytest.param(None, [FIRST], id="null"),
        pytest.param("", None, id="empty"),
    ],
)
def test_a_position_of_an_account_not_asked_for_or_naming_none_raises(
    client: Client, http: HttpMock, read: Read, number: object, given: object
):
    method, query = read
    first, second, third = positions()
    stray = edited(second, account_number=number)
    answer_listing(http, accounts())
    answer_pages(http, POSITIONS, [first, stray, third], **query, account_number=FIRST)
    answer_pages(http, POSITIONS, [], **query, account_number=SECOND)

    with pytest.raises(UnexpectedResponseError) as raised:
        getattr(client, method)(account_number=given)

    assert str(raised.value) == f"{NOT_ASKED}; {ANSWER_CLAUSE}"
    assert raised.value.status is None
    assert raised.value.body == stray
    assert sent(http) == [LISTING_REQUEST, get(POSITIONS, **query, account_number=FIRST)]


@pytest.mark.parametrize("read", READS)
def test_two_reads_answered_with_the_same_positions_raise_and_never_return_them_twice(
    client: Client, http: HttpMock, read: Read
):
    # GIVEN Robinhood ignoring the filter: both accounts' reads answer FIRST's positions
    method, query = read
    answer_listing(http, accounts())
    answer_pages(http, POSITIONS, positions(), **query, account_number=FIRST)
    answer_pages(http, POSITIONS, positions(), **query, account_number=SECOND)

    with pytest.raises(UnexpectedResponseError) as raised:
        getattr(client, method)(account_number=[FIRST, SECOND])

    assert str(raised.value) == f"{NOT_ASKED}; {ANSWER_CLAUSE}"
    assert raised.value.body == positions()[0]
    assert sent(http) == [
        LISTING_REQUEST,
        get(POSITIONS, **query, account_number=FIRST),
        get(POSITIONS, **query, account_number=SECOND),
    ]


@pytest.mark.parametrize("read", READS)
def test_a_failure_reading_the_second_account_raises_with_no_partial_list(
    client: Client, http: HttpMock, read: Read
):
    method, query = read
    answer_listing(http, accounts())
    answer_pages(http, POSITIONS, positions(), **query, account_number=FIRST)
    http.get(POSITIONS, query={**query, "account_number": SECOND}, status=500, json={})

    with pytest.raises(RequestRefusedError):
        getattr(client, method)(account_number=[FIRST, SECOND])

    assert sent(http)[-1] == get(POSITIONS, **query, account_number=SECOND)


# The model


def test_the_non_zero_position_reads_its_kinds(client: Client, http: HttpMock):
    entry = positions()[1]
    answer_default(http, NO_QUERY, positions())

    position = client.get_all_positions()[1]

    assert position.quantity == Decimal("1.55555555")
    for name in (
        "average_buy_price",
        "pending_average_buy_price",
        "intraday_average_buy_price",
        "intraday_quantity",
        *SHARES_FIELDS,
        "clearing_cost_basis",
    ):
        value = getattr(position, name)
        assert isinstance(value, Decimal), name
        assert value == Decimal(entry[name]), name
    assert position.instrument_id == "beefcafe-0000-4000-8000-000000000003"
    for name in ("instrument", "account", "url", "symbol", "account_number", "type"):
        assert getattr(position, name) == entry[name], name
    assert position.account_number == FIRST
    assert position.type == "long"
    assert position.has_selectable_lots is False
    assert position.custom_tax_lot_selection_eligible is True
    assert position.is_primary_account is True
    assert position.created_at == UPDATED
    assert position.updated_at == UPDATED
    assert position.clearing_average_cost == Decimal("0.64")
    assert position.avg_cost_affected_reason is None
    assert position.raw == entry


def test_a_fractional_liquidation_time_reads_as_a_timezone_aware_timestamp():
    entry = edited(positions()[1], fracs_liquidation_placed_at="2026-01-02T15:30:00.25-05:00")

    position = build(StockPosition, entry)

    assert position.fracs_liquidation_placed_at == datetime.datetime(
        2026, 1, 2, 15, 30, 0, 250000, tzinfo=datetime.timezone(datetime.timedelta(hours=-5))
    )


@pytest.mark.parametrize("empty", [REMOVED, None, ""], ids=["absent", "null", "empty"])
def test_a_fractional_liquidation_time_reads_none_when_absent_null_or_empty(empty: object):
    position = build(StockPosition, edited(positions()[1], fracs_liquidation_placed_at=empty))

    assert position.fracs_liquidation_placed_at is None


@pytest.mark.parametrize(
    "reason",
    [
        pytest.param(["made-up reason"], id="one"),
        pytest.param(["made-up reason", "another made-up reason"], id="two"),
        pytest.param([], id="empty"),
        pytest.param(None, id="null"),
    ],
)
def test_the_average_cost_reason_reads_as_the_list_sent(
    client: Client, http: HttpMock, reason: list[str] | None
):
    answer_default(http, OPEN, [edited(open_positions()[0], avg_cost_affected_reason=reason)])

    result = client.get_open_stock_positions()

    assert [position.avg_cost_affected_reason for position in result] == [reason]


def test_a_page_with_one_listed_reason_returns_every_position(client: Client, http: HttpMock):
    first, second, third = positions()
    edited(second, avg_cost_affected=True, avg_cost_affected_reason=["made-up reason"])
    answer_default(http, OPEN, [first, second, third])

    result = client.get_open_stock_positions()

    assert ids(result) == [entry["instrument_id"] for entry in (first, second, third)]
    assert [position.avg_cost_affected_reason for position in result] == [
        None,
        ["made-up reason"],
        None,
    ]


@pytest.mark.parametrize(
    "reason",
    [
        pytest.param("made-up reason", id="string"),
        pytest.param(1, id="number"),
        pytest.param(True, id="boolean"),
        pytest.param({"reason": "made-up reason"}, id="object"),
        pytest.param(["made-up reason", 1], id="number-item"),
        pytest.param([None], id="null-item"),
    ],
)
def test_an_average_cost_reason_not_a_list_of_strings_raises(
    client: Client, http: HttpMock, reason: object
):
    answer_default(http, OPEN, [edited(open_positions()[0], avg_cost_affected_reason=reason)])

    with pytest.raises(UnreadableFieldError) as raised:
        client.get_open_stock_positions()

    assert str(raised.value) == (
        f"StockPosition.avg_cost_affected_reason: expected a list of strings; {ANSWER_CLAUSE}"
    )


# Pages


@pytest.mark.parametrize("read", READS)
def test_two_pages_give_both_pages_positions_in_order(client: Client, http: HttpMock, read: Read):
    method, query = read
    first, second, third = positions()
    answer_default(http, query, [first, second], [third])

    result = getattr(client, method)()

    assert ids(result) == [entry["instrument_id"] for entry in (first, second, third)]
    assert sent(http) == [
        LISTING_REQUEST,
        get(POSITIONS, **query, account_number=FIRST),
        get(POSITIONS, cursor="page2"),
    ]


@pytest.mark.parametrize("read", READS)
@pytest.mark.parametrize(
    ("second_page", "error"),
    [
        pytest.param({"status": 500, "json": {}}, RequestRefusedError, id="failed"),
        pytest.param({"json": {"next": None}}, UnexpectedResponseError, id="no-results"),
    ],
)
def test_a_bad_second_page_raises_with_no_partial_list(
    client: Client,
    http: HttpMock,
    read: Read,
    second_page: dict[str, Any],
    error: type[Exception],
):
    method, query = read
    answer_listing(http, accounts())
    http.get(
        POSITIONS,
        query={**query, "account_number": FIRST},
        json={"next": page_link(POSITIONS), "results": positions()},
    )
    http.get(page_link(POSITIONS), **second_page)

    with pytest.raises(error):
        getattr(client, method)()

    assert len(http.calls) == 3


@pytest.mark.parametrize("read", READS)
def test_an_empty_results_gives_an_empty_list(client: Client, http: HttpMock, read: Read):
    method, query = read
    answer_default(http, query, [])

    assert getattr(client, method)() == []


# read_positions, the seam the holdings call, on both drivers


def test_read_positions_reads_each_account_asked_every_page(client: Client, http: HttpMock):
    first, second, _ = positions()
    answer_pages(http, POSITIONS, [first], [second], **OPEN, account_number=FIRST)
    asked = AccountsAsked(asked=(FIRST,), listed=())

    result = run_routine(client, _records.read_positions(client._state, asked, open_only=True))

    assert ids(result) == [first["instrument_id"], second["instrument_id"]]
    assert sent(http) == [
        get(POSITIONS, **OPEN, account_number=FIRST),
        get(POSITIONS, cursor="page2"),
    ]


@pytest.mark.parametrize(
    ("listed", "kept"),
    [pytest.param((), False, id="exact"), pytest.param((*NUMBERS, LETTERED), True, id="listed")],
)
def test_read_positions_matches_another_letter_case_only_against_a_listing(
    client: Client, http: HttpMock, listed: tuple[str, ...], kept: bool
):
    entry = edited(open_positions()[0], account_number=LETTERED_LOWER)
    answer_pages(http, POSITIONS, [entry], **OPEN, account_number=LETTERED)
    asked = AccountsAsked(asked=(LETTERED,), listed=listed)

    run = _records.read_positions(client._state, asked, open_only=True)

    if kept:
        assert [position.raw for position in run_routine(client, run)] == [entry]
    else:
        with pytest.raises(
            UnexpectedResponseError,
            match="a position names no account, or an account not asked for",
        ):
            run_routine(client, run)


def test_read_positions_raises_on_a_failed_page_with_no_list(client: Client, http: HttpMock):
    http.get(
        POSITIONS,
        query={**OPEN, "account_number": FIRST},
        json={"next": page_link(POSITIONS), "results": open_positions()},
    )
    http.get(page_link(POSITIONS), status=500, json={})
    asked = AccountsAsked(asked=(FIRST,), listed=())

    with pytest.raises(RequestRefusedError):
        run_routine(client, _records.read_positions(client._state, asked, open_only=True))


def test_a_positions_clearing_figures_stay_in_raw_named_in_the_docstring():
    sent = {
        "clearing_intraday_realized_gain_loss": None,
        "clearing_interday_net_proceeds": None,
        "clearing_interday_close_quantity": None,
    }

    assert_kept_in_raw(StockPosition, build(StockPosition, sent), sent)
