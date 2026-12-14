"""The one-order read rule every order area shares: an answer with no order id isn't an order.

Stock, option, app-crypto and official-API order reads pass their 2xx answer through
:func:`order_of_read`. A JSON object with no ``id``, such as an error message sent with a
success status, would build an order of ``None`` fields, so it raises
``UnexpectedResponseError`` instead; an answer that isn't an object goes to the area's builder,
which raises ``UnreadableFieldError`` for it, as for any answer that should be one record.
"""

from collections.abc import Callable
from typing import Protocol, TypeVar

from greenrobin_stocks._request import JSONValue, UnexpectedResponseError
from greenrobin_stocks._request.entries import Answer


class _Identified(Protocol):
    @property
    def id(self) -> str | None: ...


_O = TypeVar("_O", bound=_Identified)


def order_of_read(answer: Answer, builder: Callable[[JSONValue | None], _O], *, url: str) -> _O:
    """Read the 2xx answer to a one-order read as an order with an id.

    An object whose ``id`` is absent or ``null`` raises before ``builder`` reads its other
    fields, so a blank answer is reported as one even if a field can't be read.

    Args:
        answer: The read's judged answer.
        builder: Builds the order from the answer's value.
        url: The URL the GET was sent to.

    Returns:
        The order ``builder`` built.

    Raises:
        UnexpectedResponseError: The answer is an object with no order id, or builds into an
            order whose id is ``None`` or empty; ``status`` and ``body`` are the answer's, as
            received.
        UnreadableFieldError: As ``builder`` raises it, for an answer that isn't an object or
            holds a value a field can't read.
    """
    value = answer.value
    if isinstance(value, dict) and value.get("id") is None:
        raise _no_order_id(answer, url)
    order = builder(value)
    if not order.id:
        raise _no_order_id(answer, url)
    return order


def _no_order_id(answer: Answer, url: str) -> UnexpectedResponseError:
    return UnexpectedResponseError(
        method="GET",
        url=url,
        status=answer.status,
        body=answer.value,
        detail="the answer has no order id",
    )
