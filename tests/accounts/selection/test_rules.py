"""The account-number check, the default rule and ``DefaultAccountError``: pure, no request."""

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
from greenrobin_stocks._accounts._selection import check_account_number, default_account
from greenrobin_stocks._accounts._selection.rules import _is_marked
from greenrobin_stocks._models.base import build

pytestmark = pytest.mark.unit

TYPE_MESSAGE = "account_number must be a string of ASCII letters and digits"
VALUE_MESSAGE = "account_number must be a non-empty string of ASCII letters and digits only"
MARKER_MESSAGE = "Account.is_default: expected true or false"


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
