"""The one reader of a cancel's success reply every order area's cancel sends through."""

from dataclasses import dataclass, field

import pytest

from greenrobin_stocks._orders.cancels import cancel_reply
from greenrobin_stocks._request import JSONValue, UnexpectedResponseError
from greenrobin_stocks._request.entries import CANCEL_OUTCOME, Answer, unreadable_reply

pytestmark = pytest.mark.unit

URL = "https://api.robinhood.com/orders/00000000-0000-4000-8000-000000000000/cancel/"
ORDER = object()


@dataclass
class Reader:
    """An area's reply reader that records each call and returns ``ORDER``."""

    calls: list[tuple[Answer, str, str]] = field(default_factory=list[tuple[Answer, str, str]])

    def __call__(self, answer: Answer, *, url: str, outcome: str) -> object:
        self.calls.append((answer, url, outcome))
        return ORDER


@pytest.mark.parametrize("value", [None, {}], ids=["no body", "empty object"])
def test_an_empty_reply_is_none_and_is_not_read(value: JSONValue | None):
    reader = Reader()

    assert cancel_reply(Answer(200, value), URL, reader) is None
    assert reader.calls == []


@pytest.mark.parametrize(
    "value",
    [{"id": "x"}, {"detail": "no id"}, [], "", 0],
    ids=["order", "object with no id", "empty list", "empty string", "zero"],
)
def test_any_other_reply_is_read_once_with_the_url_and_the_cancel_outcome(value: JSONValue):
    reader = Reader()
    answer = Answer(200, value)

    assert cancel_reply(answer, URL, reader) is ORDER
    assert reader.calls == [(answer, URL, CANCEL_OUTCOME)]


def test_the_readers_refusal_passes_through_unchanged():
    answer = Answer(200, {"detail": "x"})
    refusal = unreadable_reply(
        answer, url=URL, record="an order", reason="it has no id", outcome=CANCEL_OUTCOME
    )

    def refusing(answer: Answer, *, url: str, outcome: str) -> object:
        raise refusal

    with pytest.raises(UnexpectedResponseError) as raised:
        cancel_reply(answer, URL, refusing)

    assert raised.value is refusal
