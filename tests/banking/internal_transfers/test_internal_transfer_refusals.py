"""A transfer between accounts refuses, naming the side, before sending anything that moves money.

A bad amount, a bad number or the same number on both sides sends nothing. An unlisted or
case-ambiguous number, both numbers naming one listed account, and an account that isn't an
individual brokerage account (a retirement account, an untyped one, any other type) are refused
after the listing alone. An account the transfer accounts don't offer as a brokerage account, and
a transfer account that can't be read, are refused after those two reads. Every refusal names
``from_account_number`` or ``to_account_number``, never a number.
"""

import re
from decimal import Decimal
from typing import Any

import pytest

from greenrobin_stocks import Client, UnexpectedResponseError, UnreadableFieldError
from tests.banking.internal_transfers.support import (
    FROM,
    FROM_ACCOUNT_ID,
    FROM_NUMBER,
    LISTING_GET,
    OFFERED_DETAIL,
    OFFERED_GET,
    PLACES_MESSAGE,
    ROTH_NUMBER,
    SAME_MESSAGE,
    SIDES,
    TO,
    TO_ACCOUNT_ID,
    TO_NUMBER,
    TRADITIONAL_NUMBER,
    TRANSFER_ACCOUNTS_URL,
    UNLISTED_NUMBER,
    ZERO_MESSAGE,
    case_message,
    format_message,
    ira_message,
    listed,
    listing,
    not_individual_message,
    not_offered_message,
    offered,
    offered_page,
    register,
    requests_sent,
    transfer,
    type_message,
    unlisted_message,
    untyped_message,
)
from tests.banking.support import assert_refused_quietly, watch_logs
from tests.conftest import HttpMock

pytestmark = pytest.mark.unit


def exactly(message: str) -> str:
    """A ``match`` pattern for exactly ``message``."""
    return f"^{re.escape(message)}$"


def on_side(side: str, number: object) -> dict[str, object]:
    """The call's two accounts, with ``number`` on ``side`` and the usual account on the other."""
    accounts: dict[str, object] = {FROM: FROM_NUMBER, TO: TO_NUMBER}
    accounts[side] = number
    return {"from_account_number": accounts[FROM], "to_account_number": accounts[TO]}


def numbers_of(side: str, number: str) -> tuple[str, str]:
    """The pair of numbers with ``number`` on ``side``."""
    return (number, TO_NUMBER) if side == FROM else (FROM_NUMBER, number)


# Refused with nothing sent


@pytest.mark.parametrize(
    ("amount", "kind", "message"),
    [
        (0, ValueError, ZERO_MESSAGE),
        ("-1", ValueError, ZERO_MESSAGE),
        ("0.001", ValueError, PLACES_MESSAGE),
        ("10.500", ValueError, PLACES_MESSAGE),
    ],
    ids=["zero", "negative", "three-places", "trailing-zero"],
)
def test_an_amount_the_transfers_refuse_raises_with_nothing_sent(  # noqa: PLR0913, PLR0917 -- pytest fixtures
    client: Client,
    http: HttpMock,
    caplog: pytest.LogCaptureFixture,
    amount: object,
    kind: type[Exception],
    message: str,
):
    watch_logs(caplog)

    with pytest.raises(kind) as raised:
        transfer(client, amount)

    assert str(raised.value) == message
    assert_refused_quietly(raised.value, http, caplog)


@pytest.mark.parametrize("amount", [1.0, True, None, Decimal("NaN")], ids=repr)
def test_an_amount_the_numeric_rule_refuses_raises_with_nothing_sent(
    client: Client, http: HttpMock, caplog: pytest.LogCaptureFixture, amount: object
):
    watch_logs(caplog)

    with pytest.raises((TypeError, ValueError)) as raised:
        transfer(client, amount)

    assert "amount" in str(raised.value)
    assert_refused_quietly(raised.value, http, caplog, own=False)


@pytest.mark.parametrize("side", SIDES)
@pytest.mark.parametrize(
    ("number", "kind", "message_of"),
    [
        (930000001, TypeError, type_message),
        (None, TypeError, type_message),
        ("", ValueError, format_message),
        ("../orders", ValueError, format_message),
    ],
    ids=["int", "none", "empty", "path"],
)
def test_a_number_of_the_wrong_type_or_form_raises_naming_its_side(  # noqa: PLR0913, PLR0917 -- pytest fixtures
    client: Client,
    http: HttpMock,
    caplog: pytest.LogCaptureFixture,
    side: str,
    number: object,
    kind: type[Exception],
    message_of: Any,
):
    watch_logs(caplog)

    with pytest.raises(kind) as raised:
        transfer(client, "1", **on_side(side, number))

    assert str(raised.value) == message_of(side)
    assert_refused_quietly(raised.value, http, caplog)


def test_the_same_number_on_both_sides_raises_with_nothing_sent(
    client: Client, http: HttpMock, caplog: pytest.LogCaptureFixture
):
    watch_logs(caplog)

    with pytest.raises(ValueError, match=exactly(SAME_MESSAGE)) as raised:
        transfer(client, "1", FROM_NUMBER, FROM_NUMBER)

    assert_refused_quietly(raised.value, http, caplog)


# Refused after the listing alone


@pytest.mark.parametrize("side", SIDES)
def test_an_unlisted_number_raises_naming_its_side_after_the_listing(
    client: Client, http: HttpMock, side: str
):
    register(http)

    with pytest.raises(ValueError, match=exactly(unlisted_message(side))):
        transfer(client, "1", **on_side(side, UNLISTED_NUMBER))

    assert requests_sent(http) == [LISTING_GET]


@pytest.mark.parametrize("side", SIDES)
def test_a_number_matching_two_spellings_only_ignoring_case_raises_naming_its_side(
    client: Client, http: HttpMock, side: str
):
    register(
        http,
        accounts=listing(
            listed(FROM_NUMBER), listed("5QR00007"), listed("5qr00007"), listed(TO_NUMBER)
        ),
    )

    with pytest.raises(ValueError, match=exactly(case_message(side))):
        transfer(client, "1", **on_side(side, "5Qr00007"))

    assert requests_sent(http) == [LISTING_GET]


def test_two_spellings_of_one_listed_account_raise_the_same_account_refusal(
    client: Client, http: HttpMock
):
    register(http)

    with pytest.raises(ValueError, match=exactly(SAME_MESSAGE)):
        transfer(client, "1", TO_NUMBER, TO_NUMBER.lower())

    assert requests_sent(http) == [LISTING_GET]


@pytest.mark.parametrize("side", SIDES)
@pytest.mark.parametrize("ira", [ROTH_NUMBER, TRADITIONAL_NUMBER], ids=["roth", "traditional"])
def test_a_retirement_account_raises_naming_its_side_after_the_listing(
    client: Client, http: HttpMock, side: str, ira: str
):
    register(http)

    with pytest.raises(ValueError, match=exactly(ira_message(side))):
        transfer(client, "1", *numbers_of(side, ira))

    assert requests_sent(http) == [LISTING_GET]


@pytest.mark.parametrize("side", SIDES)
@pytest.mark.parametrize("how", ["absent", "null", "empty"])
def test_an_account_robinhood_sends_no_type_for_raises_naming_its_side(
    client: Client, http: HttpMock, side: str, how: str
):
    number = FROM_NUMBER if side == FROM else TO_NUMBER
    entry = listed(number)
    if how == "absent":
        del entry["brokerage_account_type"]
    else:
        entry["brokerage_account_type"] = None if how == "null" else ""
    other = listed(TO_NUMBER if side == FROM else FROM_NUMBER)
    register(http, accounts=listing(entry, other))

    with pytest.raises(ValueError, match=exactly(untyped_message(side))):
        transfer(client, "1")

    assert requests_sent(http) == [LISTING_GET]


@pytest.mark.parametrize("side", SIDES)
@pytest.mark.parametrize("kind", ["joint", "custodial"])
def test_an_account_that_isnt_individual_raises_naming_its_side(
    client: Client, http: HttpMock, side: str, kind: str
):
    number = FROM_NUMBER if side == FROM else TO_NUMBER
    other = TO_NUMBER if side == FROM else FROM_NUMBER
    register(http, accounts=listing(listed(number, kind), listed(other)))

    with pytest.raises(ValueError, match=exactly(not_individual_message(side))):
        transfer(client, "1")

    assert requests_sent(http) == [LISTING_GET]


def test_every_listed_entry_holding_the_number_must_be_individual(client: Client, http: HttpMock):
    register(
        http,
        accounts=listing(listed(FROM_NUMBER), listed(FROM_NUMBER, "ira_roth"), listed(TO_NUMBER)),
    )

    with pytest.raises(ValueError, match=exactly(ira_message(FROM))):
        transfer(client, "1")

    assert requests_sent(http) == [LISTING_GET]


def test_an_unreadable_listing_entry_raises_after_the_listing(client: Client, http: HttpMock):
    register(http, accounts=listing(listed(FROM_NUMBER), listed(TO_NUMBER, type=5)))

    with pytest.raises(UnreadableFieldError):
        transfer(client, "1")

    assert requests_sent(http) == [LISTING_GET]


# Refused after the listing and the transfer accounts


def offered_with(side: str, *entries: dict[str, Any]) -> dict[str, Any]:
    """The transfer accounts: the other side's usual entry, then ``entries`` for ``side``."""
    other = (
        offered(TO_NUMBER, TO_ACCOUNT_ID) if side == FROM else offered(FROM_NUMBER, FROM_ACCOUNT_ID)
    )
    return offered_page(other, *entries)


def number_on(side: str) -> str:
    return FROM_NUMBER if side == FROM else TO_NUMBER


@pytest.mark.parametrize("side", SIDES)
@pytest.mark.parametrize("kind", ["ira_roth", "ira_traditional"])
def test_a_transfer_account_typed_as_an_ira_raises_the_retirement_refusal(
    client: Client, http: HttpMock, side: str, kind: str
):
    register(http, transfer_accounts=offered_with(side, offered(number_on(side), "tra-9", kind)))

    with pytest.raises(ValueError, match=exactly(ira_message(side))):
        transfer(client, "1")

    assert requests_sent(http) == [LISTING_GET, OFFERED_GET]


@pytest.mark.parametrize("side", SIDES)
def test_an_ira_beside_a_brokerage_entry_for_the_number_raises_the_retirement_refusal(
    client: Client, http: HttpMock, side: str
):
    entries = (offered(number_on(side), "tra-8"), offered(number_on(side), "tra-9", "ira_roth"))
    register(http, transfer_accounts=offered_with(side, *entries))

    with pytest.raises(ValueError, match=exactly(ira_message(side))):
        transfer(client, "1")

    assert requests_sent(http) == [LISTING_GET, OFFERED_GET]


@pytest.mark.parametrize("side", SIDES)
@pytest.mark.parametrize(
    "entries",
    [
        [],
        [{"type": "ach"}],
        [{"type": "rhs"}, {"type": "rhs"}],
        [{"type": "rhs"}, {"type": "ach"}],
    ],
    ids=["missing", "another-type", "two-entries", "brokerage-and-another-type"],
)
def test_an_account_the_transfer_accounts_dont_offer_raises_naming_its_side(
    client: Client, http: HttpMock, side: str, entries: list[dict[str, str]]
):
    page = offered_with(
        side, *(offered(number_on(side), f"tra-{i}", e["type"]) for i, e in enumerate(entries))
    )
    register(http, transfer_accounts=page)

    with pytest.raises(ValueError, match=exactly(not_offered_message(side))):
        transfer(client, "1")

    assert requests_sent(http) == [LISTING_GET, OFFERED_GET]


@pytest.mark.parametrize(
    "bad",
    [
        None,
        "entry",
        {"account_number": None, "account_id": "tra-9", "type": "rhs"},
        {"account_number": 930000005, "account_id": "tra-9", "type": "rhs"},
    ],
    ids=["null", "string", "null-number", "numeric-number"],
)
def test_a_transfer_account_that_cant_be_read_raises_after_the_reads(
    client: Client, http: HttpMock, bad: object
):
    page = offered_page(offered(FROM_NUMBER, FROM_ACCOUNT_ID), offered(TO_NUMBER, TO_ACCOUNT_ID))
    page["results"].append(bad)
    register(http, transfer_accounts=page)

    with pytest.raises(UnexpectedResponseError) as raised:
        transfer(client, "1")

    error = raised.value
    assert (error.method, error.url, error.status) == ("GET", TRANSFER_ACCOUNTS_URL, None)
    assert error.body == page["results"]
    assert str(error) == f"Unexpected answer: GET {TRANSFER_ACCOUNTS_URL}: {OFFERED_DETAIL}"
    assert requests_sent(http) == [LISTING_GET, OFFERED_GET]


@pytest.mark.parametrize("side", SIDES)
@pytest.mark.parametrize(
    ("account_id", "kind"),
    [("", "rhs"), (None, "rhs"), (7, "rhs"), ("tra-9", None), ("tra-9", 3)],
    ids=["empty-id", "null-id", "numeric-id", "null-type", "numeric-type"],
)
def test_a_matched_transfer_account_with_an_unusable_id_or_type_raises_after_the_reads(
    client: Client, http: HttpMock, side: str, account_id: object, kind: object
):
    page = offered_with(side, offered(number_on(side), account_id, kind))
    register(http, transfer_accounts=page)

    with pytest.raises(UnexpectedResponseError) as raised:
        transfer(client, "1")

    assert (raised.value.url, raised.value.status) == (TRANSFER_ACCOUNTS_URL, None)
    assert raised.value.body == page["results"]
    assert OFFERED_DETAIL in str(raised.value)
    assert requests_sent(http) == [LISTING_GET, OFFERED_GET]
