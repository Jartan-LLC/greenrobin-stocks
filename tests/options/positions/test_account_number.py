"""The four position reads' ``account_number`` and login guard (AC-001-5 to AC-001-5c, AC-001-7)."""

from collections.abc import Callable
from typing import Any

import pytest

from greenrobin_stocks import (
    Client,
    LoginRequiredError,
    OptionAggregatePosition,
    OptionPosition,
    RequestRefusedError,
)
from tests.conftest import HttpMock
from tests.options.positions.fixtures import (
    ACCOUNT_A,
    ACCOUNT_B,
    AGGREGATES,
    POSITIONS,
    aggregates_page,
    nonzero_position,
    page,
    queries,
    urls,
)

pytestmark = pytest.mark.unit

# Each read: its URL and whether it is an open read.
READS: dict[str, tuple[str, bool]] = {
    "get_all_option_positions": (POSITIONS, False),
    "get_open_option_positions": (POSITIONS, True),
    "get_aggregate_positions": (AGGREGATES, False),
    "get_aggregate_open_positions": (AGGREGATES, True),
}


def reader(client: Client, name: str) -> Callable[..., list[Any]]:
    """The read ``name`` on the harness client, taking any keywords."""
    read: Callable[..., list[Any]] = getattr(client, name)
    return read


def entry_for(url: str) -> dict[str, Any]:
    return nonzero_position() if url == POSITIONS else aggregates_page()["results"][0]


class Text(str):
    """A ``str`` subclass, sent as its value."""

    __slots__ = ()


# AC-001-5


@pytest.mark.parametrize("account", [ACCOUNT_A, ACCOUNT_B])
@pytest.mark.parametrize("name", READS)
def test_every_page_carries_exactly_the_account_number(
    name: str, account: str, client: Client, http: HttpMock
):
    url, open_only = READS[name]
    read = reader(client, name)
    expected = [("nonzero", "True")] if open_only else []
    expected.append(("account_numbers", account))
    first, second = entry_for(url), entry_for(url)
    second["id"] = "0b6b3f7e-2a44-4c1d-9e3a-5f6a7b8c9d0e"
    link = f"{url}?cursor=n2&account_numbers={account}" + ("&nonzero=True" if open_only else "")
    http.get(url, query=dict(expected), json=page(first, link=link))
    http.get(link, json=page(second))

    found = read(account_number=account)

    assert [record.raw for record in found] == [first, second]
    assert urls(http) == [url, url]
    assert sorted(queries(http)[0]) == sorted(expected)
    assert dict(queries(http)[1])["account_numbers"] == account
    model = OptionPosition if url == POSITIONS else OptionAggregatePosition
    assert all(isinstance(record, model) for record in found)


@pytest.mark.parametrize("name", READS)
def test_a_str_subclass_is_sent_as_its_value(name: str, client: Client, http: HttpMock):
    url, _ = READS[name]
    read = reader(client, name)
    http.get(url, json=page())

    assert read(account_number=Text(ACCOUNT_A)) == []
    assert dict(queries(http)[0])["account_numbers"] == ACCOUNT_A


# AC-001-5b


@pytest.mark.parametrize("name", READS)
def test_an_empty_account_number_raises_value_error_before_any_request(
    name: str, client: Client, http: HttpMock
):
    read = reader(client, name)

    with pytest.raises(ValueError, match=r"^account_number must not be empty$"):
        read(account_number="")

    assert http.calls == []


@pytest.mark.parametrize(("value", "kind"), [(122222222, "int"), (True, "bool"), (b"1", "bytes")])
@pytest.mark.parametrize("name", READS)
def test_a_non_str_account_number_raises_type_error_before_any_request(
    name: str, value: object, kind: str, client: Client, http: HttpMock
):
    read = reader(client, name)

    with pytest.raises(TypeError, match=f"^account_number must be a str or None, not {kind}$"):
        read(account_number=value)

    assert http.calls == []


# AC-001-5c


@pytest.mark.parametrize("account", ["12&nonzero=False", "a/b", "x=y"])
def test_an_account_number_is_one_query_value_whatever_it_holds(
    account: str, client: Client, http: HttpMock
):
    http.get(POSITIONS, json=page())

    client.get_open_option_positions(account_number=account)

    assert urls(http) == [POSITIONS]
    assert sorted(queries(http)[0]) == sorted([("account_numbers", account), ("nonzero", "True")])


@pytest.mark.parametrize("name", READS)
def test_a_failed_page_message_holds_no_account_number(name: str, client: Client, http: HttpMock):
    url, _ = READS[name]
    read = reader(client, name)
    http.get(url, status=403, json={"detail": "x"})

    with pytest.raises(RequestRefusedError) as raised:
        read(account_number=ACCOUNT_A)

    assert ACCOUNT_A not in str(raised.value)
    assert ACCOUNT_A not in repr(raised.value.args)


# Login guard (AC-001-7, PD-2)


@pytest.mark.parametrize("name", READS)
def test_a_client_not_logged_in_is_refused_with_no_request(
    name: str, logged_out_client: Client, http: HttpMock
):
    read = reader(logged_out_client, name)

    with pytest.raises(LoginRequiredError):
        read()

    assert http.calls == []
