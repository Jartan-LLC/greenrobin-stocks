"""Every page or an exception, and unreadable values that raise (AC-001-2, 4b, 5, AC-002-1d, 3d).

A failed or malformed page raises the request path's exception and returns no list, for
each of the four list reads; a failed details read raises with Robinhood's status and body;
a value a field can't read raises naming the model and the field, never the value.
"""

from typing import Any

import pytest

from greenrobin_stocks import (
    Client,
    RequestRefusedError,
    UnexpectedResponseError,
    UnreadableFieldError,
)
from greenrobin_stocks._models.base import Model
from tests.banking.bank_reads.support import (
    LIST_IDS,
    LISTS,
    RELATIONSHIP_ID,
    RELATIONSHIPS,
    UNIFIED_TRANSFERS,
    call,
    info_url,
    only_get,
    page,
    relationship,
    unified_record,
)
from tests.conftest import HttpMock

pytestmark = pytest.mark.unit

ListRead = tuple[str, str, dict[str, Any], str, type[Model]]


@pytest.fixture(params=LISTS, ids=LIST_IDS)
def list_read(request: pytest.FixtureRequest) -> ListRead:
    """One of the four list reads: its case id, method, arguments, URL and model."""
    return request.param


def assert_value_absent(error: UnreadableFieldError, value: str) -> None:
    """The conversion error's message holds no trace of the value it couldn't read."""
    assert value not in str(error)
    assert value not in error.args[0]


# AC-001-2, AC-002-1d


def test_a_failed_second_page_raises_and_returns_no_list(
    client: Client, http: HttpMock, list_read: ListRead
):
    _, name, kwargs, url, _ = list_read
    link = f"{url}?cursor=page2"
    http.get(url, json=page({"marker": "1a"}, link=link))
    http.get(link, json={"detail": "synthetic"}, status=500)

    with pytest.raises(RequestRefusedError) as caught:
        call(client, name, **kwargs)

    assert caught.value.status == 500
    assert caught.value.body == {"detail": "synthetic"}
    assert len(http.calls) == 2


def test_a_first_page_without_results_raises(client: Client, http: HttpMock, list_read: ListRead):
    _, name, kwargs, url, _ = list_read
    http.get(url, json={"next": None})

    with pytest.raises(UnexpectedResponseError) as caught:
        call(client, name, **kwargs)

    assert caught.value.status == 200
    only_get(http, url)


# AC-001-4b and the details read's malformed answers


def test_an_unknown_bank_id_raises_with_the_status_and_body(client: Client, http: HttpMock):
    http.get(info_url(RELATIONSHIP_ID), json={"detail": "synthetic"}, status=404)

    with pytest.raises(RequestRefusedError) as caught:
        client.get_bank_account_info(RELATIONSHIP_ID)

    assert caught.value.status == 404
    assert caught.value.body == {"detail": "synthetic"}
    only_get(http, info_url(RELATIONSHIP_ID))


def test_an_empty_details_answer_raises(client: Client, http: HttpMock):
    http.get(info_url(RELATIONSHIP_ID), body=b"")

    with pytest.raises(UnexpectedResponseError):
        client.get_bank_account_info(RELATIONSHIP_ID)

    only_get(http, info_url(RELATIONSHIP_ID))


def test_a_details_answer_that_is_not_an_object_raises_naming_the_model(
    client: Client, http: HttpMock
):
    http.get(info_url(RELATIONSHIP_ID), json=[1])

    with pytest.raises(UnreadableFieldError) as caught:
        client.get_bank_account_info(RELATIONSHIP_ID)

    assert str(caught.value).startswith("BankAccount")


# AC-001-5


@pytest.mark.parametrize(("field", "value"), [("initial_deposit", "abc"), ("verified", "maybe")])
def test_an_unreadable_listed_bank_account_field_raises_without_the_value(
    client: Client, http: HttpMock, field: str, value: str
):
    http.get(RELATIONSHIPS, json=page(relationship() | {field: value}))

    with pytest.raises(UnreadableFieldError) as caught:
        client.get_linked_bank_accounts()

    assert str(caught.value).startswith(f"BankAccount.{field}:")
    assert_value_absent(caught.value, value)


@pytest.mark.parametrize(("field", "value"), [("initial_deposit", "abc"), ("verified", "maybe")])
def test_an_unreadable_bank_account_detail_raises_without_the_value(
    client: Client, http: HttpMock, field: str, value: str
):
    http.get(info_url(RELATIONSHIP_ID), json=relationship() | {field: value})

    with pytest.raises(UnreadableFieldError) as caught:
        client.get_bank_account_info(RELATIONSHIP_ID)

    assert str(caught.value).startswith(f"BankAccount.{field}:")
    assert_value_absent(caught.value, value)


# AC-002-3d


def test_an_unreadable_unified_amount_raises_without_the_value(client: Client, http: HttpMock):
    http.get(UNIFIED_TRANSFERS, json=page(unified_record(amount="abc")))

    with pytest.raises(UnreadableFieldError) as caught:
        client.get_unified_transfers()

    assert str(caught.value).startswith("UnifiedTransfer.amount:")
    assert_value_absent(caught.value, "abc")
