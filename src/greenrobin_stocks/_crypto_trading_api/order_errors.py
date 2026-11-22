"""The exceptions an official-API crypto order raises, and the mapping of failures after it is sent.

Once an order's POST has gone out, the caller can't always tell whether Robinhood placed
it, so every failure from then on carries the client order id the POST sent. Each kind the
request path or the model base raises is raised as its subclass here: catchable as that
kind, as on any request, and as ``CryptoApiOrderSentError``, with the kind's message and
attributes kept and the id added as ``client_order_id``. The message leaves the id out,
keeping to what ``docs/logging.md`` says a request exception's message names: the kind of
failure, the method, the redacted URL and the status.
"""

from collections.abc import Callable

from greenrobin_stocks._core import GreenrobinStocksError
from greenrobin_stocks._crypto_trading_api.errors import CryptoApiKeysRefusedError
from greenrobin_stocks._models.base import UnreadableFieldError
from greenrobin_stocks._request import (
    ConnectionFailedError,
    RequestRefusedError,
    RequestTimeoutError,
    RetryLaterError,
    UnexpectedResponseError,
)


class CryptoApiPairUnusableError(GreenrobinStocksError):
    """The trading pair's increment an order needs is absent, zero or negative.

    Raised by an official-API placement after the pair read and before anything else is
    sent: without a usable increment, no value can be checked against it.

    Attributes:
        symbol: The pair's symbol, such as ``"DOGE-USD"``.
        field: The pair's field that can't be used: ``"asset_increment"`` or
            ``"quote_increment"``.
    """

    def __init__(self, symbol: str, field: str) -> None:
        """Build the exception for the pair ``symbol`` and its unusable ``field``.

        Args:
            symbol: The pair's symbol.
            field: The pair's field that can't be used.
        """
        self.symbol = symbol
        self.field = field
        super().__init__(
            f"{symbol}'s {field} is absent, zero or negative, so the pair can't take this order"
        )


class CryptoApiOrderSentError(GreenrobinStocksError):
    """An official-API crypto order's POST went out, then the call failed.

    Robinhood may have placed the order. A 401 (``CryptoApiOrderKeysRefusedError``) or a
    4xx refusal (``CryptoApiOrderRefusedError``) is taken as Robinhood refusing the order,
    which then wasn't placed, but no live run has checked this, and an intermediary's 4xx
    after the order reached Robinhood isn't ruled out. So after any of them, before placing
    the order again, look for ``client_order_id`` among the orders
    ``get_all_crypto_api_orders()`` returns. Each
    exception raised after the POST is also the kind the library raises for that failure, so
    ``except RequestTimeoutError`` catches a timeout as on any request. Only those
    kinds are raised, and they set ``client_order_id``: this class is for ``except``, and one
    built directly has no ``client_order_id``.

    An interrupted placement raises none of these, and so carries no id: a cancelled task, a
    timeout around an ``AsyncClient`` call (``asyncio.timeout``, ``asyncio.wait_for``) or
    ``KeyboardInterrupt`` propagates as it is, and the POST may already have gone out. To know
    the id then, give the placement your own ``client_order_id`` and keep it: before placing
    the order again, look for it among the orders ``get_all_crypto_api_orders()`` returns.
    Without one, note the time before each placement, then read
    ``get_all_crypto_api_orders(created_at_start=...)`` from that time and look for an order
    with the same symbol, side and amount.

    Attributes:
        client_order_id: The client order id the POST carried; the message leaves it out.
    """

    client_order_id: str


# Said of a 2xx answer that can't be read: Robinhood answered with success.
_MAY_BE_PLACED = "; the order may have been placed"


def _keep_sent(
    error: CryptoApiOrderSentError, sent: Exception, client_order_id: str, *, note: str = ""
) -> None:
    # The request path's kinds keep no reason attribute, so the kind's message and
    # attributes are copied rather than rebuilt from its keywords.
    Exception.__init__(error, f"{sent}{note}")
    vars(error).update(vars(sent))
    error.client_order_id = client_order_id


class CryptoApiOrderRefusedError(RequestRefusedError, CryptoApiOrderSentError):
    """Robinhood answered an official-API crypto order's POST with a failure status.

    A ``RequestRefusedError`` (a 4xx other than 401 and 429, a 5xx other than 503, or a
    redirect, which isn't followed) carrying the client order id; ``status`` and ``body``
    hold Robinhood's answer. A 4xx with Robinhood's reason in ``body`` is taken as the order
    not placed; no live run has checked this, and an intermediary's 4xx after the order
    reached Robinhood isn't ruled out. After a 5xx or a redirect the order may have been
    placed. Either way, look for ``client_order_id`` before placing the order again.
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

    A ``CryptoApiKeysRefusedError`` carrying the client order id; nothing is sent again. A
    signed request has no session to renew, so a 401 is taken as Robinhood refusing the key
    or the signature, and the order as not placed; no live run has checked this, and an
    intermediary's 401 after the order reached Robinhood isn't ruled out. Check the keys and
    the machine's clock, and look for ``client_order_id`` before placing the order again.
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
    """Robinhood answered an official-API crypto order with a body that isn't JSON or has no id.

    An ``UnexpectedResponseError`` carrying the client order id: the answer isn't JSON, or
    reads as an order with no ``id``, such as ``{}``. ``status`` and ``body`` hold the answer.
    The answer's status was a success, so the message says the order may have been placed.
    """

    def __init__(self, sent: UnexpectedResponseError, *, client_order_id: str) -> None:
        """Build the exception from the answer raised and the order's client order id.

        Args:
            sent: The ``UnexpectedResponseError`` the request path raised.
            client_order_id: The client order id the POST carried.
        """
        _keep_sent(self, sent, client_order_id, note=_MAY_BE_PLACED)


class CryptoApiOrderUnreadableFieldError(UnreadableFieldError, CryptoApiOrderSentError):
    """Robinhood's answer to an official-API crypto order can't be read as an order.

    An ``UnreadableFieldError`` carrying the client order id: the answer isn't a JSON
    object, or a field holds a value the model can't read. The answer's status was a
    success, so the message says the order may have been placed.
    """

    def __init__(self, sent: UnreadableFieldError, *, client_order_id: str) -> None:
        """Build the exception from the error raised and the order's client order id.

        Args:
            sent: The ``UnreadableFieldError`` reading the answer raised.
            client_order_id: The client order id the POST carried.
        """
        _keep_sent(self, sent, client_order_id, note=_MAY_BE_PLACED)

    def __reduce__(self) -> tuple[object, ...]:
        """Rebuild from the message and attributes, so the exception pickles and copies.

        The default rebuilds with ``cls(*args)``, which the keyword-only constructor refuses.
        """
        return (_rebuilt, (type(self), self.args), self.__dict__)


def _rebuilt(
    cls: type[CryptoApiOrderUnreadableFieldError], args: tuple[object, ...]
) -> CryptoApiOrderUnreadableFieldError:
    # Skips ``__init__``: the message in ``args`` is already built, and the attributes come
    # back from the state ``__reduce__`` passes beside it.
    return cls.__new__(cls, *args)


# Each kind a POST or reading its answer raises, with its subclass above, the most specific
# kind first.
_SUBCLASSES: tuple[tuple[type[Exception], Callable[..., CryptoApiOrderSentError]], ...] = (
    (CryptoApiKeysRefusedError, CryptoApiOrderKeysRefusedError),
    (RetryLaterError, CryptoApiOrderRetryLaterError),
    (RequestRefusedError, CryptoApiOrderRefusedError),
    (RequestTimeoutError, CryptoApiOrderTimeoutError),
    (ConnectionFailedError, CryptoApiOrderConnectionFailedError),
    (UnexpectedResponseError, CryptoApiOrderUnexpectedResponseError),
    (UnreadableFieldError, CryptoApiOrderUnreadableFieldError),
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
    raise AssertionError(f"no sent-error subclass for {type(error).__name__}")
