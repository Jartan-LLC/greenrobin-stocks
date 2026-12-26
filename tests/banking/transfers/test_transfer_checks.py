"""Transfer arguments refused before anything is sent.

Each refusal raises before the first request, logs nothing and chains nothing. A refused
relationship's message is a fixed text that never holds the value given; a refused amount's
shows the amount.
"""

import decimal
from decimal import Decimal

import pytest

from greenrobin_stocks import BankAccount, Client, LoginRequiredError
from greenrobin_stocks._models.base import build
from tests.banking.support import assert_refused_quietly, places_message, watch_logs, zero_message
from tests.banking.transfers.support import (
    NOT_POSITIVE,
    RELATIONSHIP_ID,
    RELATIONSHIP_MESSAGE,
    RELATIONSHIP_URL,
    TOO_PRECISE,
    TRANSFER_NAMES,
    relationship,
    transfer,
)
from tests.conftest import API, HttpMock

pytestmark = pytest.mark.unit

RELATIONSHIPS = f"{API}/ach/relationships/"

# Every value that can't be a linked relationship's URL
REFUSED_URLS = [
    ("empty", ""),
    ("bare-id", RELATIONSHIP_ID),
    ("http", RELATIONSHIP_URL.replace("https://", "http://")),
    ("other-host", f"https://example.com/ach/relationships/{RELATIONSHIP_ID}/"),
    ("accounts-path", f"{API}/accounts/{RELATIONSHIP_ID}/"),
    ("no-trailing-slash", RELATIONSHIP_URL.rstrip("/")),
    ("query", f"{RELATIONSHIP_URL}?x=1"),
    ("fragment", f"{RELATIONSHIP_URL}#f"),
    ("extra-segment", f"{RELATIONSHIP_URL}unlink/"),
    ("trailing-newline", f"{RELATIONSHIP_URL}\n"),
    ("dot-dot", f"{RELATIONSHIPS}../"),
    ("encoded-slash", f"{RELATIONSHIPS}%2F/"),
    ("space", f"{RELATIONSHIPS}ab cd/"),
    ("upper-host", RELATIONSHIP_URL.replace("api.robinhood.com", "API.ROBINHOOD.COM")),
]


@pytest.mark.parametrize("value", [v for _, v in REFUSED_URLS], ids=[i for i, _ in REFUSED_URLS])
@pytest.mark.parametrize("name", TRANSFER_NAMES)
def test_a_relationship_that_is_not_a_linked_accounts_url_is_refused(
    client: Client, http: HttpMock, caplog: pytest.LogCaptureFixture, name: str, value: str
):
    watch_logs(caplog)

    with pytest.raises(ValueError) as raised:  # noqa: PT011 -- the message is checked whole
        transfer(client, name, value, "100")

    assert str(raised.value) == RELATIONSHIP_MESSAGE
    assert raised.value.args == (RELATIONSHIP_MESSAGE,)
    assert_refused_quietly(raised.value, http, caplog)


@pytest.mark.parametrize("name", TRANSFER_NAMES)
def test_a_refused_relationship_shows_no_part_of_its_userinfo_or_query(
    client: Client, http: HttpMock, name: str
):
    value = f"https://synthetic-user:synthetic-secret@{RELATIONSHIP_URL[8:]}?x=1"

    with pytest.raises(ValueError) as raised:  # noqa: PT011 -- the message is searched below
        transfer(client, name, value, "100")

    assert "synthetic" not in str(raised.value)
    assert "x=1" not in str(raised.value)
    assert RELATIONSHIP_ID not in str(raised.value)
    assert http.calls == []


def not_strings() -> list[object]:
    return [None, 7, build(BankAccount, relationship())]


@pytest.mark.parametrize("value", not_strings(), ids=["none", "int", "model"])
@pytest.mark.parametrize("name", TRANSFER_NAMES)
def test_a_relationship_that_is_not_a_str_is_refused_with_type_error(
    client: Client, http: HttpMock, caplog: pytest.LogCaptureFixture, name: str, value: object
):
    watch_logs(caplog)

    with pytest.raises(TypeError, match=r"^ach_relationship must be a str") as raised:
        transfer(client, name, value, "100")

    assert type(value).__name__ in str(raised.value)
    assert_refused_quietly(raised.value, http, caplog)


@pytest.mark.parametrize("name", TRANSFER_NAMES)
def test_the_relationship_is_checked_before_the_amount(
    client: Client, http: HttpMock, caplog: pytest.LogCaptureFixture, name: str
):
    watch_logs(caplog)

    with pytest.raises(ValueError, match=r"^ach_relationship ") as raised:
        transfer(client, name, RELATIONSHIP_ID, "-5")

    assert_refused_quietly(raised.value, http, caplog)


# Types the numeric-input rule refuses


@pytest.mark.parametrize("amount", [100.0, 0.1, True, None, []], ids=repr)
@pytest.mark.parametrize("name", TRANSFER_NAMES)
def test_an_amount_of_a_refused_type_raises_type_error(
    client: Client, http: HttpMock, caplog: pytest.LogCaptureFixture, name: str, amount: object
):
    watch_logs(caplog)

    with pytest.raises(TypeError, match=r"^amount ") as raised:
        transfer(client, name, RELATIONSHIP_URL, amount)

    assert_refused_quietly(raised.value, http, caplog, own=False)


@pytest.mark.parametrize(
    "amount", ["", "abc", "$5", "1,000", "NaN", "Infinity", Decimal("-Infinity")], ids=repr
)
@pytest.mark.parametrize("name", TRANSFER_NAMES)
def test_a_malformed_or_non_finite_amount_raises_value_error(
    client: Client, http: HttpMock, caplog: pytest.LogCaptureFixture, name: str, amount: object
):
    watch_logs(caplog)

    with pytest.raises(ValueError, match=r"^amount must be a finite decimal number") as raised:
        transfer(client, name, RELATIONSHIP_URL, amount)

    assert_refused_quietly(raised.value, http, caplog, own=False)


@pytest.mark.parametrize("amount", NOT_POSITIVE, ids=repr)
@pytest.mark.parametrize("name", TRANSFER_NAMES)
def test_an_amount_not_greater_than_zero_is_refused(
    client: Client, http: HttpMock, caplog: pytest.LogCaptureFixture, name: str, amount: object
):
    watch_logs(caplog)

    with pytest.raises(ValueError) as raised:  # noqa: PT011 -- the message is checked whole
        transfer(client, name, RELATIONSHIP_URL, amount)

    assert raised.value.args == (zero_message(amount),)
    assert_refused_quietly(raised.value, http, caplog)


@pytest.mark.parametrize("amount", TOO_PRECISE, ids=repr)
@pytest.mark.parametrize("name", TRANSFER_NAMES)
def test_an_amount_with_more_than_two_places_is_refused_not_rounded(
    client: Client, http: HttpMock, caplog: pytest.LogCaptureFixture, name: str, amount: object
):
    watch_logs(caplog)

    with pytest.raises(ValueError) as raised:  # noqa: PT011 -- the message is checked whole
        transfer(client, name, RELATIONSHIP_URL, amount)

    assert raised.value.args == (places_message(amount),)
    assert_refused_quietly(raised.value, http, caplog)


@pytest.mark.parametrize(
    ("amount", "message"),
    [
        pytest.param("-1E-3", "amount must be greater than zero, not -0.001", id="not-positive"),
        pytest.param(
            Decimal("1E-3"),
            "amount is 0.001, but a transfer amount takes at most 2 decimal places as written; "
            "the library doesn't round it",
            id="places",
        ),
    ],
)
def test_a_refused_amount_reads_in_plain_form(
    client: Client, http: HttpMock, amount: object, message: str
):
    with pytest.raises(ValueError) as raised:  # noqa: PT011 -- the message is checked whole
        transfer(client, TRANSFER_NAMES[0], RELATIONSHIP_URL, amount)

    assert raised.value.args == (message,)
    assert http.calls == []


@pytest.mark.parametrize("amount", TOO_PRECISE + NOT_POSITIVE, ids=repr)
@pytest.mark.parametrize("name", TRANSFER_NAMES)
def test_the_amount_checks_answer_the_same_under_a_small_caller_context(
    client: Client, http: HttpMock, name: str, amount: object
):
    caller = decimal.Context(prec=3, rounding=decimal.ROUND_UP, traps=[decimal.Inexact])
    caller.traps[decimal.InvalidOperation] = False
    expected = (places_message(amount),) if amount in TOO_PRECISE else (zero_message(amount),)

    with (
        decimal.localcontext(caller),
        pytest.raises(ValueError) as raised,  # noqa: PT011 -- the args are compared whole
    ):
        transfer(client, name, RELATIONSHIP_URL, amount)

    assert raised.value.args == expected
    assert http.calls == []


@pytest.mark.parametrize("name", TRANSFER_NAMES)
def test_a_transfer_on_a_client_not_logged_in_sends_nothing(
    logged_out_client: Client, http: HttpMock, name: str
):
    with pytest.raises(LoginRequiredError, match=name):
        transfer(logged_out_client, name, RELATIONSHIP_URL, "100")

    assert http.calls == []
