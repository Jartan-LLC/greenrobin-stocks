"""The lookup by id on both clients: ``get_option_instrument_data_by_id``.

Every case runs on ``Client`` and ``AsyncClient`` through the harness, on the copied
fixture and synthetic variants of it, and asserts the exact requests sent.
"""

import re
from typing import Any

import pytest

from greenrobin_stocks import (
    Client,
    IncompleteResponseError,
    OptionInstrument,
    OptionNotFoundError,
    RequestRefusedError,
    UnexpectedResponseError,
    UnreadableFieldError,
)
from tests.conftest import HttpMock
from tests.options.lookups.fixtures import (
    CHAIN_ID,
    OPTION_ID,
    OPTION_URL,
    OTHER_OPTION_ID,
    Sent,
    option,
    page,
    sent,
)
from tests.support import ANSWER_CLAUSE

pytestmark = pytest.mark.unit

BY_ID: Sent = ("GET", OPTION_URL, {})


def test_an_option_is_read_by_its_id_with_one_request(client: Client, http: HttpMock):
    http.get(OPTION_URL, json=option())

    found = client.get_option_instrument_data_by_id(OPTION_ID.upper())

    assert isinstance(found, OptionInstrument)
    assert (found.id, found.url, found.chain_id) == (OPTION_ID, OPTION_URL, CHAIN_ID)
    assert found.raw == option()
    assert sent(http) == [BY_ID]


@pytest.mark.parametrize(
    ("given", "error"),
    [
        (None, TypeError),
        (5, TypeError),
        ("", ValueError),
        ("not-a-uuid", ValueError),
        (f"{OPTION_ID}/", ValueError),
        (f"{OPTION_ID}?x=1", ValueError),
        (f"../{OPTION_ID}", ValueError),
    ],
    ids=["None", "int", "empty", "not-a-uuid", "slash", "query", "path"],
)
def test_a_bad_id_is_refused_before_any_request(
    client: Client, http: HttpMock, given: object, error: type[Exception]
):
    with pytest.raises(error, match=r"^option_id"):
        client.get_option_instrument_data_by_id(given)  # pyright: ignore[reportArgumentType] -- refused input
    assert http.calls == []


def test_a_404_is_option_not_found_carrying_the_id(client: Client, http: HttpMock):
    http.get(OPTION_URL, status=404, json={"detail": "Not found."})

    with pytest.raises(OptionNotFoundError) as raised:
        client.get_option_instrument_data_by_id(OPTION_ID.upper())

    error = raised.value
    assert error.option_id == OPTION_ID
    assert (error.symbol, error.expiration_date, error.strike_price, error.option_type) == (
        None,
        None,
        None,
        None,
    )
    assert OPTION_ID in str(error)
    assert not isinstance(error.__cause__, RequestRefusedError)
    assert not isinstance(error.__context__, RequestRefusedError)
    assert sent(http) == [BY_ID]


@pytest.mark.parametrize("status", [403, 500])
def test_any_other_refusal_raises_unchanged(client: Client, http: HttpMock, status: int):
    http.get(OPTION_URL, status=status, json={"detail": "synthetic"})

    with pytest.raises(RequestRefusedError) as raised:
        client.get_option_instrument_data_by_id(OPTION_ID)

    assert raised.value.status == status


def without(field: str) -> dict[str, Any]:
    record = option()
    del record[field]
    return record


@pytest.mark.parametrize(
    ("answer", "field"),
    [
        (page(option()), "id"),
        ({}, "id"),
        (without("id"), "id"),
        (without("url"), "url"),
    ],
    ids=["list-page", "empty-object", "no-id", "no-url"],
)
def test_an_answer_without_an_id_or_url_raises_naming_the_field(
    client: Client, http: HttpMock, answer: Any, field: str
):
    http.get(OPTION_URL, json=answer)

    with pytest.raises(IncompleteResponseError) as raised:
        client.get_option_instrument_data_by_id(OPTION_ID)

    assert (raised.value.field, raised.value.subject) == (field, OPTION_ID)


def test_an_answer_that_isnt_an_object_is_unreadable(client: Client, http: HttpMock):
    http.get(OPTION_URL, json=[option()])

    with pytest.raises(UnreadableFieldError):
        client.get_option_instrument_data_by_id(OPTION_ID)


def test_the_record_of_another_option_is_unexpected(client: Client, http: HttpMock):
    answer = {**option(), "id": OTHER_OPTION_ID}
    http.get(OPTION_URL, json=answer)

    with pytest.raises(
        UnexpectedResponseError,
        match=rf": the answer holds the record of another option; {re.escape(ANSWER_CLAUSE)}$",
    ) as raised:
        client.get_option_instrument_data_by_id(OPTION_ID)

    assert (raised.value.status, raised.value.body) == (None, answer)
    assert sent(http) == [BY_ID]


def test_the_record_naming_the_id_in_upper_case_is_the_option(client: Client, http: HttpMock):
    http.get(OPTION_URL, json={**option(), "id": OPTION_ID.upper()})

    found = client.get_option_instrument_data_by_id(OPTION_ID)

    assert found.url == OPTION_URL


def test_the_read_by_id_returns_an_inactive_option(client: Client, http: HttpMock):
    # A synthetic state: every captured option record is "active".
    http.get(OPTION_URL, json={**option(), "state": "inactive"})

    assert client.get_option_instrument_data_by_id(OPTION_ID).state == "inactive"
