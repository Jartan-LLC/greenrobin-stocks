"""The account-number check, the listing match, the default rule and ``DefaultAccountError``.

Each is pure: no case sends a request.
"""

from collections import deque
from collections.abc import Callable, Iterable, Sequence
from typing import Any, overload

import pytest

from greenrobin_stocks import (
    Account,
    DefaultAccountError,
    GreenrobinStocksError,
    UnexpectedResponseError,
    UnreadableFieldError,
)
from greenrobin_stocks._accounts._selection import (
    account_of_read,
    account_url_number,
    asked_account_number,
    check_account_number,
    checked_account_numbers,
    default_entry,
    entry_number,
    listed_entries,
)
from greenrobin_stocks._accounts._selection.rules import _is_marked, listed_numbers
from greenrobin_stocks._models.base import build
from tests.support import ANSWER_CLAUSE

pytestmark = pytest.mark.unit

TYPE_MESSAGE = "account_number must be a string of ASCII letters and digits, not {}"
VALUE_MESSAGE = "account_number must be one or more ASCII letters and digits; the value isn't shown"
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


@pytest.mark.parametrize(
    ("value", "type_name"),
    [(12345, "int"), (True, "bool"), (None, "NoneType"), (b"12", "bytes")],
    ids=["int", "bool", "none", "bytes"],
)
def test_a_non_string_is_a_type_error_naming_its_type_without_the_value(
    value: object, type_name: str
):
    with pytest.raises(TypeError) as raised:
        check_account_number(value)

    assert str(raised.value) == TYPE_MESSAGE.format(type_name)


# default_entry


def test_the_marked_entry_is_chosen_wherever_it_is_listed():
    first = account("1", True)
    second = account("2")
    third = account("3")
    longer = [account(str(n)) for n in range(4, 9)]

    assert default_entry([first, second, third]) is first
    assert default_entry([second, third, first]) is first
    assert default_entry([*longer, second, first]) is first


def test_a_deactivated_marked_account_is_still_the_default():
    marked = account("1", True, deactivated=True, state="deactivated")

    assert default_entry([account("2"), marked]) is marked


@pytest.mark.parametrize(
    ("field", "value"),
    [("cash", "abc"), ("created_at", "yesterday")],
    ids=["decimal", "timestamp"],
)
@pytest.mark.parametrize("chosen", [True, False], ids=["chosen", "other"])
def test_no_entrys_unreadable_value_stops_the_choice(field: str, value: str, chosen: bool):
    # GIVEN an unreadable value in the chosen entry or in another; nothing is built
    first = account("1", True, **({field: value} if chosen else {}))
    other = account("2", **({} if chosen else {field: value}))

    assert default_entry([other, first]) is first


@pytest.mark.parametrize(
    "marker",
    [False, None, "", ..., "true", 1, [], {}],
    ids=["false", "null", "empty", "absent", "string-true", "one", "list", "object"],
)
def test_the_only_listed_entry_is_the_default_whatever_its_marker(marker: object):
    # GIVEN one listed entry, whose is_default isn't read: even an unreadable one passes
    only = account("1", marker)

    assert default_entry([only]) is only


@pytest.mark.parametrize("entry", [None, "account", 1, ["1"]], ids=["null", "text", "int", "list"])
def test_the_only_listed_entry_is_returned_unread(entry: Any):
    assert default_entry([entry]) is entry


@pytest.mark.parametrize("position", [0, 1], ids=["default", "other"])
@pytest.mark.parametrize(
    "marker",
    ["true", "false", 1, 0, [], {}],
    ids=["string-true", "string-false", "one", "zero", "list", "object"],
)
def test_an_is_default_that_isnt_a_boolean_raises_on_any_of_several(position: int, marker: object):
    entries = [account("1", True), account("2")]
    entries[position]["is_default"] = marker

    with pytest.raises(UnreadableFieldError) as raised:
        default_entry(entries)

    assert str(raised.value) == f"{MARKER_MESSAGE}; {ANSWER_CLAUSE}"
    assert raised.value.__context__ is None


def test_an_empty_is_default_counts_as_not_marked():
    first = account("1", "")
    second = account("2", True)

    assert default_entry([first, second]) is second


@pytest.mark.parametrize("entry", [None, "account", 1, ["1"]], ids=["null", "text", "int", "list"])
def test_an_entry_of_several_that_isnt_an_object_raises(entry: Any):
    with pytest.raises(UnreadableFieldError) as raised:
        default_entry([account("1", True), entry])

    assert str(raised.value) == f"Account: expected a JSON object; {ANSWER_CLAUSE}"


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
def test_no_single_marked_account_of_several_or_none_raises_with_the_counts(
    markers: tuple[object, ...], listed: int, count: int
):
    accounts = [account(str(n), marker) for n, marker in enumerate(markers)]

    with pytest.raises(DefaultAccountError) as raised:
        default_entry(accounts)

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


# entry_number


@pytest.mark.parametrize("number", ["900000001", "5QR12345"])
def test_an_entrys_number_is_read_without_building_it(number: str):
    entry = account(number, True, cash="abc", created_at="yesterday")

    assert entry_number(entry) == number


@pytest.mark.parametrize(
    ("entry", "message"),
    [
        pytest.param({}, "Account.account_number: expected a string", id="absent"),
        pytest.param(
            {"account_number": None}, "Account.account_number: expected a string", id="null"
        ),
        pytest.param({"account_number": 5}, "Account.account_number: expected a string", id="int"),
        pytest.param(
            {"account_number": "../x"},
            "Account.account_number: expected a string of ASCII letters and digits",
            id="path",
        ),
        pytest.param(
            {"account_number": ""},
            "Account.account_number: expected a string of ASCII letters and digits",
            id="empty",
        ),
        pytest.param(None, "Account: expected a JSON object", id="entry-null"),
    ],
)
def test_an_entry_without_a_usable_number_raises_naming_the_field(entry: Any, message: str):
    with pytest.raises(UnreadableFieldError) as raised:
        entry_number(entry)

    assert str(raised.value) == f"{message}; {ANSWER_CLAUSE}"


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

    assert str(raised.value) == f"{message}; {ANSWER_CLAUSE}"


def test_an_unlisted_number_raises_naming_neither_number():
    entries = [account("5QR00001"), account("5QR00002")]

    with pytest.raises(ValueError) as raised:  # noqa: PT011 -- the message is compared whole
        listed_entries(entries, "5QR12345")

    assert str(raised.value) == UNLISTED_MESSAGE
    assert "5QR" not in str(raised.value)


@pytest.mark.parametrize(
    ("value", "error", "message"),
    [
        pytest.param(12345, TypeError, TYPE_MESSAGE.format("int"), id="int"),
        pytest.param(None, TypeError, TYPE_MESSAGE.format("NoneType"), id="none"),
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


# listed_numbers


def test_listed_numbers_keeps_every_matchable_number_in_listing_order():
    entries = [account("5QR00002"), account("5qr00001")]

    assert listed_numbers(entries) == ("5QR00002", "5qr00001")


@pytest.mark.parametrize(
    "entry",
    [
        pytest.param(None, id="entry-null"),
        pytest.param("account", id="entry-text"),
        pytest.param({}, id="no-number"),
        pytest.param({"account_number": None}, id="number-null"),
        pytest.param({"account_number": 5}, id="int"),
        pytest.param({"account_number": ""}, id="empty"),
        pytest.param({"account_number": "5QR1234\u212a"}, id="kelvin-sign"),
    ],
)
def test_listed_numbers_skips_an_entry_whose_number_cant_be_matched(entry: Any):
    # GIVEN the unmatchable entry first, so a refusal would stop the read before the next
    assert listed_numbers([entry, account("5QR00001")]) == ("5QR00001",)


# name: the label a refusal gives the number


def test_a_named_entrys_type_and_format_messages_name_it():
    with pytest.raises(TypeError) as wrong_type:
        check_account_number(5, name="account_number[1]")
    with pytest.raises(ValueError) as wrong_form:  # noqa: PT011 -- the message is compared whole
        check_account_number("5QR 1", name="account_number[1]")

    assert str(wrong_type.value) == TYPE_MESSAGE.format("int").replace(
        "account_number", "account_number[1]"
    )
    assert str(wrong_form.value) == VALUE_MESSAGE.replace("account_number", "account_number[1]")


@pytest.mark.parametrize(
    ("listed", "given", "message"),
    [
        pytest.param(["5QR00001"], "5QR12345", UNLISTED_MESSAGE, id="unlisted"),
        pytest.param(["5qr12345", "5QR12345"], "5Qr12345", CASE_MESSAGE, id="case-only"),
    ],
)
def test_a_named_entrys_listing_messages_name_it_and_hold_no_number(
    listed: list[str], given: str, message: str
):
    with pytest.raises(ValueError) as raised:  # noqa: PT011 -- the message is compared whole
        listed_entries([account(n) for n in listed], given, name="account_number[1]")

    assert str(raised.value) == message.replace("account_number", "account_number[1]")
    assert "5Q" not in str(raised.value)


# checked_account_numbers

SEQUENCE_TYPE_MESSAGE = (
    "account_number must be a string of ASCII letters and digits, or a sequence of them, not {}"
)
EMPTY_MESSAGE = "account_number must name at least one account when it is a sequence"


class Items(Sequence[object]):
    """A sequence that is neither a list nor a tuple, as ``range`` isn't: indexing and length only."""

    def __init__(self, items: Iterable[object]) -> None:
        self._items = tuple(items)

    @overload
    def __getitem__(self, index: int) -> object: ...
    @overload
    def __getitem__(self, index: slice) -> Sequence[object]: ...
    def __getitem__(self, index: int | slice) -> object:
        return self._items[index]

    def __len__(self) -> int:
        return len(self._items)


def test_no_number_is_none():
    assert checked_account_numbers(None) is None


def test_one_number_is_returned_as_given():
    number = "".join(["5QR", "12345"])

    assert checked_account_numbers(number) is number


@pytest.mark.parametrize(
    "kind",
    [list, tuple, deque, Items],
    ids=["list", "tuple", "deque", "custom"],
)
def test_a_sequence_is_a_tuple_in_the_order_given_repeats_kept(kind: type):
    given = kind(["5QR2", "5QR1", "5QR2"])

    assert checked_account_numbers(given) == ("5QR2", "5QR1", "5QR2")


@pytest.mark.parametrize(
    ("value", "type_name"),
    [
        pytest.param({"5QR1"}, "set", id="set"),
        pytest.param(frozenset({"5QR1"}), "frozenset", id="frozenset"),
        pytest.param((n for n in ["5QR1"]), "generator", id="generator"),
        pytest.param({"5QR1": 1}, "dict", id="dict"),
        pytest.param(12345, "int", id="int"),
        pytest.param(b"5QR1", "bytes", id="bytes"),
        pytest.param(bytearray(b"5QR1"), "bytearray", id="bytearray"),
    ],
)
def test_any_other_type_raises_type_error_naming_its_type_without_the_value(
    value: object, type_name: str
):
    with pytest.raises(TypeError) as raised:
        checked_account_numbers(value)

    assert str(raised.value) == SEQUENCE_TYPE_MESSAGE.format(type_name)


@pytest.mark.parametrize(
    "value", [[], (), deque[str](), Items(())], ids=["list", "tuple", "deque", "custom"]
)
def test_an_empty_sequence_raises_value_error(value: object):
    with pytest.raises(ValueError) as raised:  # noqa: PT011 -- the message is compared whole
        checked_account_numbers(value)

    assert str(raised.value) == EMPTY_MESSAGE


@pytest.mark.parametrize(
    ("value", "error", "message"),
    [
        pytest.param(["5QR1", 5], TypeError, TYPE_MESSAGE.format("int"), id="int"),
        pytest.param(["5QR1", None], TypeError, TYPE_MESSAGE.format("NoneType"), id="none"),
        pytest.param(("5QR1", "../x"), ValueError, VALUE_MESSAGE, id="path"),
        pytest.param(["5QR1", ""], ValueError, VALUE_MESSAGE, id="empty"),
        pytest.param(
            deque(["5QR1", b"5QR2"]), TypeError, TYPE_MESSAGE.format("bytes"), id="deque-bytes"
        ),
        pytest.param(Items(["5QR1", 5]), TypeError, TYPE_MESSAGE.format("int"), id="custom-int"),
    ],
)
def test_a_refused_entry_is_named_by_its_index_never_by_its_value(
    value: object, error: type[Exception], message: str
):
    with pytest.raises(error) as raised:
        checked_account_numbers(value)

    assert str(raised.value) == message.replace("account_number", "account_number[1]")


# account_url_number


@pytest.mark.parametrize(
    "url",
    [
        "https://api.robinhood.com/accounts/5QR12345/",
        "https://api.robinhood.com/accounts/5QR12345",
        "/accounts/5QR12345/",
    ],
    ids=["slash", "no-slash", "path-only"],
)
def test_an_account_urls_number_is_read(url: str):
    assert account_url_number(url) == "5QR12345"


@pytest.mark.parametrize(
    "url",
    [
        None,
        "",
        "https://api.robinhood.com/accounts/",
        "https://api.robinhood.com/accounts/5QR12345/positions/",
        "https://api.robinhood.com/portfolios/5QR12345/",
        "https://api.robinhood.com/accounts/5QR%2012345/",
        "https://api.robinhood.com/accounts/5QR-12345/",
        "5QR12345",
        "http://[::1",
    ],
    ids=[
        "none",
        "empty",
        "no-number",
        "deeper",
        "other-path",
        "space",
        "hyphen",
        "bare-number",
        "unparsable",
    ],
)
def test_anything_else_names_no_account(url: str | None):
    assert account_url_number(url) is None


# asked_account_number


def test_an_exact_asked_spelling_wins():
    assert asked_account_number("5QR1", ("5QR1",), ("5QR1", "5QR2")) == "5QR1"


def test_one_listed_spelling_equal_ignoring_case_and_asked_is_returned_in_that_spelling():
    assert asked_account_number("5qr1", ("5QR1",), ("5QR1", "5QR2")) == "5QR1"


def test_a_listed_number_not_asked_is_none():
    assert asked_account_number("5QR2", ("5QR1",), ("5QR1", "5QR2")) is None


def test_a_number_not_listed_is_none():
    assert asked_account_number("5QR9", ("5QR1",), ("5QR1", "5QR2")) is None


def test_two_listed_spellings_differing_only_in_case_are_two_accounts():
    listed = ("ab1", "AB1")

    assert asked_account_number("ab1", ("AB1",), listed) is None
    assert asked_account_number("AB1", ("AB1",), listed) == "AB1"
    assert asked_account_number("ab1", ("ab1", "AB1"), listed) == "ab1"
    assert asked_account_number("AB1", ("ab1", "AB1"), listed) == "AB1"
    assert asked_account_number("Ab1", ("ab1", "AB1"), listed) is None


def test_with_nothing_listed_only_an_exact_match_counts():
    assert asked_account_number("5QR1", ("5QR1",), ()) == "5QR1"
    assert asked_account_number("5qr1", ("5QR1",), ()) is None


def test_a_listed_number_outside_ascii_never_matches():
    # GIVEN a listed number whose KELVIN SIGN lower-cases to the record's ASCII "k"
    assert asked_account_number("5qr1k", ("5QR1\u212a",), ("5QR1\u212a",)) is None


# account_of_read

LISTED = ("5QR1", "5QR2", "5QR3")
URL = "https://api.robinhood.com/positions/"


def read_account(number: str | None, sent: tuple[str, ...], **more: str) -> str:
    return account_of_read(
        number, LISTED, sent, record="a position", url=URL, body={"id": "P1"}, **more
    )


def test_a_record_of_the_account_its_read_was_for_is_that_account_in_the_listings_spelling():
    assert read_account("5QR2", ("5QR2",)) == "5QR2"
    assert read_account("5qr2", ("5QR2",)) == "5QR2"
    assert read_account("5QR2", ("5QR1", "5QR2")) == "5QR2"


@pytest.mark.parametrize(
    "number",
    [
        pytest.param("5QR1", id="another-asked-account"),
        pytest.param("5qr1", id="another-asked-account-in-another-case"),
        pytest.param("5QR3", id="listed-not-asked"),
        pytest.param("5QR9", id="unlisted"),
        pytest.param(None, id="none"),
    ],
)
def test_a_record_of_any_other_account_or_naming_none_raises_naming_the_record_only(
    number: str | None,
):
    with pytest.raises(UnexpectedResponseError) as raised:
        read_account(number, ("5QR2",))

    error = raised.value
    assert (error.method, error.url, error.status, error.body) == ("GET", URL, None, {"id": "P1"})
    assert str(error) == (
        f"unexpected answer: GET {URL}: a position names no account, or an account not asked "
        f"for; {ANSWER_CLAUSE}"
    )


def test_the_outcome_follows_the_reason_before_the_report_clause():
    with pytest.raises(UnexpectedResponseError) as raised:
        read_account("5QR1", ("5QR2",), outcome="; no order was cancelled")

    assert str(raised.value).endswith(
        f"or an account not asked for; no order was cancelled; {ANSWER_CLAUSE}"
    )


# DefaultAccountError


def test_the_exception_carries_the_counts_and_one_message():
    error = DefaultAccountError(listed=3, marked=2)

    assert isinstance(error, GreenrobinStocksError)
    assert (error.listed, error.marked) == (3, 2)
    assert error.args == (
        "no single default account: Robinhood listed 3 account(s) and marked 2 as the "
        "default; pass account_number to choose one",
    )


def test_an_empty_listing_gives_its_own_message():
    error = DefaultAccountError(listed=0, marked=0)

    assert (error.listed, error.marked) == (0, 0)
    assert error.args == ("no default account: Robinhood lists no account for this login",)


def test_the_exception_takes_its_counts_by_keyword_only():
    with pytest.raises(TypeError):
        DefaultAccountError(3, 2)  # pyright: ignore[reportCallIssue]
