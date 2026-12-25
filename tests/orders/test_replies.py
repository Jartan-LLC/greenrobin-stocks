"""The one reader of a POST's success reply and the outcome texts beside it."""

from dataclasses import dataclass

import pytest

from greenrobin_stocks._models.errors import UnreadableFieldError
from greenrobin_stocks._request import JSONValue, UnexpectedResponseError
from greenrobin_stocks._request.entries import (
    CANCEL_OUTCOME,
    PLACED_OUTCOME,
    Answer,
    reply_record,
    unreadable_reply,
)
from tests.support import ANSWER_CLAUSE

pytestmark = pytest.mark.unit

URL = "https://api.robinhood.com/orders/"
OUTCOME = "the thing may have been done"


@dataclass(frozen=True)
class _Record:
    id: str | None


def _builder(payload: JSONValue | None) -> _Record:
    if not isinstance(payload, dict):
        raise UnreadableFieldError(model="_Record", path=None, expected="a JSON object")
    value = payload.get("id")
    return _Record(value if isinstance(value, str) else None)


def _read(answer: Answer, outcome: str | None = OUTCOME) -> _Record:
    return reply_record(
        answer, _builder, lambda record: record.id, url=URL, record="a record", outcome=outcome
    )


def test_the_placed_outcome_says_what_to_read_before_placing_again() -> None:
    assert PLACED_OUTCOME == (
        "the order may have been placed, so read the open orders and the recent order history "
        "before placing it again"
    )


def test_the_cancel_outcome_says_what_to_read_before_cancelling_again() -> None:
    assert CANCEL_OUTCOME == (
        "the cancel may have been accepted, so read the order back before cancelling it again"
    )


@pytest.mark.parametrize("text", [PLACED_OUTCOME, CANCEL_OUTCOME])
def test_each_outcome_is_a_lowercase_clause_with_no_full_stop(text: str) -> None:
    assert text[:1].islower()
    assert not text.endswith(".")


def test_a_readable_record_with_an_id_is_returned_as_built() -> None:
    record = _read(Answer(201, {"id": "a1"}))

    assert record == _Record("a1")


def test_a_reply_with_no_body_raises_with_body_none() -> None:
    with pytest.raises(UnexpectedResponseError) as raised:
        _read(Answer(200, None))

    error = raised.value
    assert (error.method, error.url, error.status, error.body) == ("POST", URL, 200, None)
    assert str(error) == (
        f"unexpected answer: POST {URL}, status 200: the reply can't be read as a record "
        f"(it has no body); {OUTCOME}; {ANSWER_CLAUSE}"
    )
    assert error.__cause__ is None


@pytest.mark.parametrize("value", [[], "x", 0], ids=["list", "str", "number"])
def test_a_reply_the_builder_refuses_raises_chained_from_its_error(value: JSONValue) -> None:
    with pytest.raises(UnexpectedResponseError) as raised:
        _read(Answer(201, value))

    error = raised.value
    assert error.body is value
    assert error.status == 201
    assert str(error).endswith(
        f"the reply can't be read as a record (_Record: expected a JSON object); {OUTCOME}; "
        f"{ANSWER_CLAUSE}"
    )
    assert isinstance(error.__cause__, UnreadableFieldError)


@pytest.mark.parametrize("value", [{}, {"id": None}, {"id": ""}], ids=["absent", "null", "empty"])
def test_a_reply_with_no_id_raises_with_the_reply_as_received(value: JSONValue) -> None:
    with pytest.raises(UnexpectedResponseError) as raised:
        _read(Answer(201, value))

    error = raised.value
    assert error.body is value
    assert str(error).endswith(
        f"the reply can't be read as a record (it has no id); {OUTCOME}; {ANSWER_CLAUSE}"
    )
    assert error.__cause__ is None


def test_no_outcome_puts_the_report_clause_right_after_the_reason() -> None:
    with pytest.raises(UnexpectedResponseError) as raised:
        _read(Answer(201, {}), outcome=None)

    assert str(raised.value).endswith(
        f"the reply can't be read as a record (it has no id); {ANSWER_CLAUSE}"
    )


def test_unreadable_reply_builds_the_one_form_for_a_caller_that_reads_the_reply_itself() -> None:
    value: JSONValue = {"detail": "nope"}

    error = unreadable_reply(
        Answer(202, value), url=URL, record="an order", reason="why", outcome=OUTCOME
    )

    assert (error.method, error.status, error.body) == ("POST", 202, value)
    assert str(error) == (
        f"unexpected answer: POST {URL}, status 202: the reply can't be read as an order (why); "
        f"{OUTCOME}; {ANSWER_CLAUSE}"
    )
