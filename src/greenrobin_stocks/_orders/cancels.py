"""The cancel rules every order area's cancel shares: the note, and an empty reply as accepted.

The stock, option, app-crypto and futures single cancels send their POST and read its reply
with :func:`noted_cancel`, so a failure Robinhood may have acted on carries the cancel note in
every area. The official Crypto Trading API's single cancel adds the same note through
``noting_outcome`` in its own send step, since it reads its reply its own way. Cancel-all's
cancels, the official API's included, send bare, since the run counts their failures, and read
their reply with :func:`cancel_reply` or, on the official API, that same send step. Each area
passes its own reader, which builds its order and refuses a reply that holds no order with an
id.
"""

from typing import Protocol, TypeVar

from greenrobin_stocks._core import Routine
from greenrobin_stocks._request.entries import CANCEL_OUTCOME, Answer, noting_outcome

_O_co = TypeVar("_O_co", covariant=True)


class _ReplyReader(Protocol[_O_co]):
    def __call__(self, answer: Answer, *, url: str, outcome: str) -> _O_co: ...


def cancel_reply(answer: Answer, url: str, reader: _ReplyReader[_O_co]) -> _O_co | None:
    """Read a cancel's success reply: ``None`` for no body or ``{}``, else the order it holds.

    Args:
        answer: The cancel POST's judged answer.
        url: The URL the POST was sent to.
        reader: The area's reply reader, called with ``url`` and ``CANCEL_OUTCOME``.

    Returns:
        ``None`` when Robinhood answers with no body or ``{}``, its reply to an accepted
        cancel; otherwise the order ``reader`` read.

    Raises:
        UnexpectedResponseError: As ``reader`` raises it: the reply isn't an order with an id.
            Robinhood may have cancelled the order, and ``body`` holds the reply.
    """
    if answer.value is None or answer.value == {}:
        return None
    return reader(answer, url=url, outcome=CANCEL_OUTCOME)


def noted_cancel(
    post: Routine[Answer], url: str, reader: _ReplyReader[_O_co]
) -> Routine[_O_co | None]:
    """Send a single cancel's POST inside ``noting_outcome``, then read its reply outside it.

    The reply is read outside the noted step, so an unreadable reply, whose message already ends
    with the cancel outcome, gets no second, duplicate note.

    Args:
        post: The cancel's POST routine, not yet started.
        url: The URL ``post`` sends to.
        reader: The area's reply reader, as :func:`cancel_reply` takes it.

    Returns:
        What :func:`cancel_reply` returns for the POST's answer.

    Raises:
        RequestFailedError: ``post``'s. Once the POST was sent, every failure carries the note
            that the cancel may have been accepted, except a 4xx refusal other than a 408 or a
            409.
        UnexpectedResponseError: As :func:`cancel_reply` raises it, with no note.
    """
    answer = yield from noting_outcome(post, url, CANCEL_OUTCOME)
    return cancel_reply(answer, url, reader)
