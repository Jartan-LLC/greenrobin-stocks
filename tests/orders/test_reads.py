"""The one-order read rule: a 2xx answer with no order id is an unexpected answer."""

import re
from dataclasses import dataclass

import pytest

from greenrobin_stocks._models.errors import UnreadableFieldError
from greenrobin_stocks._orders.reads import order_of_read
from greenrobin_stocks._request import JSONValue, UnexpectedResponseError
from greenrobin_stocks._request.entries import Answer
from tests.support import ANSWER_CLAUSE

pytestmark = pytest.mark.unit

URL = "https://api.robinhood.com/orders/"


@dataclass(frozen=True)
class _Order:
    id: str | None
    state: str | None


def _builder(payload: JSONValue | None) -> _Order:
    """Build like a model: refuse a non-object or an unreadable ``state``; read ``""`` as text."""
    if not isinstance(payload, dict):
        raise UnreadableFieldError(model="_Order", path=None, expected="a JSON object")
    order_id, state = payload.get("id"), payload.get("state")
    if state is not None and not isinstance(state, str):
        raise UnreadableFieldError(model="_Order", path="state", expected="a string")
    return _Order(order_id if isinstance(order_id, str) else None, state)


def _blank_builder(payload: JSONValue | None) -> _Order:
    """Build an order with no id whatever the answer holds, as a model reading ``id`` as unset."""
    del payload
    return _Order(None, None)


def test_an_answer_with_an_id_is_returned_as_built() -> None:
    order = order_of_read(Answer(200, {"id": "a1", "state": "filled"}), _builder, url=URL)

    assert order == _Order("a1", "filled")


@pytest.mark.parametrize(
    "value", [{}, {"id": None}, {"state": "filled"}], ids=["empty", "null-id", "no-id"]
)
def test_an_object_with_no_id_raises_with_the_answer_as_received(value: JSONValue) -> None:
    with pytest.raises(UnexpectedResponseError) as raised:
        order_of_read(Answer(200, value), _builder, url=URL)

    error = raised.value
    assert (error.method, error.url, error.status) == ("GET", URL, 200)
    assert error.body is value
    assert str(error) == (
        f"unexpected answer: GET {URL}, status 200: the answer has no order id; {ANSWER_CLAUSE}"
    )
    assert error.__cause__ is None


def test_the_status_is_the_answers_own() -> None:
    with pytest.raises(UnexpectedResponseError) as raised:
        order_of_read(Answer(203, {}), _builder, url=URL)

    assert raised.value.status == 203


def test_an_object_with_no_id_raises_before_the_builder_reads_its_fields() -> None:
    value: JSONValue = {"state": 7}

    with pytest.raises(UnexpectedResponseError) as raised:
        order_of_read(Answer(200, value), _builder, url=URL)

    assert raised.value.body is value


def test_a_built_order_with_no_id_raises() -> None:
    value: JSONValue = {"id": "a1"}

    with pytest.raises(UnexpectedResponseError) as raised:
        order_of_read(Answer(200, value), _blank_builder, url=URL)

    assert raised.value.body is value
    assert str(raised.value).endswith(f": the answer has no order id; {ANSWER_CLAUSE}")


def test_a_built_order_with_an_empty_id_raises() -> None:
    with pytest.raises(
        UnexpectedResponseError, match=rf": the answer has no order id; {re.escape(ANSWER_CLAUSE)}$"
    ):
        order_of_read(Answer(200, {"id": ""}), _builder, url=URL)


@pytest.mark.parametrize("value", [[], "x", None], ids=["list", "str", "null"])
def test_an_answer_that_isnt_an_object_raises_the_builders_error(value: JSONValue) -> None:
    with pytest.raises(
        UnreadableFieldError, match=rf"^_Order: expected a JSON object; {re.escape(ANSWER_CLAUSE)}$"
    ):
        order_of_read(Answer(200, value), _builder, url=URL)


def test_an_object_with_an_id_and_an_unreadable_field_raises_the_builders_error() -> None:
    with pytest.raises(
        UnreadableFieldError,
        match=rf"^_Order.state: expected a string; {re.escape(ANSWER_CLAUSE)}$",
    ):
        order_of_read(Answer(200, {"id": "a1", "state": 7}), _builder, url=URL)
