"""The position reads' ``account_number``: the default, the accounts given, and the login guard.

Every call reads the account listing first, then one read per account asked, each naming
that account; every position is checked to be of an account asked.
"""

from collections.abc import Callable, Iterator
from typing import Any

import pytest

from greenrobin_stocks import (
    Client,
    DefaultAccountError,
    LoginRequiredError,
    OptionAggregatePosition,
    OptionPosition,
    RequestRefusedError,
    UnexpectedResponseError,
)
from tests.conftest import HttpMock
from tests.options.positions.fixtures import (
    ACCOUNT_A,
    ACCOUNT_B,
    AGGREGATES,
    CAPTURED,
    LISTING_REQUEST,
    POSITIONS,
    aggregates_page,
    answer_listing,
    listing,
    nonzero_position,
    of_account,
    page,
    position_read,
    queries,
    sent,
    urls,
)
from tests.support import ANSWER_CLAUSE, LETTERED_RX, REMOVED, edited

pytestmark = pytest.mark.unit

# Each read: its URL and whether it is an open read.
READS: dict[str, tuple[str, bool]] = {
    "get_all_option_positions": (POSITIONS, False),
    "get_open_option_positions": (POSITIONS, True),
    "get_aggregate_positions": (AGGREGATES, False),
    "get_aggregate_open_positions": (AGGREGATES, True),
}
# The record each family's check names.
RECORD = {POSITIONS: "position", AGGREGATES: "strategy"}
UNLISTED = "isn't one of the accounts Robinhood lists for this login"


def reader(client: Client, name: str) -> Callable[..., list[Any]]:
    """The read ``name`` on the harness client, taking any keywords."""
    read: Callable[..., list[Any]] = getattr(client, name)
    return read


def entry_for(url: str, number: str = CAPTURED, n: int = 0) -> dict[str, Any]:
    """A record of the family at ``url``, of the account ``number``, its id distinct by ``n``."""
    record = nonzero_position() if url == POSITIONS else aggregates_page()["results"][0]
    record["id"] = f"0b6b3f7e-2a44-4c1d-9e3a-{n:012}"
    return of_account(record, number)


def read_of(name: str, number: str) -> tuple[str, str, dict[str, str]]:
    url, open_only = READS[name]
    return position_read(url, number, open_only=open_only)


class Text(str):
    """A ``str`` subclass, sent as its value."""

    __slots__ = ()


# The default, and one account given


@pytest.mark.parametrize("name", READS)
def test_without_account_number_the_default_account_is_read_by_its_number(
    name: str, client: Client, http: HttpMock
):
    url, _ = READS[name]
    record = entry_for(url, ACCOUNT_A)
    answer_listing(http, listing(ACCOUNT_A, CAPTURED, ACCOUNT_B))
    http.get(url, json=page(record))

    found = reader(client, name)()

    assert sent(http) == [LISTING_REQUEST, read_of(name, ACCOUNT_A)]
    assert [item.raw for item in found] == [record]


@pytest.mark.parametrize("account", [ACCOUNT_A, ACCOUNT_B])
@pytest.mark.parametrize("name", READS)
def test_every_page_carries_exactly_the_account_number(
    name: str, account: str, client: Client, http: HttpMock
):
    url, open_only = READS[name]
    read = reader(client, name)
    expected = [("nonzero", "true")] if open_only else []
    expected.append(("account_numbers", account))
    first, second = entry_for(url, account), entry_for(url, account, 1)
    link = f"{url}?cursor=n2&account_numbers={account}" + ("&nonzero=true" if open_only else "")
    answer_listing(http)
    http.get(url, query=dict(expected), json=page(first, link=link))
    http.get(link, json=page(second))

    found = read(account_number=account)

    assert [record.raw for record in found] == [first, second]
    assert sent(http)[0] == LISTING_REQUEST
    assert urls(http)[1:] == [url, url]
    assert sorted(queries(http)[1]) == sorted(expected)
    assert dict(queries(http)[2])["account_numbers"] == account
    model = OptionPosition if url == POSITIONS else OptionAggregatePosition
    assert all(isinstance(record, model) for record in found)


@pytest.mark.parametrize("name", READS)
def test_a_str_subclass_is_sent_as_its_value(name: str, client: Client, http: HttpMock):
    url, _ = READS[name]
    read = reader(client, name)
    answer_listing(http)
    http.get(url, json=page())

    assert read(account_number=Text(ACCOUNT_A)) == []
    assert dict(queries(http)[1])["account_numbers"] == ACCOUNT_A


@pytest.mark.parametrize("name", READS)
def test_a_number_in_another_letter_case_is_sent_in_the_listings_spelling(
    name: str, client: Client, http: HttpMock
):
    url, _ = READS[name]
    answer_listing(http, listing(CAPTURED, LETTERED_RX))
    http.get(url, json=page())

    assert reader(client, name)(account_number=LETTERED_RX.lower()) == []
    assert sent(http) == [LISTING_REQUEST, read_of(name, LETTERED_RX)]


# Several accounts


@pytest.mark.parametrize("name", READS)
def test_a_sequence_reads_each_account_in_the_order_given(
    name: str, client: Client, http: HttpMock
):
    url, _ = READS[name]
    of_b = [entry_for(url, ACCOUNT_B, 1), entry_for(url, ACCOUNT_B, 2)]
    of_a = [entry_for(url, ACCOUNT_A, 3)]
    answer_listing(http)
    http.get(url, query=dict(read_of(name, ACCOUNT_B)[2]), json=page(*of_b))
    http.get(url, query=dict(read_of(name, ACCOUNT_A)[2]), json=page(*of_a))

    found = reader(client, name)(account_number=[ACCOUNT_B, ACCOUNT_A])

    assert [record.raw for record in found] == [*of_b, *of_a]
    assert sent(http) == [LISTING_REQUEST, read_of(name, ACCOUNT_B), read_of(name, ACCOUNT_A)]


@pytest.mark.parametrize("name", READS)
def test_a_str_and_a_one_element_list_or_tuple_send_the_same_requests(
    name: str, client: Client, http: HttpMock
):
    url, _ = READS[name]
    answer_listing(http)
    http.get(url, json=page())
    read = reader(client, name)

    read(account_number=ACCOUNT_A)
    read(account_number=[ACCOUNT_A])
    read(account_number=(ACCOUNT_A,))

    assert sent(http) == [LISTING_REQUEST, read_of(name, ACCOUNT_A)] * 3


@pytest.mark.parametrize("name", READS)
def test_repeats_are_read_once_after_matching(name: str, client: Client, http: HttpMock):
    url, _ = READS[name]
    answer_listing(http, listing(CAPTURED, LETTERED_RX, ACCOUNT_A))
    http.get(url, json=page())

    reader(client, name)(account_number=[LETTERED_RX, ACCOUNT_A, LETTERED_RX.lower(), ACCOUNT_A])

    assert sent(http) == [LISTING_REQUEST, read_of(name, LETTERED_RX), read_of(name, ACCOUNT_A)]


@pytest.mark.parametrize("name", READS)
def test_a_failure_reading_the_second_account_raises_with_no_partial_result(
    name: str, client: Client, http: HttpMock
):
    url, _ = READS[name]
    answer_listing(http)
    http.get(url, query=dict(read_of(name, ACCOUNT_A)[2]), json=page(entry_for(url, ACCOUNT_A)))
    http.get(url, query=dict(read_of(name, ACCOUNT_B)[2]), status=500, json={"detail": "x"})

    with pytest.raises(RequestRefusedError) as raised:
        reader(client, name)(account_number=[ACCOUNT_A, ACCOUNT_B])

    assert raised.value.status == 500
    assert sent(http) == [LISTING_REQUEST, read_of(name, ACCOUNT_A), read_of(name, ACCOUNT_B)]


# Refused before anything is sent


@pytest.mark.parametrize(
    "account", ["", "12&nonzero=False", "a/b", "x=y", "5111 1111", "5RX-0001", "١٢"]
)
@pytest.mark.parametrize("name", READS)
def test_an_account_number_that_isnt_ascii_letters_and_digits_raises_before_any_request(
    name: str, account: str, client: Client, http: HttpMock
):
    read = reader(client, name)

    with pytest.raises(
        ValueError,
        match=r"^account_number must be one or more ASCII letters and digits; the value isn't shown$",
    ):
        read(account_number=account)

    assert http.calls == []


def numbers() -> Iterator[str]:
    yield ACCOUNT_A


@pytest.mark.parametrize(
    "case",
    [
        (122222222, TypeError, "account_number must be a string of ASCII letters and digits, "),
        (True, TypeError, "account_number must be a string of ASCII letters and digits, "),
        (b"1", TypeError, "account_number must be a string of ASCII letters and digits, "),
        ({ACCOUNT_A}, TypeError, "account_number must be a string of ASCII letters and digits, "),
        (numbers(), TypeError, "account_number must be a string of ASCII letters and digits, "),
        ([], ValueError, "account_number must name at least one account when it is a sequence"),
        ((), ValueError, "account_number must name at least one account when it is a sequence"),
        (
            [ACCOUNT_A, "a/b"],
            ValueError,
            r"account_number\[1\] must be one or more ASCII letters and digits; the value isn't shown$",
        ),
        (
            (ACCOUNT_A, 5),
            TypeError,
            r"account_number\[1\] must be a string of ASCII letters and digits, not int$",
        ),
    ],
    ids=["int", "bool", "bytes", "set", "generator", "empty-list", "empty-tuple", "entry", "type"],
)
@pytest.mark.parametrize("name", READS)
def test_a_refused_form_raises_before_any_request(
    name: str, case: tuple[object, type[Exception], str], client: Client, http: HttpMock
):
    value, error, message = case
    with pytest.raises(error, match=f"^{message}"):
        reader(client, name)(account_number=value)

    assert http.calls == []


# Refused after the listing alone


@pytest.mark.parametrize(
    ("value", "label"),
    [("599999999", "account_number"), ([ACCOUNT_A, "599999999"], r"account_number\[1\]")],
    ids=["str", "list"],
)
@pytest.mark.parametrize("name", READS)
def test_an_unlisted_number_raises_after_the_listing_alone(
    name: str, value: object, label: str, client: Client, http: HttpMock
):
    answer_listing(http)

    with pytest.raises(ValueError, match=f"^{label} {UNLISTED}$") as raised:
        reader(client, name)(account_number=value)

    assert sent(http) == [LISTING_REQUEST]
    assert "599999999" not in str(raised.value)
    assert ACCOUNT_A not in str(raised.value)


@pytest.mark.parametrize("name", READS)
def test_without_a_marked_default_the_read_raises_after_the_listing_alone(
    name: str, client: Client, http: HttpMock
):
    answer_listing(http, [edited(entry, is_default=False) for entry in listing()])

    with pytest.raises(DefaultAccountError):
        reader(client, name)()

    assert sent(http) == [LISTING_REQUEST]


# A position of an account not asked for


@pytest.mark.parametrize(
    "number",
    [CAPTURED, "599999999", None, REMOVED],
    ids=["listed-not-asked", "unlisted", "null", "absent"],
)
@pytest.mark.parametrize("name", READS)
def test_a_record_of_another_account_or_naming_none_raises(
    name: str, number: object, client: Client, http: HttpMock
):
    url, _ = READS[name]
    kept = entry_for(url, ACCOUNT_A)
    stray = edited(entry_for(url, ACCOUNT_A, 1), account_number=number)
    answer_listing(http)
    http.get(url, query=dict(read_of(name, ACCOUNT_A)[2]), json=page(kept, stray))
    http.get(url, query=dict(read_of(name, ACCOUNT_B)[2]), json=page())

    with pytest.raises(UnexpectedResponseError) as raised:
        reader(client, name)(account_number=[ACCOUNT_A, ACCOUNT_B])

    error = raised.value
    assert (error.method, error.url, error.status, error.body) == ("GET", url, None, stray)
    assert str(error).endswith(
        f": a {RECORD[url]} names no account, or an account not asked for; {ANSWER_CLAUSE}"
    )
    assert sent(http) == [LISTING_REQUEST, read_of(name, ACCOUNT_A)]


@pytest.mark.parametrize("name", READS)
def test_a_record_of_an_asked_account_in_another_asked_accounts_read_raises(
    name: str, client: Client, http: HttpMock
):
    url, _ = READS[name]
    of_a = entry_for(url, ACCOUNT_A)
    of_b_in_a = entry_for(url, ACCOUNT_B, 1)
    answer_listing(http)
    http.get(url, query=dict(read_of(name, ACCOUNT_A)[2]), json=page(of_a, of_b_in_a))

    with pytest.raises(UnexpectedResponseError) as raised:
        reader(client, name)(account_number=[ACCOUNT_A, ACCOUNT_B])

    assert raised.value.body == of_b_in_a
    assert sent(http) == [LISTING_REQUEST, read_of(name, ACCOUNT_A)]


@pytest.mark.parametrize("name", READS)
def test_two_reads_answered_with_the_same_records_raise_and_never_return_them_twice(
    name: str, client: Client, http: HttpMock
):
    # GIVEN Robinhood ignoring the filter: both accounts' reads answer A's records
    url, _ = READS[name]
    records = [entry_for(url, ACCOUNT_A), entry_for(url, ACCOUNT_A, 1)]
    answer_listing(http)
    http.get(url, query=dict(read_of(name, ACCOUNT_A)[2]), json=page(*records))
    http.get(url, query=dict(read_of(name, ACCOUNT_B)[2]), json=page(*records))

    with pytest.raises(UnexpectedResponseError) as raised:
        reader(client, name)(account_number=[ACCOUNT_A, ACCOUNT_B])

    assert raised.value.body == records[0]
    assert str(raised.value).endswith(
        f": a {RECORD[url]} names no account, or an account not asked for; {ANSWER_CLAUSE}"
    )
    assert sent(http) == [LISTING_REQUEST, read_of(name, ACCOUNT_A), read_of(name, ACCOUNT_B)]


@pytest.mark.parametrize("name", READS)
def test_a_record_spelling_its_account_in_another_letter_case_is_kept(
    name: str, client: Client, http: HttpMock
):
    url, _ = READS[name]
    record = edited(entry_for(url, LETTERED_RX), account_number=LETTERED_RX.lower())
    answer_listing(http, listing(CAPTURED, LETTERED_RX))
    http.get(url, json=page(record))

    found = reader(client, name)(account_number=LETTERED_RX)

    assert [item.raw for item in found] == [record]


@pytest.mark.parametrize("name", READS)
def test_a_record_of_one_of_two_accounts_differing_only_in_case_isnt_the_other(
    name: str, client: Client, http: HttpMock
):
    url, _ = READS[name]
    stray = edited(entry_for(url, LETTERED_RX), account_number=LETTERED_RX.lower())
    answer_listing(http, listing(CAPTURED, LETTERED_RX, LETTERED_RX.lower()))
    http.get(url, json=page(stray))

    with pytest.raises(UnexpectedResponseError):
        reader(client, name)(account_number=LETTERED_RX)


@pytest.mark.parametrize("name", READS)
def test_a_failed_page_message_holds_no_account_number(name: str, client: Client, http: HttpMock):
    url, _ = READS[name]
    read = reader(client, name)
    answer_listing(http)
    http.get(url, status=403, json={"detail": "x"})

    with pytest.raises(RequestRefusedError) as raised:
        read(account_number=ACCOUNT_A)

    assert ACCOUNT_A not in str(raised.value)
    assert ACCOUNT_A not in repr(raised.value.args)


# Login guard


@pytest.mark.parametrize("name", READS)
def test_a_client_not_logged_in_is_refused_with_no_request(
    name: str, logged_out_client: Client, http: HttpMock
):
    read = reader(logged_out_client, name)

    with pytest.raises(LoginRequiredError):
        read()

    assert http.calls == []
