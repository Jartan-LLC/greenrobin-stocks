"""The futures cancel checks its id and reads its reply as every other order area's cancel does.

``cancel_futures_order`` checks ``order_id`` with ``_orders.ids.check_order_id``, untrimmed, before
any request, the futures accounts read included. Its success reply goes through ``reply_record``
with the cancel outcome, so an object with no ``orderId`` raises the same message the stock,
option and app crypto cancels raise. The ``Rh-Contract-Protected`` header is named only where it
is bound, and in the event-contract note on why those requests don't carry it.
"""

from pathlib import Path
from typing import Any

import pytest

import greenrobin_stocks
from greenrobin_stocks import Client, UnexpectedResponseError
from greenrobin_stocks._request.entries import CANCEL_OUTCOME
from tests.conftest import HttpMock, posts
from tests.futures.fixtures.futures_cancels import cancel_url
from tests.futures.fixtures.futures_payloads import ACCOUNTS_URL, ORDER_ID, account, page

pytestmark = pytest.mark.unit

NOT_AN_ID = r"^order_id must be one or more ASCII letters, digits or '-'$"
HEADER = "Rh-Contract-Protected"
PACKAGE = Path(greenrobin_stocks.__file__).parent


@pytest.fixture
def futures_account(http: HttpMock) -> None:
    http.get(ACCOUNTS_URL, json=page(account()))


@pytest.mark.parametrize(
    "order_id",
    [
        pytest.param(f" {ORDER_ID} ", id="surrounding-spaces"),
        pytest.param("a;b", id="semicolon"),
        pytest.param("a\N{DIVISION SLASH}b", id="non-ascii-slash"),
        pytest.param("\N{LATIN SMALL LETTER E WITH ACUTE}", id="non-ascii-letter"),
    ],
)
def test_an_id_check_order_id_refuses_raises_value_error_with_nothing_sent(
    client: Client, http: HttpMock, order_id: str
):
    with pytest.raises(ValueError, match=NOT_AN_ID):
        client.cancel_futures_order(order_id)

    assert http.calls == []


def test_an_id_that_isnt_a_str_raises_type_error_naming_its_type(client: Client, http: HttpMock):
    with pytest.raises(TypeError, match=r"^order_id must be a str, not int$"):
        client.cancel_futures_order(5)  # type: ignore[arg-type]

    assert http.calls == []


@pytest.mark.usefixtures("futures_account")
@pytest.mark.parametrize(
    "answer",
    [pytest.param({"status": "ok"}, id="no-order-id"), pytest.param({"orderId": ""}, id="empty")],
)
def test_an_id_less_reply_raises_reply_records_error_ending_with_the_outcome(
    client: Client, http: HttpMock, answer: dict[str, Any]
):
    http.post(cancel_url(), json=answer)

    with pytest.raises(UnexpectedResponseError) as raised:
        client.cancel_futures_order(ORDER_ID)

    assert str(raised.value).endswith(
        f"the reply can't be read as an order (it has no id); {CANCEL_OUTCOME}"
    )
    assert raised.value.body == answer
    assert len(posts(http)) == 1


@pytest.mark.usefixtures("futures_account")
@pytest.mark.parametrize(
    "reply", [pytest.param({"body": ""}, id="no-body"), pytest.param({"json": {}}, id="empty")]
)
def test_an_empty_reply_returns_none(client: Client, http: HttpMock, reply: dict[str, Any]):
    http.post(cancel_url(), **reply)

    assert client.cancel_futures_order(ORDER_ID) is None


def test_the_futures_header_is_named_only_where_it_is_bound_and_in_the_event_contract_note():
    naming = sorted(
        path.relative_to(PACKAGE).as_posix()
        for path in PACKAGE.rglob("*.py")
        if HEADER in path.read_text(encoding="utf-8")
    )

    assert naming == [
        "_futures/_reads/event_contract_routines.py",
        "_futures/_reads/futures_requests.py",
    ]
