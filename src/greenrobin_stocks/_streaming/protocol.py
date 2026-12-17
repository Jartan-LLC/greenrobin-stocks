"""dxLink's messages on Robinhood's quote stream, where their shapes live.

The builders give each message the client sends, as one JSON text. ``read_message``
decodes a received text, numbers as exact ``Decimal`` and dxLink's bare ``NaN``,
``Infinity`` and ``-Infinity`` kept as those names, and ``kind_of`` says what a decoded
message is. ``quote_updates`` turns a ``FEED_DATA`` message into one update per ``Quote``
event for a subscribed symbol, in order; it logs each other event it drops at DEBUG,
naming the event's type or symbol only. The stream spells a share class's ``.`` as ``/``
(``BRK/B``): ``subscription_message`` sends that spelling, and ``quote_updates`` gives each
update the caller's, through the map ``subscribed_symbols`` builds. ``ended_by`` and
``failed_receive`` give the ``QuoteStreamEndedError`` an end calls for, Robinhood's own text
masked (``masked``).
dxLink's ``ERROR`` types are the one shape kept elsewhere: ``QuoteStreamEndedError`` names
a refused message's type from its own set in ``errors.py``, and any other as ``UNKNOWN``,
so that its message never holds Robinhood's text.
"""

import enum
import json
import logging
from collections.abc import Iterable, Mapping
from decimal import Decimal, InvalidOperation
from typing import Any, Final, cast

from httpx2.websockets import HTTPXWSException, WebSocketDisconnect, WebSocketNetworkError

from greenrobin_stocks._core import closed_over_bound
from greenrobin_stocks._request.useragent import USER_AGENT
from greenrobin_stocks._streaming.errors import QuoteStreamEndedError
from greenrobin_stocks._streaming.models import StockQuoteUpdate, update_from_event

logger = logging.getLogger(__name__)

# The stream's wss:// address, sent as https://: httpx2 picks a proxy and transport by the
# URL's scheme, and mounts the environment's HTTPS_PROXY under https:// only, so this form
# takes the route of every other call. The upgrade's bytes on the wire are the same.
STREAM_URL: Final = "https://api.robinhood.com/marketdata/streaming/legend/v2/"
TOKEN_URL: Final = "https://api.robinhood.com/marketdata/token/v1/"  # noqa: S105 -- a URL
BEARER: Final = "bearer"

# The channel the client opens for quotes; dxLink's feed channels are odd numbers.
FEED_CHANNEL: Final = 1
# H: the longest the server may stay silent, the keepaliveTimeout the client's SETUP asks.
KEEPALIVE_TIMEOUT: Final = 60
# The silent-stream bound, 2.5 x H: one interval, one missed heartbeat, half an interval more.
SILENT_SECONDS: Final = KEEPALIVE_TIMEOUT * 5 // 2
# The client sends a KEEPALIVE once this long has passed since its last send.
KEEPALIVE_EVERY: Final = 30
REDACTED: Final = "***REDACTED***"
QUOTE_FIELDS: Final = (
    "eventType",
    "eventSymbol",
    "bidPrice",
    "bidSize",
    "bidTime",
    "askPrice",
    "askSize",
    "askTime",
)

DROPPED_KIND = "Quote stream: dropped a message of kind %s"
DROPPED_EVENT = "Quote stream: dropped an event of type %s"
DROPPED_SYMBOL = "Quote stream: dropped a quote for %s, which isn't subscribed"
DROPPED_ITEM = "Quote stream: dropped a data item that isn't an event"

# The message kinds seen on Robinhood's quote stream; any other is a sign of life, logged by kind.
_RECORDED = frozenset(
    {
        "SETUP",
        "AUTH_STATE",
        "CHANNEL_OPENED",
        "CHANNEL_CLOSED",
        "FEED_CONFIG",
        "FEED_DATA",
        "KEEPALIVE",
        "ERROR",
    }
)


class Kind(enum.Enum):
    """What a received message is, for the opening and for the stream."""

    AUTHORIZED = enum.auto()
    """``AUTH_STATE`` ``AUTHORIZED``."""
    UNAUTHORIZED = enum.auto()
    """``AUTH_STATE`` ``UNAUTHORIZED``."""
    OPENED = enum.auto()
    """``CHANNEL_OPENED`` on the feed channel."""
    DATA = enum.auto()
    """``FEED_DATA`` on the feed channel."""
    CLOSED = enum.auto()
    """``CHANNEL_CLOSED`` on the feed channel."""
    ERROR = enum.auto()
    """``ERROR``: the server refused a message."""
    UNREADABLE = enum.auto()
    """Text that isn't a JSON object with a ``type``, or ``FEED_DATA`` without a ``data`` list."""
    LIFE = enum.auto()
    """Any other message: a sign of life only."""


_AUTH_STATES = {"AUTHORIZED": Kind.AUTHORIZED, "UNAUTHORIZED": Kind.UNAUTHORIZED}
_FEED_KINDS = {"CHANNEL_OPENED": Kind.OPENED, "FEED_DATA": Kind.DATA, "CHANNEL_CLOSED": Kind.CLOSED}


def _text(message: Mapping[str, object]) -> str:
    return json.dumps(message, separators=(",", ":"))


def setup_message() -> str:
    """Return ``SETUP``, which asks the server for a sign of life every ``KEEPALIVE_TIMEOUT``."""
    return _text(
        {
            "type": "SETUP",
            "channel": 0,
            "keepaliveTimeout": KEEPALIVE_TIMEOUT,
            "acceptKeepaliveTimeout": KEEPALIVE_TIMEOUT,
            "version": USER_AGENT,
        }
    )


def auth_message(stream_token: str) -> str:
    """Return ``AUTH`` with the stream token."""
    return _text({"type": "AUTH", "channel": 0, "token": stream_token})


def md_setup_message() -> str:
    """Return ``MD_SETUP`` with its three switches off."""
    return _text(
        {
            "type": "MD_SETUP",
            "enable_heartbeat_timestamp": False,
            "enable_logging_raw_incoming_message": False,
            "enable_subscription_debugging": False,
        }
    )


def channel_request_message() -> str:
    """Return ``CHANNEL_REQUEST`` for the feed channel."""
    return _text(
        {
            "type": "CHANNEL_REQUEST",
            "channel": FEED_CHANNEL,
            "service": "FEED",
            "parameters": {"contract": "AUTO"},
        }
    )


def aggregation_message() -> str:
    """Return the first ``FEED_SETUP``, its aggregation period."""
    return _text({"type": "FEED_SETUP", "channel": FEED_CHANNEL, "acceptAggregationPeriod": 0.25})


def event_fields_message() -> str:
    """Return the second ``FEED_SETUP``, the ``Quote`` fields to send."""
    return _text(
        {
            "type": "FEED_SETUP",
            "channel": FEED_CHANNEL,
            "acceptEventFields": {"Quote": list(QUOTE_FIELDS)},
        }
    )


def _feed_spelling(symbol: str) -> str:
    """Return ``symbol`` as the stream spells it: a share class's ``.`` written as ``/``."""
    return symbol.replace(".", "/")


def subscribed_symbols(symbols: Iterable[str]) -> dict[str, str]:
    """Map each symbol, as the stream spells it, to the caller's spelling.

    >>> subscribed_symbols(["BRK.B", "AAPL"])
    {'BRK/B': 'BRK.B', 'AAPL': 'AAPL'}
    """
    return {_feed_spelling(symbol): symbol for symbol in symbols}


def subscription_message(symbols: Iterable[str]) -> str:
    """Return the one ``FEED_SUBSCRIPTION`` adding a ``Quote`` for each symbol, in order.

    Each symbol is sent as the stream spells it: ``BRK.B`` as ``BRK/B``.
    """
    return _text(
        {
            "type": "FEED_SUBSCRIPTION",
            "channel": FEED_CHANNEL,
            "reset": True,
            "add": [{"type": "Quote", "symbol": _feed_spelling(symbol)} for symbol in symbols],
        }
    )


def keepalive_message() -> str:
    """Return the client's ``KEEPALIVE``."""
    return _text({"type": "KEEPALIVE", "channel": 0})


def read_message(text: str) -> Mapping[str, Any] | None:
    """Decode a received text: the message, or ``None`` unless it is a JSON object with a type.

    >>> read_message('{"type": "FEED_DATA", "data": [{"bidPrice": 1.50, "askPrice": NaN}]}')
    {'type': 'FEED_DATA', 'data': [{'bidPrice': Decimal('1.50'), 'askPrice': 'NaN'}]}
    >>> read_message("[1]") is None
    True
    """
    try:
        message: object = json.loads(text, parse_float=Decimal, parse_constant=str)
    except (ValueError, RecursionError, InvalidOperation):
        # RecursionError: nested deeper than the decoder goes. InvalidOperation: a number
        # whose exponent is beyond what a Decimal holds.
        return None
    if not isinstance(message, dict):
        return None
    decoded = cast("dict[str, Any]", message)
    return decoded if isinstance(decoded.get("type"), str) else None


def kind_of(message: Mapping[str, Any]) -> Kind:
    """Say what a decoded message is; an unrecorded type is logged at DEBUG by its type."""
    kind = message["type"]
    if kind == "AUTH_STATE":
        return _AUTH_STATES.get(str(message.get("state")), Kind.LIFE)
    if kind == "ERROR":
        return Kind.ERROR
    channel = message.get("channel")
    # ``type`` is checked first: JSON ``true`` and ``1.0`` (a Decimal here) equal 1 too.
    on_feed = type(channel) is int and channel == FEED_CHANNEL
    found = _FEED_KINDS.get(kind) if on_feed else None
    if found is Kind.DATA and not isinstance(message.get("data"), list):
        found = Kind.UNREADABLE
    if found is None and kind not in _RECORDED:
        logger.debug(DROPPED_KIND, _shown(kind))
    return found or Kind.LIFE


def quote_updates(message: Mapping[str, Any], symbols: Mapping[str, str]) -> list[StockQuoteUpdate]:
    """Return one update per ``Quote`` event for a subscribed symbol, in the message's order.

    Args:
        message: A ``FEED_DATA`` message whose ``data`` is a list (``Kind.DATA``).
        symbols: The subscribed symbols as the stream spells them, each mapped to the
            caller's spelling (``subscribed_symbols``).

    Returns:
        The updates, each under the caller's spelling; every other event is dropped and
        logged at DEBUG, an event under a spelling ``symbols`` doesn't hold included.

    Raises:
        UnreadableFieldError: An update's field can't be read, its symbol included.
    """
    updates: list[StockQuoteUpdate] = []
    for item in cast("list[object]", message["data"]):
        if not isinstance(item, dict):
            logger.debug(DROPPED_ITEM)
            continue
        event = cast("dict[str, Any]", item)
        symbol = event.get("eventSymbol")
        if event.get("eventType") != "Quote":
            logger.debug(DROPPED_EVENT, _shown(event.get("eventType")))
        elif isinstance(symbol, str) and symbol in symbols:
            updates.append(update_from_event(event, symbols[symbol]))
        elif isinstance(symbol, str | None):
            logger.debug(DROPPED_SYMBOL, _shown(symbol))
        else:
            # A symbol that isn't text reaches the model, which raises for it.
            updates.append(update_from_event(event, symbol))
    return updates


def _shown(value: object) -> str:
    """Return the server's ``value`` as a DEBUG record shows it: its repr, cut to 80 characters.

    A value can be as long as a message, up to 1 MiB, and the repr escapes a newline that would
    otherwise start a forged record. The record's argument is the cut text, so a handler that
    writes ``record.args`` gets no more than the message shows.
    """
    return repr(value)[:80]


def masked(text: str, secrets: Iterable[str]) -> str:
    """Return Robinhood's ``text`` with each of ``secrets`` replaced by ``***REDACTED***``."""
    for secret in secrets:
        if secret:
            text = text.replace(secret, REDACTED)
    return text


def ended_by(
    kind: Kind, message: Mapping[str, Any], secrets: Iterable[str]
) -> QuoteStreamEndedError | None:
    """Return the end a message of ``kind`` means at any time, or ``None`` for no end.

    A closed feed channel is Robinhood's end, an ``ERROR`` a refused message (its type and
    masked message kept in ``reason``) and a malformed feed message an unreadable message. An
    ``UNAUTHORIZED`` state is the caller's to judge: during the opening it is the initial
    state, after it the session's end.
    """
    if kind is Kind.CLOSED:
        return QuoteStreamEndedError("robinhood")
    if kind is Kind.UNREADABLE:
        return QuoteStreamEndedError("unreadable")
    if kind is not Kind.ERROR:
        return None
    raw, text = message.get("error"), message.get("message")
    error = "" if raw is None else str(raw)
    reason = ": ".join(part for part in (error, text if isinstance(text, str) else "") if part)
    return QuoteStreamEndedError("refused", reason=masked(reason, secrets), error=error)


def classify(text: str, secrets: Iterable[str]) -> tuple[Kind, Mapping[str, Any]]:
    """Read a received text, say what it is, and raise the end it means at any time.

    Args:
        text: The received text.
        secrets: The tokens to mask in an end's reason.

    Returns:
        The message's kind, and the message.

    Raises:
        QuoteStreamEndedError: The message ends the stream, as ``ended_by`` says; unreadable
            text always does.
    """
    message = read_message(text)
    if message is None:
        raise QuoteStreamEndedError("unreadable")
    kind = kind_of(message)
    end = ended_by(kind, message, secrets)
    if end is not None:
        raise end
    return kind, message


def failed_receive(
    failure: HTTPXWSException, secrets: Iterable[str]
) -> QuoteStreamEndedError | None:
    """Return the end a failed receive means, or ``None`` for a lost connection.

    A close Robinhood sent is its end, its code kept and its reason masked. A frame wsproto
    can't parse reads as such a close, with wsproto's code, such as 1002 or 1007, and its
    parse error as the reason: telling it apart would need wsproto's text or its state.
    httpx2's own close for a message over the connection's bound is an oversized message.
    Any other failure but a lost connection is a frame that isn't text, an unreadable
    message. A lost connection (``WebSocketNetworkError``) is the caller's to report.
    """
    if isinstance(failure, WebSocketNetworkError):
        return None
    if closed_over_bound(failure):
        return QuoteStreamEndedError("oversized")
    if isinstance(failure, WebSocketDisconnect):
        return QuoteStreamEndedError(
            "robinhood", code=failure.code, reason=masked(failure.reason or "", secrets)
        )
    return QuoteStreamEndedError("unreadable")
