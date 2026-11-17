"""The account-number check, the default rule and ``DefaultAccountError``: pure, no request."""

from typing import Any

import pytest

from greenrobin_stocks import Account, DefaultAccountError, GreenrobinStocksError
from greenrobin_stocks._accounts._selection import check_account_number, default_account
from greenrobin_stocks._models.base import build

pytestmark = pytest.mark.unit

TYPE_MESSAGE = "account_number must be a string of ASCII letters and digits"
VALUE_MESSAGE = "account_number must be a non-empty string of ASCII letters and digits only"


def account(number: str, marker: object = False, **fields: object) -> Account:
    """A synthetic account; ``marker`` ``...`` leaves ``is_default`` out."""
    payload: dict[str, Any] = {"account_number": number, **fields}
    if marker is not ...:
        payload["is_default"] = marker
    return build(Account, payload)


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

    assert default_account([first, second, third]) is first
    assert default_account([second, third, first]) is first
    assert default_account([*longer, second, first]) is first


def test_a_deactivated_marked_account_is_still_the_default():
    marked = account("1", True, deactivated=True, state="deactivated")

    assert default_account([account("2"), marked]) is marked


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
