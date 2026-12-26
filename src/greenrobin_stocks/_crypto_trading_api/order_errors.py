"""The exceptions an official-API crypto order raises, and the mapping of failures after it is sent.

Once an order's POST is sent or tried, the caller can't always tell whether Robinhood placed
it, so every failure from then on carries the client order id the POST sent. Each kind the
request path raises, and the ``UnexpectedResponseError`` a 2xx answer that isn't a readable
order raises, is raised as its subclass here: catchable as that kind, as on any request, and
as ``CryptoApiOrderSentError``, with the kind's message, notes and attributes kept and the id
added as ``client_order_id``. A failure after which the order may have been placed says so as
an app order's does: a note built from ``CRYPTO_API_PLACED_OUTCOME``, a success answer whose
body isn't JSON or is nested too deeply to decode included, or, for any other success answer
that can't be read as the order, such as one with no body or ``{}``, the end of its message.
"""

from collections.abc import Callable
from typing import Literal

from greenrobin_stocks._core import GreenrobinStocksError
from greenrobin_stocks._crypto_trading_api.errors import CryptoApiKeysRefusedError
from greenrobin_stocks._request import (
    ConnectionFailedError,
    RequestRefusedError,
    RequestTimeoutError,
    RetryLaterError,
    UnexpectedResponseError,
)

IncrementField = Literal["asset_increment", "quote_increment"]
"""The trading pair's fields a placement checks a value against."""

# A lowercase clause with no full stop, as ``_request/entries.py``'s outcomes are, so
# ``noting_outcome`` and ``unreadable_reply`` take ``placed_outcome``'s as they take those.
CRYPTO_API_PLACED_OUTCOME = (
    "the order may have been placed, so look for its client_order_id in "
    "get_all_crypto_api_orders() before placing it again"
)


def placed_outcome(client_order_id: str) -> str:
    """Return ``CRYPTO_API_PLACED_OUTCOME`` naming the POST's ``client_order_id``, still a clause.

    >>> placed_outcome("1b4e28ba-2fa1-41d2-883f-0016d3cca427")  # doctest: +NORMALIZE_WHITESPACE
    'the order may have been placed, so look for its client_order_id in
    get_all_crypto_api_orders() before placing it again; its client_order_id is
    1b4e28ba-2fa1-41d2-883f-0016d3cca427'
    """
    return f"{CRYPTO_API_PLACED_OUTCOME}; its client_order_id is {client_order_id}"


class CryptoApiOrderSentError(GreenrobinStocksError):
    """An official-API crypto order's POST was sent or tried, then the call failed.

    Robinhood may have placed the order, and the library never sends it again: before placing it
    again, look for ``client_order_id`` among the orders ``get_all_crypto_api_orders(symbol=...)``
    returns for the order's pair. Only a connection that failed before the POST went out
    (refused, or a connect or pool timeout) rules the order out, and it raises this too. Look
    after a 401 (``CryptoApiOrderKeysRefusedError``) or another 4xx refusal
    (``CryptoApiOrderRefusedError``) as well. The library takes those as the order not placed,
    but that is not yet checked live for a 401 or for every other 4xx; the Limitations page says
    what was seen. An intermediary's 4xx after the order reached Robinhood isn't ruled out
    either. A 408 or 409 isn't taken that way: like a 5xx, it may answer an order Robinhood
    took, as for each POST whose failure carries the library's note that Robinhood may have
    acted. The exception raised is always a subclass that is also the library's kind for that
    failure, so ``except RequestTimeoutError`` catches a timeout as on any request.

    An interrupted placement raises none of these, and so carries no id: a cancelled task, a
    timeout around an ``AsyncClient`` call (``asyncio.timeout``, ``asyncio.wait_for``) or
    ``KeyboardInterrupt`` propagates as it is, and the POST may already have gone out. To know
    the id then, give the placement your own ``client_order_id`` and keep it: before placing
    the order again, look for it among the orders ``get_all_crypto_api_orders(symbol=...)``
    returns for the order's pair. Without one, note the time before each placement, then read
    ``get_all_crypto_api_orders(symbol=..., created_at_start=...)`` from that time and look
    for an order with the same symbol, side and amount; that list includes the orders placed
    in the Robinhood app or through the library's other crypto order methods.

    After a 4xx answer other than a 408 or 409, a 401 and a 429 included, or a connection that
    failed before the POST went out, the exception carries no note. After any other failure it
    carries the note "The order may have been placed, so look for its client_order_id in
    get_all_crypto_api_orders() before placing it again; its client_order_id is
    <client_order_id>.", a success answer whose body isn't JSON or is nested too deeply to decode
    included. Any other success answer that can't be read as the order, such as one with no body
    or ``{}``, carries no note: its message ends with those words instead.

    Attributes:
        client_order_id: The client order id the POST carried.
    """

    client_order_id: str

    def __init__(self, message: str, *, client_order_id: str) -> None:
        """Build the exception with its ``message`` and the POST's ``client_order_id``.

        Args:
            message: What failed, without the client order id.
            client_order_id: The client order id the POST carried.
        """
        super().__init__(message)
        self.client_order_id = client_order_id


def _keep_sent(error: CryptoApiOrderSentError, sent: Exception, client_order_id: str) -> None:
    # The request path's kinds keep no reason attribute, so the kind's message and
    # attributes, its notes included, are copied rather than rebuilt from its keywords.
    Exception.__init__(error, str(sent))
    vars(error).update(vars(sent))
    error.client_order_id = client_order_id


class CryptoApiOrderRefusedError(RequestRefusedError, CryptoApiOrderSentError):
    """Robinhood answered an official-API crypto order's POST with a failure status.

    A ``RequestRefusedError`` (a 4xx other than 401 and 429, a 5xx other than 503, or a redirect,
    which isn't followed) carrying the client order id; ``status`` and ``body`` hold Robinhood's
    answer. A 4xx other than a 408 or 409, with Robinhood's reason in ``body``, is taken as the
    order not placed; after a 408, a 409, a 5xx or a redirect the order may have been placed. Either
    way, look for ``client_order_id`` before placing the order again, as ``CryptoApiOrderSentError``
    says.
    """

    def __init__(self, sent: RequestRefusedError, *, client_order_id: str) -> None:
        """Build the exception from the refusal raised and the order's client order id.

        Args:
            sent: The refusal the request path raised.
            client_order_id: The client order id the POST carried.
        """
        _keep_sent(self, sent, client_order_id)


class CryptoApiOrderRetryLaterError(RetryLaterError, CryptoApiOrderSentError):
    """Robinhood answered an official-API crypto order 429 or 503; it isn't sent again.

    A ``RetryLaterError`` carrying the client order id; ``retry_after`` holds the wait asked.
    """

    def __init__(self, sent: RetryLaterError, *, client_order_id: str) -> None:
        """Build the exception from the answer raised and the order's client order id.

        Args:
            sent: The ``RetryLaterError`` the request path raised.
            client_order_id: The client order id the POST carried.
        """
        _keep_sent(self, sent, client_order_id)


class CryptoApiOrderKeysRefusedError(CryptoApiKeysRefusedError, CryptoApiOrderSentError):
    """Robinhood refused the keys or the signature of an official-API crypto order (401).

    A ``CryptoApiKeysRefusedError`` carrying the client order id; nothing is sent again, and
    the order is taken as not placed. Check the keys and the machine's clock, and look for
    ``client_order_id`` before placing the order again, as ``CryptoApiOrderSentError`` says.
    """

    def __init__(self, sent: CryptoApiKeysRefusedError, *, client_order_id: str) -> None:
        """Build the exception from the refusal raised and the order's client order id.

        Args:
            sent: The ``CryptoApiKeysRefusedError`` the signed request raised.
            client_order_id: The client order id the POST carried.
        """
        _keep_sent(self, sent, client_order_id)


class CryptoApiOrderTimeoutError(RequestTimeoutError, CryptoApiOrderSentError):
    """An official-API crypto order's POST got no answer in time; it isn't sent again.

    A ``RequestTimeoutError`` carrying the client order id.
    """

    def __init__(self, sent: RequestTimeoutError, *, client_order_id: str) -> None:
        """Build the exception from the timeout raised and the order's client order id.

        Args:
            sent: The timeout the request path raised.
            client_order_id: The client order id the POST carried.
        """
        _keep_sent(self, sent, client_order_id)


class CryptoApiOrderConnectionFailedError(ConnectionFailedError, CryptoApiOrderSentError):
    """An official-API crypto order's POST failed in transport; it isn't sent again.

    A ``ConnectionFailedError`` carrying the client order id.
    """

    def __init__(self, sent: ConnectionFailedError, *, client_order_id: str) -> None:
        """Build the exception from the failure raised and the order's client order id.

        Args:
            sent: The connection failure the request path raised.
            client_order_id: The client order id the POST carried.
        """
        _keep_sent(self, sent, client_order_id)


class CryptoApiOrderUnexpectedResponseError(UnexpectedResponseError, CryptoApiOrderSentError):
    """Robinhood answered an official-API crypto order with a body that isn't a readable order.

    An ``UnexpectedResponseError`` carrying the client order id: the answer isn't JSON, can't
    be read as an order (no JSON object, or a field the model can't read; chained from the
    ``UnreadableFieldError``), or reads as an order with no ``id``, such as ``{}``.
    ``status`` and ``body`` hold the answer. The answer's status was a success, so the
    message says the order may have been placed, or, for a body that can't be decoded as JSON,
    a note does.
    """

    def __init__(self, sent: UnexpectedResponseError, *, client_order_id: str) -> None:
        """Build the exception from the answer raised and the order's client order id.

        Args:
            sent: The ``UnexpectedResponseError`` the request path raised.
            client_order_id: The client order id the POST carried.
        """
        _keep_sent(self, sent, client_order_id)


# Each kind a POST or reading its answer raises, with its subclass above, the most specific
# kind first. The constructors are typed ``Callable[..., ...]``: each takes only its own kind
# as ``sent``, so pyright refuses every one against a ``Protocol`` taking any ``Exception``.
_SUBCLASSES: tuple[tuple[type[Exception], Callable[..., CryptoApiOrderSentError]], ...] = (
    (CryptoApiKeysRefusedError, CryptoApiOrderKeysRefusedError),
    (RetryLaterError, CryptoApiOrderRetryLaterError),
    (RequestRefusedError, CryptoApiOrderRefusedError),
    (RequestTimeoutError, CryptoApiOrderTimeoutError),
    (ConnectionFailedError, CryptoApiOrderConnectionFailedError),
    (UnexpectedResponseError, CryptoApiOrderUnexpectedResponseError),
)

# What a placement catches after its POST: taken from the mapping, so no kind it catches lacks
# a subclass.
SENT_KINDS: tuple[type[Exception], ...] = tuple(kind for kind, _ in _SUBCLASSES)


def sent_error(error: Exception, client_order_id: str) -> CryptoApiOrderSentError:
    """Return the subclass of ``error``'s kind carrying ``client_order_id``.

    Args:
        error: An exception the order's POST, or reading its answer, raised: one of
            ``SENT_KINDS``.
        client_order_id: The client order id the POST carried.

    Returns:
        The matching exported subclass, the most specific kind first.

    Raises:
        AssertionError: ``error`` is of no kind in the mapping, a bug in the caller: a
            placement catches only ``SENT_KINDS``, which the mapping gives.
    """
    for kind, subclass in _SUBCLASSES:
        if isinstance(error, kind):
            return subclass(error, client_order_id=client_order_id)
    msg = (
        f"no sent-error subclass for {type(error).__name__}; this is a bug in "
        "greenrobin-stocks: report it at https://github.com/Jartan-LLC/greenrobin-stocks/issues"
    )
    raise AssertionError(msg)
