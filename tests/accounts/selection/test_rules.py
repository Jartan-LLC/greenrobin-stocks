"""The account-number check, the listing match, the default rule and ``DefaultAccountError``.

Each is pure: no case sends a request.
"""

from collections.abc import Callable
from decimal import Decimal
from typing import Any

import pytest

from greenrobin_stocks import (
    Account,
    DefaultAccountError,
    GreenrobinStocksError,
    UnreadableFieldError,
)
from greenrobin_stocks._accounts._selection import (
    check_account_number,
    default_account,
    listed_entries,
)
from greenrobin_stocks._accounts._selection.rules import _is_marked
from greenrobin_stocks._models.base import build

pytestmark = pytest.mark.unit

TYPE_MESSAGE = "account_number must be a string of ASCII letters and digits"
VALUE_MESSAGE = "account_number must be a non-empty string of ASCII letters and digits only"
MARKER_MESSAGE = "Account.is_default: expected true or false"
UNLISTED_MESSAGE = "account_number isn't one of the accounts Robinhood lists for this login"
CASE_MESSAGE = "account_number matches more than one listed account when letter case is ignored"


def account(number: str, marker: object = False, **fields: object) -> dict[str, Any]:
    """A synthetic listing entry; ``marker`` ``...`` leaves ``is_default`` out."""
    payload: dict[str, Any] = {"account_number": number, **fields}
    if marker is not ...:
        payload["is_default"] = marker
    return payload


def outcome(read: Callable[[], object]) -> tuple[str, object]:
    """What ``read`` returns, or the text of the ``UnreadableFieldError`` it raises."""
    try:
        return ("returned", read())
    except UnreadableFieldError as error:
        return ("raised", str(error))


# check_account_number


@pytest.mark.parametrize("value", ["900000001", "5QR12345", "a1"])
def test_an_account_number_of_letters_and_digits_is_returned_as_given(value: str):
    assert check_account_number(value) is value


@pytest.mark.parametrize(
    "value", ["", "../orders", "AB 12", "AB12?x=1", "\uff11\uff12", "é1", "12\n"]
)
def test_anything_but_ascii_letters_and_digits_is_a_value_error_without_the_value(value: str):
    with pytest.raises(ValueError, match=r"^account_number") as raised:
        check_account_number(value)

    assert str(raised.value) == VALUE_MESSAGE


@pytest.mark.parametrize("value", [12345, True, None, b"12"], ids=["int", "bool", "none", "bytes"])
def test_a_non_string_is_a_type_error_without_the_value(value: object):
    with pytest.raises(TypeError) as raised:
        check_account_number(value)

    assert str(raised.value) == TYPE_MESSAGE


# default_account


def test_the_marked_account_is_chosen_wherever_it_is_listed():
    first = account("1", True)
    second = account("2")
    third = account("3")
    longer = [account(str(n)) for n in range(4, 9)]

    assert default_account([first, second, third]).raw is first
    assert default_account([second, third, first]).raw is first
    assert default_account([*longer, second, first]).raw is first


def test_the_chosen_entry_is_built_into_an_account():
    chosen = default_account([account("2"), account("1", True, cash="12.50")])

    assert isinstance(chosen, Account)
    assert (chosen.account_number, chosen.cash) == ("1", Decimal("12.50"))


def test_a_deactivated_marked_account_is_still_the_default():
    marked = account("1", True, deactivated=True, state="deactivated")

    assert default_account([account("2"), marked]).raw is marked


@pytest.mark.parametrize(
    ("field", "value"),
    [("cash", "abc"), ("created_at", "yesterday")],
    ids=["decimal", "timestamp"],
)
def test_another_accounts_unreadable_value_doesnt_stop_the_choice(field: str, value: str):
    first = account("1", True)
    other = account("2", **{field: value})

    assert default_account([other, first]).raw is first


@pytest.mark.parametrize(
    ("field", "value", "message"),
    [
        ("cash", "abc", "Account.cash: expected a decimal number"),
        ("created_at", "yesterday", "Account.created_at: expected a timestamp with a time zone"),
    ],
    ids=["decimal", "timestamp"],
)
def test_the_chosen_accounts_unreadable_value_raises_naming_the_field(
    field: str, value: str, message: str
):
    entries = [account("2"), account("1", True, **{field: value})]

    with pytest.raises(UnreadableFieldError) as raised:
        default_account(entries)

    assert str(raised.value) == message


@pytest.mark.parametrize("position", [0, 1], ids=["default", "other"])
@pytest.mark.parametrize(
    "marker",
    ["true", "false", 1, 0, [], {}],
    ids=["string-true", "string-false", "one", "zero", "list", "object"],
)
def test_an_is_default_that_isnt_a_boolean_raises_on_any_account(position: int, marker: object):
    entries = [account("1", True), account("2")]
    entries[position]["is_default"] = marker

    with pytest.raises(UnreadableFieldError) as raised:
        default_account(entries)

    assert str(raised.value) == MARKER_MESSAGE
    assert raised.value.__context__ is None


def test_an_empty_is_default_counts_as_not_marked():
    first = account("1", "")
    second = account("2", True)

    assert default_account([first, second]).raw is second


@pytest.mark.parametrize("entry", [None, "account", 1, ["1"]], ids=["null", "text", "int", "list"])
def test_an_entry_that_isnt_an_object_raises(entry: Any):
    with pytest.raises(UnreadableFieldError) as raised:
        default_account([account("1", True), entry])

    assert str(raised.value) == "Account: expected a JSON object"


@pytest.mark.parametrize(
    ("markers", "listed", "count"),
    [
        pytest.param((False, False, False), 3, 0, id="all-false"),
        pytest.param((..., ..., ...), 3, 0, id="all-absent"),
        pytest.param((None, None, None), 3, 0, id="all-null"),
        pytest.param((True, False, True), 3, 2, id="two"),
        pytest.param((), 0, 0, id="empty"),
    ],
)
def test_no_single_marked_account_raises_with_the_counts(
    markers: tuple[object, ...], listed: int, count: int
):
    accounts = [account(str(n), marker) for n, marker in enumerate(markers)]

    with pytest.raises(DefaultAccountError) as raised:
        default_account(accounts)

    assert (raised.value.listed, raised.value.marked) == (listed, count)


@pytest.mark.parametrize(
    "entry",
    [
        pytest.param(account("1", True), id="true"),
        pytest.param(account("1", False), id="false"),
        pytest.param(account("1", None), id="null"),
        pytest.param(account("1", ""), id="empty"),
        pytest.param(account("1", ...), id="absent"),
        pytest.param(account("1", " "), id="blank"),
        pytest.param(account("1", "true"), id="string-true"),
        pytest.param(account("1", "false"), id="string-false"),
        pytest.param(account("1", 1), id="one"),
        pytest.param(account("1", 0), id="zero"),
        pytest.param(account("1", []), id="list"),
        pytest.param(account("1", {}), id="object"),
        pytest.param(None, id="entry-null"),
        pytest.param("account", id="entry-text"),
        pytest.param(1, id="entry-int"),
        pytest.param(["1"], id="entry-list"),
    ],
)
def test_the_marker_is_read_as_the_account_model_reads_it(entry: Any):
    expected = outcome(lambda: build(Account, entry).is_default is True)

    assert outcome(lambda: _is_marked(entry)) == expected


# listed_entries


def test_an_exact_match_returns_the_entry_as_received():
    entry = account("5QR12345")

    matched = listed_entries([account("5QR00001"), entry], "5QR12345")

    assert matched == (entry,)
    assert matched[0] is entry


def test_every_entry_holding_the_number_is_returned_in_listed_order():
    first, other, second = account("5QR12345", True), account("5QR00001"), account("5QR12345")

    matched = listed_entries([first, other, second], "5QR12345")

    assert len(matched) == 2
    assert matched[0] is first
    assert matched[1] is second


def test_a_number_in_another_letter_case_returns_the_listed_entry():
    entry = account("5QR12345")

    matched = listed_entries([account("5QR00001"), entry], "5qr12345")

    assert matched == (entry,)
    assert matched[0] is entry


def test_an_exact_match_wins_over_an_entry_differing_only_in_case():
    exact, other_case = account("5qr12345"), account("5QR12345")

    matched = listed_entries([other_case, exact], "5qr12345")

    assert matched == (exact,)
    assert matched[0] is exact


def test_two_spellings_differing_only_in_case_raise_without_an_exact_match():
    entries = [account("5qr12345"), account("5QR12345")]

    with pytest.raises(ValueError) as raised:  # noqa: PT011 -- the message is compared whole
        listed_entries(entries, "5Qr12345")

    assert str(raised.value) == CASE_MESSAGE


def test_a_listed_number_matching_only_outside_ascii_never_matches():
    # GIVEN a listed number whose KELVIN SIGN lower-cases to the given number's ASCII "k"
    entries = [account("5QR1234\u212a"), account("5QR00001")]

    # THEN it isn't matched, so it can never be sent
    with pytest.raises(ValueError) as raised:  # noqa: PT011 -- the message is compared whole
        listed_entries(entries, "5qr1234k")

    assert str(raised.value) == UNLISTED_MESSAGE


def test_an_entry_with_a_null_number_is_skipped():
    entry = account("5QR12345")

    assert listed_entries([{"account_number": None}, {}, entry], "5QR12345") == (entry,)


@pytest.mark.parametrize(
    ("entry", "message"),
    [
        pytest.param(None, "Account: expected a JSON object", id="entry-null"),
        pytest.param("account", "Account: expected a JSON object", id="entry-text"),
        pytest.param({"account_number": 5}, "Account.account_number: expected a string", id="int"),
        pytest.param(
            {"account_number": ["5QR12345"]}, "Account.account_number: expected a string", id="list"
        ),
    ],
)
def test_an_unreadable_entry_raises_wherever_it_is_listed(entry: Any, message: str):
    # GIVEN the matching entry first, so only reading the later one fails
    entries = [account("5QR12345"), entry]

    with pytest.raises(UnreadableFieldError) as raised:
        listed_entries(entries, "5QR12345")

    assert str(raised.value) == message


def test_an_unlisted_number_raises_naming_neither_number():
    entries = [account("5QR00001"), account("5QR00002")]

    with pytest.raises(ValueError) as raised:  # noqa: PT011 -- the message is compared whole
        listed_entries(entries, "5QR12345")

    assert str(raised.value) == UNLISTED_MESSAGE
    assert "5QR" not in str(raised.value)


@pytest.mark.parametrize(
    ("value", "error", "message"),
    [
        pytest.param(12345, TypeError, TYPE_MESSAGE, id="int"),
        pytest.param(None, TypeError, TYPE_MESSAGE, id="none"),
        pytest.param("", ValueError, VALUE_MESSAGE, id="empty"),
        pytest.param("../orders", ValueError, VALUE_MESSAGE, id="path"),
        pytest.param("5qr1234\u212a", ValueError, VALUE_MESSAGE, id="kelvin-sign"),
    ],
)
def test_a_malformed_number_raises_before_any_entry_is_read(
    value: object, error: type[Exception], message: str
):
    # GIVEN a listing whose only entry can't be read, so reading it would raise instead
    with pytest.raises(error) as raised:
        listed_entries([None], value)

    assert str(raised.value) == message


# DefaultAccountError


def test_the_exception_carries_the_counts_and_one_message():
    error = DefaultAccountError(listed=3, marked=2)

    assert isinstance(error, GreenrobinStocksError)
    assert (error.listed, error.marked) == (3, 2)
    assert error.args == (
        "No single default account: Robinhood listed 3 account(s) and marked 2 as the "
        "default; pass account_number to choose one",
    )


def test_the_exception_takes_its_counts_by_keyword_only():
    with pytest.raises(TypeError):
        DefaultAccountError(3, 2)  # pyright: ignore[reportCallIssue]
