"""Crypto orders through the official Crypto Trading API: placed exactly as asked, sent once.

Every call is signed through ``signed``, and none falls back to the app's private crypto
endpoints or the session's request path. An order is placed on v1 (``PLACEMENT_PATH``), the
placement seen working live; v2's placement takes an ``account_number``. The list, the by-id
read and the cancels use v2 (``ORDERS_PATH``), since v1's reads don't see the orders v1 places.
v2's list and by-id read take the account's number, so each call that uses them first reads the
account the keys belong to, every time, and takes only its ``account_number``
(``read_account_number``, in ``reads``); v2's cancel takes none, and the single cancel reads
the order by id first (``_cancel``).

A placement checks its input in two stages before its POST: first everything that needs no
data, before any request; then, after the pair's read, each quantity and price against the
pair's increment, exactly, never rounding. The POST carries the caller's client order id, or a
fresh one, and goes out once; every failure after it carries that id (``order_errors``).

The order list reads every page, with the filters given; the open orders are the
unfiltered list's orders in every state not in ``ENDED_STATES``. For the cancels,
``_send_cancel`` says what a cancel's answer means, ``_cancel_all`` how cancel-all runs and
when it stops, and the client methods' docstrings what a caller sees.
"""

import datetime
import uuid
from collections.abc import Sequence
from decimal import Decimal
from typing import cast

from greenrobin_stocks._core import AsyncCore, ClientState, Routine, SyncCore
from greenrobin_stocks._crypto.arithmetic import is_multiple
from greenrobin_stocks._crypto.errors import UnknownCryptoPairError
from greenrobin_stocks._crypto.reads import checked_path_id, is_path_segment
from greenrobin_stocks._crypto_trading_api.checks import choice, joined, positive
from greenrobin_stocks._crypto_trading_api.errors import CryptoApiKeysRefusedError
from greenrobin_stocks._crypto_trading_api.order_errors import (
    SENT_KINDS,
    CryptoApiPairUnusableError,
    sent_error,
)
from greenrobin_stocks._crypto_trading_api.order_models import CryptoApiOrder
from greenrobin_stocks._crypto_trading_api.read_models import CryptoApiTradingPair
from greenrobin_stocks._crypto_trading_api.reads import (
    read_account_number,
    trading_pairs_for_normalized_symbols,
)
from greenrobin_stocks._crypto_trading_api.routes import OFFICIAL_HOST
from greenrobin_stocks._crypto_trading_api.signed import (
    signed_exchange,
    signed_pages,
    signed_request,
)
from greenrobin_stocks._market_data import UnknownSymbol, normalize_symbol
from greenrobin_stocks._models.base import UnreadableFieldError, build
from greenrobin_stocks._models.numeric_input import plain_decimal
from greenrobin_stocks._models.time_input import check_instant
from greenrobin_stocks._request import (
    CancelAllError,
    JSONValue,
    RequestFailedError,
    RequestRefusedError,
    UnexpectedResponseError,
)
from greenrobin_stocks._request.entries import Answer
from greenrobin_stocks._request.errors import uncancelled_text

# Placement stays on v1 until one of these: v2 stops reading or cancelling an order by the id
# v1's POST answers with, v2's cancel refuses an order placed through v1, Robinhood stops
# serving v1's placement, or a limit order needs the time in force only v2's schema takes.
PLACEMENT_PATH = "/api/v1/crypto/trading/orders/"
ORDERS_PATH = "/api/v2/crypto/trading/orders/"
SIDES = ("buy", "sell")
AMOUNT_FORMS = ("quantity", "price")
# The stop orders' times in force, as Robinhood's published v1 schema lists them (its
# ``TimeInForce`` parameter, on https://docs.robinhood.com/crypto/trading/).
TIMES_IN_FORCE = ("gtc", "gfd", "gfw", "gfm")
ORDER_TYPES = ("limit", "market", "stop_limit", "stop_loss")
ORDER_STATES = ("open", "canceled", "partially_filled", "filled", "failed")
ENDED_STATES = ("canceled", "filled", "failed")
_BAD_REQUEST = 400

# The list filters that take one of the official API's values, each with its query key.
_CHOSEN_FILTERS = {
    "side": (SIDES, "side"),
    "order_type": (ORDER_TYPES, "type"),
    "state": (ORDER_STATES, "state"),
}
# The list filters that name a point in time, each sent as ``check_instant`` writes it.
_TIME_FILTERS = frozenset(
    {"created_at_start", "created_at_end", "updated_at_start", "updated_at_end"}
)
# Passed for an option the order's kind doesn't take, so it is neither checked nor sent;
# ``None`` from a caller is still refused.
_NOT_TAKEN = object()


def new_client_order_id() -> str:
    """Return a fresh client order id for one placement: a random UUID4, as text.

    The one point a test replaces to fix the id an exact body carries.
    """
    return str(uuid.uuid4())


def _checked_time_in_force(value: object) -> str:
    """Return ``value`` trimmed and lower-cased, when that is one of ``TIMES_IN_FORCE``.

    Raises:
        TypeError: ``value`` isn't a ``str``.
        ValueError: ``value``, trimmed and lower-cased, isn't one of ``TIMES_IN_FORCE``.
    """
    if not isinstance(value, str):
        msg = (
            f"time_in_force must be a str, one of {joined(TIMES_IN_FORCE)}, "
            f"not {type(value).__name__}"
        )
        raise TypeError(msg)
    checked = value.strip().casefold()
    # Not ``choice`` on ``checked``: its message would quote the trimmed value, not the caller's.
    if checked not in TIMES_IN_FORCE:
        msg = f"time_in_force must be one of {joined(TIMES_IN_FORCE)}, not {value!r}"
        raise ValueError(msg)
    return checked


def _is_canonical_uuid(value: str) -> bool:
    """Say whether ``value`` is a UUID written as ``str(uuid.uuid4())`` writes one."""
    try:
        return str(uuid.UUID(value)) == value
    except ValueError:
        return False


def _checked_client_order_id(value: object) -> str:
    """Return the caller's client order id unchanged, or a fresh one when none is given.

    Robinhood's schema types the id as a UUID, and it may refuse another id only after the POST;
    only the form ``str(uuid.uuid4())`` writes is taken, so the id the caller looks for is the one
    sent.

    Raises:
        TypeError: ``value`` is neither ``None`` nor a ``str``.
        ValueError: ``value`` is empty after trimming, or isn't a UUID in lower case with
            hyphens.
    """
    if value is None:
        return new_client_order_id()
    if not isinstance(value, str):
        msg = f"client_order_id must be a str or None, not {type(value).__name__}"
        raise TypeError(msg)
    if not value.strip():
        msg = "client_order_id is empty after trimming"
        raise ValueError(msg)
    if not _is_canonical_uuid(value):
        msg = (
            "client_order_id must be a UUID in lower case with hyphens, as str(uuid.uuid4()) "
            f"writes it, not {value!r}"
        )
        raise ValueError(msg)
    return value


def _check_increment(
    symbol: str, name: str, value: Decimal, increment: Decimal | None, field: str
) -> None:
    """Refuse ``value`` unless it is a whole multiple of ``increment``, the pair's ``field``.

    Raises:
        CryptoApiPairUnusableError: ``increment`` is absent, zero or negative.
        ValueError: ``value`` isn't a whole multiple of it.
    """
    if increment is None or increment <= 0:
        raise CryptoApiPairUnusableError(symbol, field)
    if not is_multiple(value, increment):
        msg = (
            f"{name} {plain_decimal(value)} is not a whole multiple of {symbol}'s {field} "
            f"{plain_decimal(increment)}"
        )
        raise ValueError(msg)


def _refuses_the_symbol(error: RequestRefusedError) -> bool:
    """Say whether a refusal is Robinhood's 400 validation error on the ``symbol`` sent.

    Only the error's ``type`` and ``attr`` are read: the pair read's detail doesn't name the
    symbol, and with one symbol sent, an error on ``symbol`` can only be about that one.
    """
    body = error.body
    if error.status != _BAD_REQUEST or not isinstance(body, dict):
        return False
    report = cast("dict[str, object]", body)
    errors = report.get("errors")
    return (
        report.get("type") == "validation_error"
        and isinstance(errors, list)
        and any(
            isinstance(item, dict) and cast("dict[str, object]", item).get("attr") == "symbol"
            for item in cast("list[object]", errors)
        )
    )


def _read_pair(
    state: ClientState, checked_symbol: str, symbol: object
) -> Routine[CryptoApiTradingPair]:
    """Read the pair of ``checked_symbol``, the caller's ``symbol`` trimmed and upper-cased.

    Raises:
        UnknownCryptoPairError: The read doesn't know the pair: Robinhood refuses the symbol
            with a 400 validation error on ``symbol``, chained, or its answer leaves the pair
            out. It names ``symbol`` as the caller gave it.
    """
    # normalize_symbol has refused anything but a str, so str(symbol) is the caller's text.
    try:
        (pair,) = yield from trading_pairs_for_normalized_symbols(state, [checked_symbol])
    except RequestRefusedError as error:
        if not _refuses_the_symbol(error):
            raise
        refused = error
    else:
        if isinstance(pair, UnknownSymbol):
            raise UnknownCryptoPairError(symbol=str(symbol))
        return pair
    # Raised once the handler has exited, so it chains the refusal alone.
    raise UnknownCryptoPairError(symbol=str(symbol)) from refused


def _placed_order(answer: Answer) -> CryptoApiOrder:
    """Read the POST's 2xx answer as the order placed.

    The one place that decides what a success answer that isn't an order raises; ``_send``
    maps it to the subclass that says the order may have been placed.

    Raises:
        UnexpectedResponseError: The answer can't be read as an order (chained from the
            ``UnreadableFieldError``), or reads as one with no ``id``, as ``{}`` or a
            gateway's ``{"detail": ...}`` does; ``status`` and ``body`` hold it.
    """
    try:
        order = build(CryptoApiOrder, answer.value)
    except UnreadableFieldError as error:
        raise _not_an_order(answer, f"the answer can't be read as an order: {error}") from error
    # An id the cancels refuse (``is_path_segment``) is still accepted here: the order was
    # placed, so its record is returned rather than raised as one that may have been placed.
    if not order.id:
        raise _not_an_order(answer, "the answer has no order id")
    return order


def _not_an_order(answer: Answer, detail: str) -> UnexpectedResponseError:
    return UnexpectedResponseError(
        method="POST",
        url=OFFICIAL_HOST + PLACEMENT_PATH,
        status=answer.status,
        body=answer.value,
        detail=detail,
    )


def _send(state: ClientState, body: JSONValue, client_order_id: str) -> Routine[CryptoApiOrder]:
    """Send the order's POST once and read its answer, mapping failures to carry the id.

    Raises:
        CryptoApiOrderSentError: The POST or reading its answer failed, or the answer is no
            order, as the subclass of the kind raised.
    """
    try:
        answer = yield from signed_exchange(state, "POST", PLACEMENT_PATH, json=body)
        return _placed_order(answer)
    except SENT_KINDS as error:
        sent = sent_error(error, client_order_id)
        read_error = error.__cause__ if isinstance(error.__cause__, UnreadableFieldError) else None
    # Raised once the handler has exited, so the mapped error doesn't chain the kind it
    # copies, only the read error of an answer that can't be read as an order.
    raise sent from read_error


def _place(  # noqa: PLR0913 -- one argument per part of the order, in the methods' order
    state: ClientState,
    order_type: str,
    symbol: object,
    amount: tuple[str, object],
    side: object,
    *,
    prices: Sequence[tuple[str, object]] = (),
    amount_in: object = _NOT_TAKEN,
    time_in_force: object = _NOT_TAKEN,
    client_order_id: object = None,
) -> Routine[CryptoApiOrder]:
    """Check, then place, one official-API order of ``order_type``.

    ``amount`` and each of ``prices`` pair an argument's name with its value. A kind without
    an amount form or a time in force leaves it out: an asset quantity, and no time in force.
    ``client_order_id`` is the caller's, or ``None`` for a fresh one.
    """
    checked_symbol = normalize_symbol(symbol)
    amount_name, amount_value = amount
    checked_amount = positive(amount_value, amount_name)
    checked_side = choice(side, "side", SIDES)
    checked_prices = [(name, positive(value, name)) for name, value in prices]
    checked_amount_in = (
        "quantity" if amount_in is _NOT_TAKEN else choice(amount_in, "amount_in", AMOUNT_FORMS)
    )
    checked_time_in_force = (
        None if time_in_force is _NOT_TAKEN else _checked_time_in_force(time_in_force)
    )
    checked_client_order_id = _checked_client_order_id(client_order_id)
    by_quantity = checked_amount_in == "quantity"

    pair = yield from _read_pair(state, checked_symbol, symbol)
    # Robinhood's docs name ``quote_increment`` the price increment and give a dollar amount
    # no increment, so Robinhood, not this check, takes or refuses one.
    if by_quantity:
        _check_increment(
            checked_symbol, amount_name, checked_amount, pair.asset_increment, "asset_increment"
        )
    for name, value in checked_prices:
        _check_increment(checked_symbol, name, value, pair.quote_increment, "quote_increment")

    config: dict[str, JSONValue] = {
        "asset_quantity" if by_quantity else "quote_amount": plain_decimal(checked_amount)
    }
    config |= {name: plain_decimal(value) for name, value in checked_prices}
    if checked_time_in_force is not None:
        config["time_in_force"] = checked_time_in_force
    body: dict[str, JSONValue] = {
        "symbol": checked_symbol,
        "client_order_id": checked_client_order_id,
        "side": checked_side,
        "type": order_type,
        f"{order_type}_order_config": config,
    }
    return (yield from _send(state, body, checked_client_order_id))


def _market(
    state: ClientState, symbol: object, quantity: object, side: object, *, client_order_id: object
) -> Routine[CryptoApiOrder]:
    return _place(
        state, "market", symbol, ("quantity", quantity), side, client_order_id=client_order_id
    )


def _limit(  # noqa: PLR0913 -- the method's arguments, passed on
    state: ClientState,
    symbol: object,
    quantity_or_price: object,
    side: object,
    *,
    limit_price: object,
    amount_in: object,
    client_order_id: object,
) -> Routine[CryptoApiOrder]:
    # No time in force: Robinhood's published v1 schema (``AddOrder``, on
    # https://docs.robinhood.com/crypto/trading/) gives ``limit_order_config`` none.
    return _place(
        state,
        "limit",
        symbol,
        ("quantity_or_price", quantity_or_price),
        side,
        prices=[("limit_price", limit_price)],
        amount_in=amount_in,
        client_order_id=client_order_id,
    )


def _stop_loss(  # noqa: PLR0913 -- the method's arguments, passed on
    state: ClientState,
    symbol: object,
    quantity_or_price: object,
    side: object,
    *,
    stop_price: object,
    amount_in: object,
    time_in_force: object,
    client_order_id: object,
) -> Routine[CryptoApiOrder]:
    return _place(
        state,
        "stop_loss",
        symbol,
        ("quantity_or_price", quantity_or_price),
        side,
        prices=[("stop_price", stop_price)],
        amount_in=amount_in,
        time_in_force=time_in_force,
        client_order_id=client_order_id,
    )


def _stop_limit(  # noqa: PLR0913 -- the method's arguments, passed on
    state: ClientState,
    symbol: object,
    quantity_or_price: object,
    side: object,
    *,
    limit_price: object,
    stop_price: object,
    amount_in: object,
    time_in_force: object,
    client_order_id: object,
) -> Routine[CryptoApiOrder]:
    return _place(
        state,
        "stop_limit",
        symbol,
        ("quantity_or_price", quantity_or_price),
        side,
        prices=[("limit_price", limit_price), ("stop_price", stop_price)],
        amount_in=amount_in,
        time_in_force=time_in_force,
        client_order_id=client_order_id,
    )


def _checked_order_id(order_id: object) -> str:
    """Return ``order_id`` unchanged when it can name one order in a path, as app crypto checks it.

    Raises:
        TypeError: ``order_id`` isn't a ``str``.
        ValueError: ``order_id`` is empty or holds a character other than an ASCII letter, a
            digit or ``-``.
    """
    return checked_path_id(order_id, "order_id", "order")


def _query(filters: Sequence[tuple[str, object]]) -> dict[str, str]:
    """Return the list's query for the filters given, each checked, in signature order.

    Raises:
        TypeError: A time bound is a naive ``datetime`` or isn't a ``datetime``, a
            ``datetime.date`` or a ``str``, or another filter isn't ``None`` and isn't a
            ``str``.
        ValueError: A time bound is an empty or blank string, or a ``datetime`` outside the
            years 1 to 9999 once in UTC; ``symbol`` is empty after trimming; or a ``side``,
            ``order_type`` or ``state`` isn't one of the official API's values.
    """
    query: dict[str, str] = {}
    for name, value in filters:
        if value is None:
            continue
        if name in _TIME_FILTERS:
            query[name] = check_instant(value, name)
            continue
        if not isinstance(value, str):
            msg = f"{name} must be a str or None, not {type(value).__name__}"
            raise TypeError(msg)
        if name == "symbol":
            query[name] = normalize_symbol(value)
        elif name in _CHOSEN_FILTERS:
            values, key = _CHOSEN_FILTERS[name]
            query[key] = choice(value, name, values)
        else:
            msg = f"{name} is not an order list filter"
            raise AssertionError(msg)
    return query


def _filtered_orders(
    state: ClientState, filters: Sequence[tuple[str, object]]
) -> Routine[list[CryptoApiOrder]]:
    query = _query(filters)
    number = yield from read_account_number(state)
    items = yield from signed_pages(state, ORDERS_PATH, params={"account_number": number, **query})
    return [build(CryptoApiOrder, item) for item in items]


def _is_open(item: JSONValue) -> bool:
    """Say whether a raw order counts as open: anything but an object whose ``state`` is ended.

    An absent, unlisted or non-text state counts as open, so no resting order is left unseen;
    an item that isn't an object, or whose state isn't text, is then built and raises.
    """
    if not isinstance(item, dict):
        return True
    order_state = item.get("state")
    return not isinstance(order_state, str) or order_state not in ENDED_STATES


def _open_items(state: ClientState) -> Routine[list[JSONValue]]:
    # The whole list rather than v2's state filter, which refuses a state its own spec lists
    # (pending), so it can't be trusted to cover an order in every state. Only the open items
    # are returned for building, so an ended order the model can't read doesn't stop the read.
    # The list is the account's whole crypto order history, the app's orders included, and each
    # page costs one GET against Robinhood's rate limit (100 requests a minute). A long enough
    # history fails on that limit first, and a larger page through v2's ``limit`` is the lever.
    number = yield from read_account_number(state)
    items = yield from signed_pages(state, ORDERS_PATH, params={"account_number": number})
    return [item for item in items if _is_open(item)]


def _open_orders(state: ClientState) -> Routine[list[CryptoApiOrder]]:
    items = yield from _open_items(state)
    return [build(CryptoApiOrder, item) for item in items]


def _read_order_answer(state: ClientState, checked: str) -> Routine[JSONValue | None]:
    """Read the order ``checked``, an id already checked, on the keys' account; unbuilt."""
    number = yield from read_account_number(state)
    return (
        yield from signed_request(
            state, "GET", f"{ORDERS_PATH}{checked}/", params={"account_number": number}
        )
    )


def _order_info(state: ClientState, order_id: object) -> Routine[CryptoApiOrder]:
    checked = _checked_order_id(order_id)
    answer = yield from _read_order_answer(state, checked)
    return build(CryptoApiOrder, answer)


def _cancel_path(order_id: str) -> str:
    return f"{ORDERS_PATH}{order_id}/cancel/"


def _unconfirmed_cancel(
    order_id: str, *, status: int | None, body: object, reason: str
) -> UnexpectedResponseError:
    return UnexpectedResponseError(
        method="POST",
        url=OFFICIAL_HOST + _cancel_path(order_id),
        status=status,
        body=body,
        detail=f"the cancel may have been accepted, but its reply {reason}",
    )


def _send_cancel(state: ClientState, order_id: str) -> Routine[CryptoApiOrder | None]:
    """Send the cancel of ``order_id``, already checked, once, and read its answer.

    The one place that decides what a cancel's 2xx answer means, for one cancel and for
    cancel-all alike.

    Returns:
        The order Robinhood answers with; ``None`` for an answer that holds no order: no
        body, ``{}``, a ``text/plain`` answer or a JSON string, as v2 answers.

    Raises:
        UnexpectedResponseError: The answer can't be decoded, is neither JSON nor
            ``text/plain``, is JSON other than a string that can't be read as an order, or
            is a non-empty object with no order ``id`` or another order's; the cancel may
            have been accepted. ``status`` and ``body`` hold the answer, or ``None`` when it
            can't be decoded.
    """
    # v2 answers a cancel it took with a JSON string, not the order its spec gives, so a 2xx
    # JSON string is success, as an empty answer and a 2xx text/plain answer that isn't JSON
    # are; neither is read for what it says. Only here is such an answer success. Any other
    # body, such as a gateway's HTML page, may have come after the cancel was accepted.
    try:
        answer = yield from signed_exchange(
            state, "POST", _cancel_path(order_id), plain_text_ok=True
        )
    except UnexpectedResponseError as error:
        # With no status, httpx2 couldn't decode the answer's content encoding.
        reason = "can't be decoded" if error.status is None else "is neither JSON nor text/plain"
        raise _unconfirmed_cancel(
            order_id, status=error.status, body=error.body, reason=reason
        ) from error
    if answer.value is None or answer.value == {} or isinstance(answer.value, str):
        return None
    try:
        order = build(CryptoApiOrder, answer.value)
    except UnreadableFieldError as error:
        raise _unconfirmed_cancel(
            order_id, status=answer.status, body=answer.value, reason=f"can't be read: {error}"
        ) from error
    if not order.id:
        raise _unconfirmed_cancel(
            order_id, status=answer.status, body=answer.value, reason="has no order id"
        )
    if order.id != order_id:
        raise _unconfirmed_cancel(
            order_id, status=answer.status, body=answer.value, reason="names another order"
        )
    return order


def _cancel(state: ClientState, order_id: object) -> Routine[CryptoApiOrder | None]:
    """Check ``order_id``, confirm v2 knows it, then cancel it as ``_send_cancel`` does.

    The read only checks that v2 knows the id, which a cancel's JSON string reply can't say:
    v2 answers 404 for an id it doesn't know, and that refusal raises before any cancel is
    sent. The order read isn't built, so a value the model can't read doesn't stop the cancel.
    """
    checked = _checked_order_id(order_id)
    yield from _read_order_answer(state, checked)
    return (yield from _send_cancel(state, checked))


def _stopped_note(
    cancelled: int, failed: int, untried: int, uncancelled: int, *, keys_refused: bool = False
) -> str:
    """Count, for an error that stopped cancel-all during a cancel, each outcome."""
    stop = (
        "Cancel-all stopped when an order's cancel was answered 401, taken as Robinhood"
        " refusing the keys or the signature, so the cancels left weren't sent."
        if keys_refused
        else "Cancel-all stopped during an order's cancel, which may have been accepted."
    )
    note = (
        f"{stop} Cancelled: {cancelled}. Failed: {failed}. Not attempted: {untried}."
        " List the open orders with get_all_open_crypto_api_orders() after a moment to see which"
        " still stand: an order whose cancel was just taken may still read open for a few"
        " seconds."
    )
    if uncancelled:
        note += f" {uncancelled_text(uncancelled)}."
    return note


def _cancel_all(state: ClientState) -> Routine[list[CryptoApiOrder]]:
    """Cancel every open order it can name, by its id, in order, each once, whatever the others'.

    An open order the model can't read, or whose id can't name an order, is counted, not
    cancelled: refusing the run for it would block cancel-all for as long as Robinhood lists
    that order. An id listed twice is cancelled once. An answer ``_send_cancel`` refuses
    counts as a failed cancel, as a failed request does. A ``CryptoApiKeysRefusedError``
    stops the run, because every cancel left would get it too; any other exception that
    isn't a ``RequestFailedError`` stops it as well. Either propagates with
    ``_stopped_note``'s note, which names no order id (``docs/logging.md``). A
    ``KeyboardInterrupt`` or a task cancellation isn't an ``Exception`` and carries no note.

    Returns:
        The open orders read before cancelling, each once, as first read, when every open
        order was cancelled.

    Raises:
        CancelAllError: At least one cancel raised a ``RequestFailedError`` other than
            ``CryptoApiKeysRefusedError``, or at least one open order was counted; it is
            raised after the last cancel, chained to the first failed cancel, or, when none
            failed, to an ``UnexpectedResponseError`` for the open orders that can't be
            cancelled.
    """
    unique: dict[str, CryptoApiOrder] = {}
    uncancelled = 0
    for item in (yield from _open_items(state)):
        try:
            order = build(CryptoApiOrder, item)
        except UnreadableFieldError:
            uncancelled += 1
            continue
        if order.id is None or not is_path_segment(order.id):
            uncancelled += 1
            continue
        unique.setdefault(order.id, order)
    cancelled: list[str] = []
    failed: list[str] = []
    first_failure: RequestFailedError | None = None
    order_ids = list(unique)
    for position, order_id in enumerate(order_ids):
        untried = len(order_ids) - position - 1
        try:
            yield from _send_cancel(state, order_id)
        except CryptoApiKeysRefusedError as error:
            error.add_note(
                _stopped_note(len(cancelled), len(failed), untried, uncancelled, keys_refused=True)
            )
            raise
        except RequestFailedError as error:
            failed.append(order_id)
            if first_failure is None:
                first_failure = error
        except Exception as error:
            error.add_note(_stopped_note(len(cancelled), len(failed), untried, uncancelled))
            raise
        else:
            cancelled.append(order_id)
    if first_failure is None and uncancelled:
        first_failure = UnexpectedResponseError(
            method="GET",
            url=OFFICIAL_HOST + ORDERS_PATH,
            detail="open orders that can't be cancelled",
        )
    if first_failure is not None:
        raise CancelAllError(
            cancelled_ids=cancelled,
            failed_ids=failed,
            first_failure=first_failure,
            uncancelled=uncancelled,
        )
    return list(unique.values())


class SyncMethods(SyncCore):
    """The official Crypto Trading API order methods on ``Client``."""

    def order_crypto_api_market(
        self,
        symbol: str,
        quantity: Decimal | str | int,
        side: str,
        *,
        client_order_id: str | None = None,
    ) -> CryptoApiOrder:
        """Place a market order for a quantity of a crypto pair through the official API.

        The pair is read first, for its increments, then the order is POSTed once and never
        again: after a failure, look for the exception's ``client_order_id`` in
        ``get_all_crypto_api_orders(symbol=...)``, with the pair's symbol, before placing the
        order again. An interrupted call raises no such exception: to know the id whatever
        interrupts the call, give your own ``client_order_id``, keep it and look for it the same
        way; ``CryptoApiOrderSentError`` says what to check without one. Every value is sent as
        given, or refused, and never rounded: ``quantity`` must be a whole multiple of the
        pair's ``asset_increment``.

        Args:
            symbol: The pair's symbol, such as ``"BTC-USD"``; trimmed and upper-cased.
            quantity: The quantity of the asset, greater than zero, as a ``Decimal``, a
                ``str`` or an ``int``.
            side: ``"buy"`` or ``"sell"``.
            client_order_id: The order's client order id, a UUID in lower case with hyphens,
                as ``str(uuid.uuid4())`` writes it, sent as given; ``None``, the default,
                sends a fresh UUID4.

        Returns:
            The order Robinhood placed, with the client order id it carried.

        Raises:
            TypeError: ``symbol`` or ``side`` isn't a ``str``, ``quantity`` is a ``bool``, a
                ``float`` or another type, or ``client_order_id`` is neither a ``str`` nor
                ``None``; nothing is sent.
            ValueError: ``symbol`` or ``client_order_id`` is empty after trimming,
                ``client_order_id`` isn't a UUID in lower case with hyphens, ``quantity``
                isn't a finite decimal number greater than zero, or ``side`` is neither
                ``"buy"`` nor ``"sell"``, and nothing is sent; or ``quantity`` isn't a whole
                multiple of the pair's ``asset_increment``, and only the pair was read.
            UnknownCryptoPairError: The pair read doesn't know ``symbol``; no order is sent.
            UnreadableFieldError: The pair read holds a value its model can't read; no order
                is sent.
            CryptoApiPairUnusableError: The pair's ``asset_increment`` is absent, zero or
                negative; no order is sent.
            CryptoApiKeysMissingError: The client holds no keys; nothing is sent.
            CryptoApiKeysRefusedError: Robinhood refused the keys on the pair read (401).
            RequestFailedError: The pair read failed; no order is sent.
            CryptoApiOrderSentError: The order's POST went out, then failed; it is also
                that failure's kind, and carries the ``client_order_id`` sent. A success
                answer that isn't a readable order raises
                ``CryptoApiOrderUnexpectedResponseError``, with ``status`` and ``body``.
        """
        return self._run(
            _market(self._state, symbol, quantity, side, client_order_id=client_order_id)
        )

    def order_crypto_api_limit(  # noqa: PLR0913 -- the convention's argument order fixes them
        self,
        symbol: str,
        quantity_or_price: Decimal | str | int,
        side: str,
        limit_price: Decimal | str | int,
        *,
        amount_in: str = "quantity",
        client_order_id: str | None = None,
    ) -> CryptoApiOrder:
        """Place a limit order by quantity or dollar amount through the official API.

        The pair is read first, for its increments, then the order is POSTed once and never
        again: after a failure, look for the exception's ``client_order_id`` in
        ``get_all_crypto_api_orders(symbol=...)``, with the pair's symbol, before placing the
        order again. An interrupted call raises no such exception: to know the id whatever
        interrupts the call, give your own ``client_order_id``, keep it and look for it the same
        way; ``CryptoApiOrderSentError`` says what to check without one. Every value is sent as
        given, or refused, and never rounded by the library: a quantity must be a whole multiple
        of the pair's ``asset_increment``, and ``limit_price`` of its ``quote_increment``;
        Robinhood's docs give a dollar amount no increment, so the library checks it against
        none. For an order by dollar amount, Robinhood decides the quantity it buys or sells. A
        limit order takes no time in force.

        Args:
            symbol: The pair's symbol, such as ``"BTC-USD"``; trimmed and upper-cased.
            quantity_or_price: The quantity of the asset, or with ``amount_in="price"`` the
                amount in the quote currency, greater than zero, as a ``Decimal``, a ``str``
                or an ``int``.
            side: ``"buy"`` or ``"sell"``.
            limit_price: The limit price, greater than zero, as a ``Decimal``, a ``str`` or
                an ``int``.
            amount_in: ``"quantity"`` or ``"price"``: what ``quantity_or_price`` is.
            client_order_id: The order's client order id, a UUID in lower case with hyphens,
                as ``str(uuid.uuid4())`` writes it, sent as given; ``None``, the default,
                sends a fresh UUID4.

        Returns:
            The order Robinhood placed, with the client order id it carried.

        Raises:
            TypeError: An argument has a type it can't take; nothing is sent.
            ValueError: ``symbol`` or ``client_order_id`` is empty after trimming,
                ``client_order_id`` isn't a UUID in lower case with hyphens, a number isn't
                a finite decimal number greater than zero, or ``side`` or ``amount_in`` isn't
                one of its values, and nothing is sent; or a number isn't a whole multiple of
                the pair's increment for it, and only the pair was read.
            UnknownCryptoPairError: The pair read doesn't know ``symbol``; no order is sent.
            UnreadableFieldError: The pair read holds a value its model can't read; no order
                is sent.
            CryptoApiPairUnusableError: An increment the order needs is absent, zero or
                negative; no order is sent.
            CryptoApiKeysMissingError: The client holds no keys; nothing is sent.
            CryptoApiKeysRefusedError: Robinhood refused the keys on the pair read (401).
            RequestFailedError: The pair read failed; no order is sent.
            CryptoApiOrderSentError: The order's POST went out, then failed; it is also
                that failure's kind, and carries the ``client_order_id`` sent. A success
                answer that isn't a readable order raises
                ``CryptoApiOrderUnexpectedResponseError``, with ``status`` and ``body``.
        """
        return self._run(
            _limit(
                self._state,
                symbol,
                quantity_or_price,
                side,
                limit_price=limit_price,
                amount_in=amount_in,
                client_order_id=client_order_id,
            )
        )

    def order_crypto_api_stop_loss(  # noqa: PLR0913 -- the convention's argument order fixes them
        self,
        symbol: str,
        quantity_or_price: Decimal | str | int,
        side: str,
        stop_price: Decimal | str | int,
        *,
        amount_in: str = "quantity",
        time_in_force: str = "gtc",
        client_order_id: str | None = None,
    ) -> CryptoApiOrder:
        """Place a stop-loss order by quantity or dollar amount through the official API.

        The pair is read first, for its increments, then the order is POSTed once and never
        again: after a failure, look for the exception's ``client_order_id`` in
        ``get_all_crypto_api_orders(symbol=...)``, with the pair's symbol, before placing the
        order again. An interrupted call raises no such exception: to know the id whatever
        interrupts the call, give your own ``client_order_id``, keep it and look for it the same
        way; ``CryptoApiOrderSentError`` says what to check without one. Every value is sent as
        given, or refused, and never rounded by the library: a quantity must be a whole multiple
        of the pair's ``asset_increment``, and ``stop_price`` of its ``quote_increment``;
        Robinhood's docs give a dollar amount no increment, so the library checks it against
        none. For an order by dollar amount, Robinhood decides the quantity it buys or sells.

        Args:
            symbol: The pair's symbol, such as ``"BTC-USD"``; trimmed and upper-cased.
            quantity_or_price: The quantity of the asset, or with ``amount_in="price"`` the
                amount in the quote currency, greater than zero, as a ``Decimal``, a ``str``
                or an ``int``.
            side: ``"buy"`` or ``"sell"``.
            stop_price: The stop price, greater than zero, as a ``Decimal``, a ``str`` or an
                ``int``.
            amount_in: ``"quantity"`` or ``"price"``: what ``quantity_or_price`` is.
            time_in_force: ``"gtc"`` (good till cancelled), the default, ``"gfd"`` (good for
                the day), ``"gfw"`` (good for the week) or ``"gfm"`` (good for the month), in
                any case and with or without spaces around it; it is sent lower-cased.
            client_order_id: The order's client order id, a UUID in lower case with hyphens,
                as ``str(uuid.uuid4())`` writes it, sent as given; ``None``, the default,
                sends a fresh UUID4.

        Returns:
            The order Robinhood placed, with the client order id it carried.

        Raises:
            TypeError: An argument has a type it can't take; nothing is sent.
            ValueError: ``symbol`` or ``client_order_id`` is empty after trimming,
                ``client_order_id`` isn't a UUID in lower case with hyphens, a number isn't
                a finite decimal number greater than zero, or ``side``, ``amount_in`` or
                ``time_in_force`` isn't one of its values, and nothing is sent; or a number
                isn't a whole multiple of the pair's increment for it, and only the pair was
                read.
            UnknownCryptoPairError: The pair read doesn't know ``symbol``; no order is sent.
            UnreadableFieldError: The pair read holds a value its model can't read; no order
                is sent.
            CryptoApiPairUnusableError: An increment the order needs is absent, zero or
                negative; no order is sent.
            CryptoApiKeysMissingError: The client holds no keys; nothing is sent.
            CryptoApiKeysRefusedError: Robinhood refused the keys on the pair read (401).
            RequestFailedError: The pair read failed; no order is sent.
            CryptoApiOrderSentError: The order's POST went out, then failed; it is also
                that failure's kind, and carries the ``client_order_id`` sent. A success
                answer that isn't a readable order raises
                ``CryptoApiOrderUnexpectedResponseError``, with ``status`` and ``body``.
        """
        return self._run(
            _stop_loss(
                self._state,
                symbol,
                quantity_or_price,
                side,
                stop_price=stop_price,
                amount_in=amount_in,
                time_in_force=time_in_force,
                client_order_id=client_order_id,
            )
        )

    def order_crypto_api_stop_limit(  # noqa: PLR0913 -- the convention's argument order fixes them
        self,
        symbol: str,
        quantity_or_price: Decimal | str | int,
        side: str,
        limit_price: Decimal | str | int,
        stop_price: Decimal | str | int,
        *,
        amount_in: str = "quantity",
        time_in_force: str = "gtc",
        client_order_id: str | None = None,
    ) -> CryptoApiOrder:
        """Place a stop-limit order by quantity or dollar amount through the official API.

        The pair is read first, for its increments, then the order is POSTed once and never
        again: after a failure, look for the exception's ``client_order_id`` in
        ``get_all_crypto_api_orders(symbol=...)``, with the pair's symbol, before placing the
        order again. An interrupted call raises no such exception: to know the id whatever
        interrupts the call, give your own ``client_order_id``, keep it and look for it the same
        way; ``CryptoApiOrderSentError`` says what to check without one. Every value is sent as
        given, or refused, and never rounded by the library: a quantity must be a whole multiple
        of the pair's ``asset_increment``, and ``limit_price`` and ``stop_price`` of its
        ``quote_increment``; Robinhood's docs give a dollar amount no increment, so the library
        checks it against none. For an order by dollar amount, Robinhood decides the quantity it
        buys or sells.

        Args:
            symbol: The pair's symbol, such as ``"BTC-USD"``; trimmed and upper-cased.
            quantity_or_price: The quantity of the asset, or with ``amount_in="price"`` the
                amount in the quote currency, greater than zero, as a ``Decimal``, a ``str``
                or an ``int``.
            side: ``"buy"`` or ``"sell"``.
            limit_price: The limit price, greater than zero, as a ``Decimal``, a ``str`` or
                an ``int``.
            stop_price: The stop price, greater than zero, as a ``Decimal``, a ``str`` or an
                ``int``.
            amount_in: ``"quantity"`` or ``"price"``: what ``quantity_or_price`` is.
            time_in_force: ``"gtc"`` (good till cancelled), the default, ``"gfd"`` (good for
                the day), ``"gfw"`` (good for the week) or ``"gfm"`` (good for the month), in
                any case and with or without spaces around it; it is sent lower-cased.
            client_order_id: The order's client order id, a UUID in lower case with hyphens,
                as ``str(uuid.uuid4())`` writes it, sent as given; ``None``, the default,
                sends a fresh UUID4.

        Returns:
            The order Robinhood placed, with the client order id it carried.

        Raises:
            TypeError: An argument has a type it can't take; nothing is sent.
            ValueError: ``symbol`` or ``client_order_id`` is empty after trimming,
                ``client_order_id`` isn't a UUID in lower case with hyphens, a number isn't
                a finite decimal number greater than zero, or ``side``, ``amount_in`` or
                ``time_in_force`` isn't one of its values, and nothing is sent; or a number
                isn't a whole multiple of the pair's increment for it, and only the pair was
                read.
            UnknownCryptoPairError: The pair read doesn't know ``symbol``; no order is sent.
            UnreadableFieldError: The pair read holds a value its model can't read; no order
                is sent.
            CryptoApiPairUnusableError: An increment the order needs is absent, zero or
                negative; no order is sent.
            CryptoApiKeysMissingError: The client holds no keys; nothing is sent.
            CryptoApiKeysRefusedError: Robinhood refused the keys on the pair read (401).
            RequestFailedError: The pair read failed; no order is sent.
            CryptoApiOrderSentError: The order's POST went out, then failed; it is also
                that failure's kind, and carries the ``client_order_id`` sent. A success
                answer that isn't a readable order raises
                ``CryptoApiOrderUnexpectedResponseError``, with ``status`` and ``body``.
        """
        return self._run(
            _stop_limit(
                self._state,
                symbol,
                quantity_or_price,
                side,
                limit_price=limit_price,
                stop_price=stop_price,
                amount_in=amount_in,
                time_in_force=time_in_force,
                client_order_id=client_order_id,
            )
        )

    def get_all_crypto_api_orders(  # noqa: PLR0913 -- one keyword per filter the API takes
        self,
        *,
        created_at_start: str | datetime.date | None = None,
        created_at_end: str | datetime.date | None = None,
        updated_at_start: str | datetime.date | None = None,
        updated_at_end: str | datetime.date | None = None,
        symbol: str | None = None,
        side: str | None = None,
        order_type: str | None = None,
        state: str | None = None,
    ) -> list[CryptoApiOrder]:
        """Read every crypto order on the API's account, or those matching the filters you give.

        The account's number is read first, from the account the API keys belong to; the orders
        are read on that account. Every page is read, and the orders come back as Robinhood
        lists them. Each filter is sent only when given.

        It includes the orders placed in the Robinhood app or through the library's other
        crypto order methods, such as ``order_buy_crypto_limit``: Robinhood keeps them in the
        same order history.

        Each time bound takes a ``datetime`` with a time zone, sent in UTC; a
        ``datetime.date``, meaning midnight UTC that day; or an ISO 8601 string, sent as
        given with surrounding whitespace removed.

        Args:
            created_at_start: Only orders placed at or after this time.
            created_at_end: Only orders placed at or before this time.
            updated_at_start: Only orders last changed at or after this time.
            updated_at_end: Only orders last changed at or before this time.
            symbol: Only orders for this pair, such as ``"BTC-USD"``; trimmed and
                upper-cased.
            side: Only ``"buy"`` or only ``"sell"`` orders.
            order_type: Only orders of this kind: ``"limit"``, ``"market"``,
                ``"stop_limit"`` or ``"stop_loss"``; sent as the API's ``type`` filter.
            state: Only orders in this state: ``"open"``, ``"canceled"``,
                ``"partially_filled"``, ``"filled"`` or ``"failed"``.

        Returns:
            The orders; ``[]`` when there are none.

        Raises:
            TypeError: A time bound is a ``datetime`` without a time zone or isn't a
                ``datetime``, a ``datetime.date`` or a ``str``, or another filter isn't
                ``None`` and isn't a ``str``.
            ValueError: A time bound is an empty or blank string, or a ``datetime`` outside
                the years 1 to 9999 once in UTC; ``symbol`` is empty after trimming; or
                ``side``, ``order_type`` or ``state`` isn't one of its values.
            CryptoApiKeysMissingError: The client holds no keys.
            CryptoApiKeysRefusedError: Robinhood refused the keys or the signature (401).
            RequestRefusedError: Robinhood refused the account read or a page with another
                status.
            UnexpectedResponseError: A page isn't an object with a ``results`` list, or a
                ``next`` link leaves the official host or repeats a page, or the account
                answer isn't JSON or isn't an object.
            IncompleteResponseError: The account answer has no ``account_number``, or an
                empty one or one that isn't text.
            UnreadableFieldError: An order holds a value its model can't read.
            RequestTimeoutError: The account read or a page got no answer in time.
            ConnectionFailedError: The account read or a page couldn't reach Robinhood.
        """
        filters = [
            ("created_at_start", created_at_start),
            ("created_at_end", created_at_end),
            ("updated_at_start", updated_at_start),
            ("updated_at_end", updated_at_end),
            ("symbol", symbol),
            ("side", side),
            ("order_type", order_type),
            ("state", state),
        ]
        return self._run(_filtered_orders(self._state, filters))

    def get_all_open_crypto_api_orders(self) -> list[CryptoApiOrder]:
        """Read every open crypto order on the API's account.

        The account's number is read first, from the account the API keys belong to; the orders
        are read on that account. Every page of the order list is read, unfiltered, and the
        orders kept are those in every state but ``canceled``, ``filled`` and ``failed``:
        ``open``, ``partially_filled``, and a state the API doesn't list or no state at all
        count as open.

        It includes the open orders placed in the Robinhood app or through the library's
        other crypto order methods, such as ``order_buy_crypto_limit``: Robinhood keeps them
        in the same order history.

        Returns:
            The open orders, in Robinhood's order; ``[]`` when none is open.

        Raises:
            CryptoApiKeysMissingError: The client holds no keys.
            CryptoApiKeysRefusedError: Robinhood refused the keys or the signature (401).
            RequestRefusedError: Robinhood refused the account read or a page with another
                status.
            UnexpectedResponseError: A page isn't an object with a ``results`` list, or a
                ``next`` link leaves the official host or repeats a page, or the account
                answer isn't JSON or isn't an object.
            IncompleteResponseError: The account answer has no ``account_number``, or an
                empty one or one that isn't text.
            UnreadableFieldError: An open order holds a value its model can't read; an
                ended one is left out unread.
            RequestTimeoutError: The account read or a page got no answer in time.
            ConnectionFailedError: The account read or a page couldn't reach Robinhood.
        """
        return self._run(_open_orders(self._state))

    def get_crypto_api_order_info(self, order_id: str) -> CryptoApiOrder:
        """Read one crypto order on the API's account by its id.

        The account's number is read first, from the account the API keys belong to; the order
        is read on that account.

        Args:
            order_id: The order's id, as Robinhood gave it.

        Returns:
            The order.

        Raises:
            TypeError: ``order_id`` isn't a ``str``.
            ValueError: ``order_id`` is empty or holds a character other than an ASCII
                letter, a digit or ``-``.
            CryptoApiKeysMissingError: The client holds no keys.
            CryptoApiKeysRefusedError: Robinhood refused the keys or the signature (401).
            RequestRefusedError: Robinhood refused the account read or the order read with
                another status, such as a 404 for an order id it doesn't know, with its
                status and body.
            UnexpectedResponseError: The account or order answer isn't JSON, or the account
                answer isn't an object.
            IncompleteResponseError: The account answer has no ``account_number``, or an
                empty one or one that isn't text.
            UnreadableFieldError: The order holds a value its model can't read.
            RequestTimeoutError: The account read or the order read got no answer in time.
            ConnectionFailedError: The account read or the order read couldn't reach
                Robinhood.
        """
        return self._run(_order_info(self._state, order_id))

    def cancel_crypto_api_order(self, order_id: str) -> CryptoApiOrder | None:
        """Cancel one crypto order on the API's account by its id.

        The account's number and the order are read first; a failure there sends no cancel. Then one
        POST is sent, once and never again. Unless Robinhood rejects it with a 4xx status other than
        a 408 or 409, 401 included, read the order with ``get_crypto_api_order_info`` before
        cancelling again: the cancel may have reached Robinhood.

        Args:
            order_id: The order's id, as Robinhood gave it.

        Returns:
            The order, when Robinhood answers with it; ``None`` when its answer holds no
            order, such as a JSON string, as v2 answers. ``None`` means Robinhood took the
            cancel, not that the order has ended: read it back with
            ``get_crypto_api_order_info`` until its state is ``canceled``, ``filled`` or
            ``failed``; an order that filled before the cancel took effect reads ``filled``.

        Raises:
            TypeError: ``order_id`` isn't a ``str``; nothing is sent.
            ValueError: ``order_id`` is empty or holds a character other than an ASCII
                letter, a digit or ``-``; nothing is sent.
            CryptoApiKeysMissingError: The client holds no keys; nothing is sent.
            CryptoApiKeysRefusedError: Robinhood refused the keys or the signature (401) on
                the account read or the order read, and no cancel is sent, or on the cancel,
                which it refused.
            IncompleteResponseError: The account answer has no ``account_number``, or an
                empty one or one that isn't text; no cancel is sent.
            RequestRefusedError: Robinhood refused the account read or the order read with another
                status, such as 404 for an order id it doesn't know, read before the cancel, and no
                cancel is sent; or it answered the cancel with another status: a 4xx other than a
                408 or 409 refuses it, such as for an order already cancelled, and after a 408, a
                409 or a 5xx the cancel may have been accepted. Its ``status`` and ``body`` hold the
                answer.
            UnexpectedResponseError: The account or order answer isn't JSON, or the account
                answer isn't an object, and no cancel is sent; or Robinhood answered the
                cancel 2xx with a body that is neither JSON nor ``text/plain``, such as a
                gateway's HTML page, or with JSON other than a string that can't be read as
                an order or is a non-empty object with no order ``id`` or another order's;
                the cancel may have been accepted. Its ``status`` and ``body`` hold the
                answer.
            RequestTimeoutError: The account read or the order read got no answer in time,
                and no cancel is sent; or the cancel got none, and it may have been accepted.
            ConnectionFailedError: The account read or the order read couldn't reach
                Robinhood, and no cancel is sent; or the cancel couldn't, and it may have been
                accepted.
        """
        return self._run(_cancel(self._state, order_id))

    def cancel_all_crypto_api_orders(self) -> list[CryptoApiOrder]:
        """Cancel every open crypto order on the API's account, one at a time.

        The account's number is read first, from the account the API keys belong to; its open
        orders are read and cancelled on that account. The open orders are read as
        ``get_all_open_crypto_api_orders`` reads them, then each is cancelled once, in the order
        read, and never resent; an order listed twice is cancelled once. A failed cancel doesn't
        stop the rest: every open order the call can name is tried, then ``CancelAllError``
        names the ids cancelled and the ids that failed, such as an order cancelled between the
        read and its cancel, whose cancel Robinhood refuses. A cancel whose answer makes
        ``cancel_crypto_api_order`` raise ``UnexpectedResponseError`` counts as failed, though
        Robinhood may have cancelled the order.

        It also tries to cancel the open orders placed in the Robinhood app or through the
        library's other crypto order methods, such as ``order_buy_crypto_limit``: Robinhood
        keeps them in the same order history.

        A cancel answered 401 (``CryptoApiKeysRefusedError``) stops the run, since every cancel
        left would be refused too, and the cancels left aren't sent. Any other exception that
        isn't a ``RequestFailedError`` stops it the same way, and the cancel it stopped may have
        been accepted. Either carries a note counting the orders cancelled, failed, not
        attempted and not cancellable; a ``KeyboardInterrupt`` or a task cancellation carries no
        such note. An order counted as cancelled may still read open for a few seconds after its
        cancel is taken: read the open orders again with ``get_all_open_crypto_api_orders``
        after a moment to see what is left.

        An open order the call can't read or name isn't cancelled, and ``CancelAllError`` counts
        it in ``uncancelled``. Cancel the order in the Robinhood app, or, for an order placed
        through the official API, with ``cancel_crypto_api_order`` by the id its placement returned.
        For one placed through the library's other crypto order methods, use
        ``cancel_crypto_order``. "A crypto cancel-all leaves an unreadable order" on the
        Troubleshooting page says how to find it with ``get_all_crypto_api_orders``. An ended order
        the model can't read is left out.

        Returns:
            The open orders as read before cancelling, each once, as first read, when each
            was cancelled; ``[]``, with no cancel sent, when none is open.

        Raises:
            UnexpectedResponseError: A page isn't an object with a ``results`` list, or its
                ``next`` link leaves the official host or repeats a page, or the account answer
                isn't JSON or isn't an object; no cancel is sent.
            IncompleteResponseError: The account answer has no ``account_number``, or an empty
                one or one that isn't text; no cancel is sent.
            CryptoApiKeysMissingError: The client holds no keys; nothing is sent.
            CryptoApiKeysRefusedError: Robinhood refused the keys or the signature (401) on
                the read, and no cancel is sent, or on a cancel, which stops the run with a
                note.
            CancelAllError: At least one cancel failed, or at least one open order couldn't
                be read or named, after every other cancel was sent; ``uncancelled`` counts
                the open orders not cancelled.
            RequestRefusedError: Robinhood refused the account read or a page with another
                status; no cancel is sent.
            RequestTimeoutError: The account read or a page got no answer in time; no cancel is
                sent.
            ConnectionFailedError: The account read or a page couldn't reach Robinhood; no
                cancel is sent.
        """
        return self._run(_cancel_all(self._state))


class AsyncMethods(AsyncCore):
    """The official Crypto Trading API order methods on ``AsyncClient``, as coroutines."""

    async def order_crypto_api_market(
        self,
        symbol: str,
        quantity: Decimal | str | int,
        side: str,
        *,
        client_order_id: str | None = None,
    ) -> CryptoApiOrder:
        """Place a market order for a quantity of a crypto pair through the official API.

        The pair is read first, for its increments, then the order is POSTed once and never
        again: after a failure, look for the exception's ``client_order_id`` in
        ``get_all_crypto_api_orders(symbol=...)``, with the pair's symbol, before placing the
        order again. An interrupted call raises no such exception: to know the id whatever
        interrupts the call, give your own ``client_order_id``, keep it and look for it the same
        way; ``CryptoApiOrderSentError`` says what to check without one. Every value is sent as
        given, or refused, and never rounded: ``quantity`` must be a whole multiple of the
        pair's ``asset_increment``.

        Args:
            symbol: The pair's symbol, such as ``"BTC-USD"``; trimmed and upper-cased.
            quantity: The quantity of the asset, greater than zero, as a ``Decimal``, a
                ``str`` or an ``int``.
            side: ``"buy"`` or ``"sell"``.
            client_order_id: The order's client order id, a UUID in lower case with hyphens,
                as ``str(uuid.uuid4())`` writes it, sent as given; ``None``, the default,
                sends a fresh UUID4.

        Returns:
            The order Robinhood placed, with the client order id it carried.

        Raises:
            TypeError: ``symbol`` or ``side`` isn't a ``str``, ``quantity`` is a ``bool``, a
                ``float`` or another type, or ``client_order_id`` is neither a ``str`` nor
                ``None``; nothing is sent.
            ValueError: ``symbol`` or ``client_order_id`` is empty after trimming,
                ``client_order_id`` isn't a UUID in lower case with hyphens, ``quantity``
                isn't a finite decimal number greater than zero, or ``side`` is neither
                ``"buy"`` nor ``"sell"``, and nothing is sent; or ``quantity`` isn't a whole
                multiple of the pair's ``asset_increment``, and only the pair was read.
            UnknownCryptoPairError: The pair read doesn't know ``symbol``; no order is sent.
            UnreadableFieldError: The pair read holds a value its model can't read; no order
                is sent.
            CryptoApiPairUnusableError: The pair's ``asset_increment`` is absent, zero or
                negative; no order is sent.
            CryptoApiKeysMissingError: The client holds no keys; nothing is sent.
            CryptoApiKeysRefusedError: Robinhood refused the keys on the pair read (401).
            RequestFailedError: The pair read failed; no order is sent.
            CryptoApiOrderSentError: The order's POST went out, then failed; it is also
                that failure's kind, and carries the ``client_order_id`` sent. A success
                answer that isn't a readable order raises
                ``CryptoApiOrderUnexpectedResponseError``, with ``status`` and ``body``.
        """
        return await self._run(
            _market(self._state, symbol, quantity, side, client_order_id=client_order_id)
        )

    async def order_crypto_api_limit(  # noqa: PLR0913 -- the convention's argument order fixes them
        self,
        symbol: str,
        quantity_or_price: Decimal | str | int,
        side: str,
        limit_price: Decimal | str | int,
        *,
        amount_in: str = "quantity",
        client_order_id: str | None = None,
    ) -> CryptoApiOrder:
        """Place a limit order by quantity or dollar amount through the official API.

        The pair is read first, for its increments, then the order is POSTed once and never
        again: after a failure, look for the exception's ``client_order_id`` in
        ``get_all_crypto_api_orders(symbol=...)``, with the pair's symbol, before placing the
        order again. An interrupted call raises no such exception: to know the id whatever
        interrupts the call, give your own ``client_order_id``, keep it and look for it the same
        way; ``CryptoApiOrderSentError`` says what to check without one. Every value is sent as
        given, or refused, and never rounded by the library: a quantity must be a whole multiple
        of the pair's ``asset_increment``, and ``limit_price`` of its ``quote_increment``;
        Robinhood's docs give a dollar amount no increment, so the library checks it against
        none. For an order by dollar amount, Robinhood decides the quantity it buys or sells. A
        limit order takes no time in force.

        Args:
            symbol: The pair's symbol, such as ``"BTC-USD"``; trimmed and upper-cased.
            quantity_or_price: The quantity of the asset, or with ``amount_in="price"`` the
                amount in the quote currency, greater than zero, as a ``Decimal``, a ``str``
                or an ``int``.
            side: ``"buy"`` or ``"sell"``.
            limit_price: The limit price, greater than zero, as a ``Decimal``, a ``str`` or
                an ``int``.
            amount_in: ``"quantity"`` or ``"price"``: what ``quantity_or_price`` is.
            client_order_id: The order's client order id, a UUID in lower case with hyphens,
                as ``str(uuid.uuid4())`` writes it, sent as given; ``None``, the default,
                sends a fresh UUID4.

        Returns:
            The order Robinhood placed, with the client order id it carried.

        Raises:
            TypeError: An argument has a type it can't take; nothing is sent.
            ValueError: ``symbol`` or ``client_order_id`` is empty after trimming,
                ``client_order_id`` isn't a UUID in lower case with hyphens, a number isn't
                a finite decimal number greater than zero, or ``side`` or ``amount_in`` isn't
                one of its values, and nothing is sent; or a number isn't a whole multiple of
                the pair's increment for it, and only the pair was read.
            UnknownCryptoPairError: The pair read doesn't know ``symbol``; no order is sent.
            UnreadableFieldError: The pair read holds a value its model can't read; no order
                is sent.
            CryptoApiPairUnusableError: An increment the order needs is absent, zero or
                negative; no order is sent.
            CryptoApiKeysMissingError: The client holds no keys; nothing is sent.
            CryptoApiKeysRefusedError: Robinhood refused the keys on the pair read (401).
            RequestFailedError: The pair read failed; no order is sent.
            CryptoApiOrderSentError: The order's POST went out, then failed; it is also
                that failure's kind, and carries the ``client_order_id`` sent. A success
                answer that isn't a readable order raises
                ``CryptoApiOrderUnexpectedResponseError``, with ``status`` and ``body``.
        """
        return await self._run(
            _limit(
                self._state,
                symbol,
                quantity_or_price,
                side,
                limit_price=limit_price,
                amount_in=amount_in,
                client_order_id=client_order_id,
            )
        )

    async def order_crypto_api_stop_loss(  # noqa: PLR0913 -- the convention's argument order fixes them
        self,
        symbol: str,
        quantity_or_price: Decimal | str | int,
        side: str,
        stop_price: Decimal | str | int,
        *,
        amount_in: str = "quantity",
        time_in_force: str = "gtc",
        client_order_id: str | None = None,
    ) -> CryptoApiOrder:
        """Place a stop-loss order by quantity or dollar amount through the official API.

        The pair is read first, for its increments, then the order is POSTed once and never
        again: after a failure, look for the exception's ``client_order_id`` in
        ``get_all_crypto_api_orders(symbol=...)``, with the pair's symbol, before placing the
        order again. An interrupted call raises no such exception: to know the id whatever
        interrupts the call, give your own ``client_order_id``, keep it and look for it the same
        way; ``CryptoApiOrderSentError`` says what to check without one. Every value is sent as
        given, or refused, and never rounded by the library: a quantity must be a whole multiple
        of the pair's ``asset_increment``, and ``stop_price`` of its ``quote_increment``;
        Robinhood's docs give a dollar amount no increment, so the library checks it against
        none. For an order by dollar amount, Robinhood decides the quantity it buys or sells.

        Args:
            symbol: The pair's symbol, such as ``"BTC-USD"``; trimmed and upper-cased.
            quantity_or_price: The quantity of the asset, or with ``amount_in="price"`` the
                amount in the quote currency, greater than zero, as a ``Decimal``, a ``str``
                or an ``int``.
            side: ``"buy"`` or ``"sell"``.
            stop_price: The stop price, greater than zero, as a ``Decimal``, a ``str`` or an
                ``int``.
            amount_in: ``"quantity"`` or ``"price"``: what ``quantity_or_price`` is.
            time_in_force: ``"gtc"`` (good till cancelled), the default, ``"gfd"`` (good for
                the day), ``"gfw"`` (good for the week) or ``"gfm"`` (good for the month), in
                any case and with or without spaces around it; it is sent lower-cased.
            client_order_id: The order's client order id, a UUID in lower case with hyphens,
                as ``str(uuid.uuid4())`` writes it, sent as given; ``None``, the default,
                sends a fresh UUID4.

        Returns:
            The order Robinhood placed, with the client order id it carried.

        Raises:
            TypeError: An argument has a type it can't take; nothing is sent.
            ValueError: ``symbol`` or ``client_order_id`` is empty after trimming,
                ``client_order_id`` isn't a UUID in lower case with hyphens, a number isn't
                a finite decimal number greater than zero, or ``side``, ``amount_in`` or
                ``time_in_force`` isn't one of its values, and nothing is sent; or a number
                isn't a whole multiple of the pair's increment for it, and only the pair was
                read.
            UnknownCryptoPairError: The pair read doesn't know ``symbol``; no order is sent.
            UnreadableFieldError: The pair read holds a value its model can't read; no order
                is sent.
            CryptoApiPairUnusableError: An increment the order needs is absent, zero or
                negative; no order is sent.
            CryptoApiKeysMissingError: The client holds no keys; nothing is sent.
            CryptoApiKeysRefusedError: Robinhood refused the keys on the pair read (401).
            RequestFailedError: The pair read failed; no order is sent.
            CryptoApiOrderSentError: The order's POST went out, then failed; it is also
                that failure's kind, and carries the ``client_order_id`` sent. A success
                answer that isn't a readable order raises
                ``CryptoApiOrderUnexpectedResponseError``, with ``status`` and ``body``.
        """
        return await self._run(
            _stop_loss(
                self._state,
                symbol,
                quantity_or_price,
                side,
                stop_price=stop_price,
                amount_in=amount_in,
                time_in_force=time_in_force,
                client_order_id=client_order_id,
            )
        )

    async def order_crypto_api_stop_limit(  # noqa: PLR0913 -- the convention's argument order fixes them
        self,
        symbol: str,
        quantity_or_price: Decimal | str | int,
        side: str,
        limit_price: Decimal | str | int,
        stop_price: Decimal | str | int,
        *,
        amount_in: str = "quantity",
        time_in_force: str = "gtc",
        client_order_id: str | None = None,
    ) -> CryptoApiOrder:
        """Place a stop-limit order by quantity or dollar amount through the official API.

        The pair is read first, for its increments, then the order is POSTed once and never
        again: after a failure, look for the exception's ``client_order_id`` in
        ``get_all_crypto_api_orders(symbol=...)``, with the pair's symbol, before placing the
        order again. An interrupted call raises no such exception: to know the id whatever
        interrupts the call, give your own ``client_order_id``, keep it and look for it the same
        way; ``CryptoApiOrderSentError`` says what to check without one. Every value is sent as
        given, or refused, and never rounded by the library: a quantity must be a whole multiple
        of the pair's ``asset_increment``, and ``limit_price`` and ``stop_price`` of its
        ``quote_increment``; Robinhood's docs give a dollar amount no increment, so the library
        checks it against none. For an order by dollar amount, Robinhood decides the quantity it
        buys or sells.

        Args:
            symbol: The pair's symbol, such as ``"BTC-USD"``; trimmed and upper-cased.
            quantity_or_price: The quantity of the asset, or with ``amount_in="price"`` the
                amount in the quote currency, greater than zero, as a ``Decimal``, a ``str``
                or an ``int``.
            side: ``"buy"`` or ``"sell"``.
            limit_price: The limit price, greater than zero, as a ``Decimal``, a ``str`` or
                an ``int``.
            stop_price: The stop price, greater than zero, as a ``Decimal``, a ``str`` or an
                ``int``.
            amount_in: ``"quantity"`` or ``"price"``: what ``quantity_or_price`` is.
            time_in_force: ``"gtc"`` (good till cancelled), the default, ``"gfd"`` (good for
                the day), ``"gfw"`` (good for the week) or ``"gfm"`` (good for the month), in
                any case and with or without spaces around it; it is sent lower-cased.
            client_order_id: The order's client order id, a UUID in lower case with hyphens,
                as ``str(uuid.uuid4())`` writes it, sent as given; ``None``, the default,
                sends a fresh UUID4.

        Returns:
            The order Robinhood placed, with the client order id it carried.

        Raises:
            TypeError: An argument has a type it can't take; nothing is sent.
            ValueError: ``symbol`` or ``client_order_id`` is empty after trimming,
                ``client_order_id`` isn't a UUID in lower case with hyphens, a number isn't
                a finite decimal number greater than zero, or ``side``, ``amount_in`` or
                ``time_in_force`` isn't one of its values, and nothing is sent; or a number
                isn't a whole multiple of the pair's increment for it, and only the pair was
                read.
            UnknownCryptoPairError: The pair read doesn't know ``symbol``; no order is sent.
            UnreadableFieldError: The pair read holds a value its model can't read; no order
                is sent.
            CryptoApiPairUnusableError: An increment the order needs is absent, zero or
                negative; no order is sent.
            CryptoApiKeysMissingError: The client holds no keys; nothing is sent.
            CryptoApiKeysRefusedError: Robinhood refused the keys on the pair read (401).
            RequestFailedError: The pair read failed; no order is sent.
            CryptoApiOrderSentError: The order's POST went out, then failed; it is also
                that failure's kind, and carries the ``client_order_id`` sent. A success
                answer that isn't a readable order raises
                ``CryptoApiOrderUnexpectedResponseError``, with ``status`` and ``body``.
        """
        return await self._run(
            _stop_limit(
                self._state,
                symbol,
                quantity_or_price,
                side,
                limit_price=limit_price,
                stop_price=stop_price,
                amount_in=amount_in,
                time_in_force=time_in_force,
                client_order_id=client_order_id,
            )
        )

    async def get_all_crypto_api_orders(  # noqa: PLR0913 -- one keyword per filter the API takes
        self,
        *,
        created_at_start: str | datetime.date | None = None,
        created_at_end: str | datetime.date | None = None,
        updated_at_start: str | datetime.date | None = None,
        updated_at_end: str | datetime.date | None = None,
        symbol: str | None = None,
        side: str | None = None,
        order_type: str | None = None,
        state: str | None = None,
    ) -> list[CryptoApiOrder]:
        """Read every crypto order on the API's account, or those matching the filters you give.

        The account's number is read first, from the account the API keys belong to; the orders
        are read on that account. Every page is read, and the orders come back as Robinhood
        lists them. Each filter is sent only when given.

        It includes the orders placed in the Robinhood app or through the library's other
        crypto order methods, such as ``order_buy_crypto_limit``: Robinhood keeps them in the
        same order history.

        Each time bound takes a ``datetime`` with a time zone, sent in UTC; a
        ``datetime.date``, meaning midnight UTC that day; or an ISO 8601 string, sent as
        given with surrounding whitespace removed.

        Args:
            created_at_start: Only orders placed at or after this time.
            created_at_end: Only orders placed at or before this time.
            updated_at_start: Only orders last changed at or after this time.
            updated_at_end: Only orders last changed at or before this time.
            symbol: Only orders for this pair, such as ``"BTC-USD"``; trimmed and
                upper-cased.
            side: Only ``"buy"`` or only ``"sell"`` orders.
            order_type: Only orders of this kind: ``"limit"``, ``"market"``,
                ``"stop_limit"`` or ``"stop_loss"``; sent as the API's ``type`` filter.
            state: Only orders in this state: ``"open"``, ``"canceled"``,
                ``"partially_filled"``, ``"filled"`` or ``"failed"``.

        Returns:
            The orders; ``[]`` when there are none.

        Raises:
            TypeError: A time bound is a ``datetime`` without a time zone or isn't a
                ``datetime``, a ``datetime.date`` or a ``str``, or another filter isn't
                ``None`` and isn't a ``str``.
            ValueError: A time bound is an empty or blank string, or a ``datetime`` outside
                the years 1 to 9999 once in UTC; ``symbol`` is empty after trimming; or
                ``side``, ``order_type`` or ``state`` isn't one of its values.
            CryptoApiKeysMissingError: The client holds no keys.
            CryptoApiKeysRefusedError: Robinhood refused the keys or the signature (401).
            RequestRefusedError: Robinhood refused the account read or a page with another
                status.
            UnexpectedResponseError: A page isn't an object with a ``results`` list, or a
                ``next`` link leaves the official host or repeats a page, or the account
                answer isn't JSON or isn't an object.
            IncompleteResponseError: The account answer has no ``account_number``, or an
                empty one or one that isn't text.
            UnreadableFieldError: An order holds a value its model can't read.
            RequestTimeoutError: The account read or a page got no answer in time.
            ConnectionFailedError: The account read or a page couldn't reach Robinhood.
        """
        filters = [
            ("created_at_start", created_at_start),
            ("created_at_end", created_at_end),
            ("updated_at_start", updated_at_start),
            ("updated_at_end", updated_at_end),
            ("symbol", symbol),
            ("side", side),
            ("order_type", order_type),
            ("state", state),
        ]
        return await self._run(_filtered_orders(self._state, filters))

    async def get_all_open_crypto_api_orders(self) -> list[CryptoApiOrder]:
        """Read every open crypto order on the API's account.

        The account's number is read first, from the account the API keys belong to; the orders
        are read on that account. Every page of the order list is read, unfiltered, and the
        orders kept are those in every state but ``canceled``, ``filled`` and ``failed``:
        ``open``, ``partially_filled``, and a state the API doesn't list or no state at all
        count as open.

        It includes the open orders placed in the Robinhood app or through the library's
        other crypto order methods, such as ``order_buy_crypto_limit``: Robinhood keeps them
        in the same order history.

        Returns:
            The open orders, in Robinhood's order; ``[]`` when none is open.

        Raises:
            CryptoApiKeysMissingError: The client holds no keys.
            CryptoApiKeysRefusedError: Robinhood refused the keys or the signature (401).
            RequestRefusedError: Robinhood refused the account read or a page with another
                status.
            UnexpectedResponseError: A page isn't an object with a ``results`` list, or a
                ``next`` link leaves the official host or repeats a page, or the account
                answer isn't JSON or isn't an object.
            IncompleteResponseError: The account answer has no ``account_number``, or an
                empty one or one that isn't text.
            UnreadableFieldError: An open order holds a value its model can't read; an
                ended one is left out unread.
            RequestTimeoutError: The account read or a page got no answer in time.
            ConnectionFailedError: The account read or a page couldn't reach Robinhood.
        """
        return await self._run(_open_orders(self._state))

    async def get_crypto_api_order_info(self, order_id: str) -> CryptoApiOrder:
        """Read one crypto order on the API's account by its id.

        The account's number is read first, from the account the API keys belong to; the order
        is read on that account.

        Args:
            order_id: The order's id, as Robinhood gave it.

        Returns:
            The order.

        Raises:
            TypeError: ``order_id`` isn't a ``str``.
            ValueError: ``order_id`` is empty or holds a character other than an ASCII
                letter, a digit or ``-``.
            CryptoApiKeysMissingError: The client holds no keys.
            CryptoApiKeysRefusedError: Robinhood refused the keys or the signature (401).
            RequestRefusedError: Robinhood refused the account read or the order read with
                another status, such as a 404 for an order id it doesn't know, with its
                status and body.
            UnexpectedResponseError: The account or order answer isn't JSON, or the account
                answer isn't an object.
            IncompleteResponseError: The account answer has no ``account_number``, or an
                empty one or one that isn't text.
            UnreadableFieldError: The order holds a value its model can't read.
            RequestTimeoutError: The account read or the order read got no answer in time.
            ConnectionFailedError: The account read or the order read couldn't reach
                Robinhood.
        """
        return await self._run(_order_info(self._state, order_id))

    async def cancel_crypto_api_order(self, order_id: str) -> CryptoApiOrder | None:
        """Cancel one crypto order on the API's account by its id.

        The account's number and the order are read first; a failure there sends no cancel. Then one
        POST is sent, once and never again. Unless Robinhood rejects it with a 4xx status other than
        a 408 or 409, 401 included, read the order with ``get_crypto_api_order_info`` before
        cancelling again: the cancel may have reached Robinhood.

        Args:
            order_id: The order's id, as Robinhood gave it.

        Returns:
            The order, when Robinhood answers with it; ``None`` when its answer holds no
            order, such as a JSON string, as v2 answers. ``None`` means Robinhood took the
            cancel, not that the order has ended: read it back with
            ``get_crypto_api_order_info`` until its state is ``canceled``, ``filled`` or
            ``failed``; an order that filled before the cancel took effect reads ``filled``.

        Raises:
            TypeError: ``order_id`` isn't a ``str``; nothing is sent.
            ValueError: ``order_id`` is empty or holds a character other than an ASCII
                letter, a digit or ``-``; nothing is sent.
            CryptoApiKeysMissingError: The client holds no keys; nothing is sent.
            CryptoApiKeysRefusedError: Robinhood refused the keys or the signature (401) on
                the account read or the order read, and no cancel is sent, or on the cancel,
                which it refused.
            IncompleteResponseError: The account answer has no ``account_number``, or an
                empty one or one that isn't text; no cancel is sent.
            RequestRefusedError: Robinhood refused the account read or the order read with another
                status, such as 404 for an order id it doesn't know, read before the cancel, and no
                cancel is sent; or it answered the cancel with another status: a 4xx other than a
                408 or 409 refuses it, such as for an order already cancelled, and after a 408, a
                409 or a 5xx the cancel may have been accepted. Its ``status`` and ``body`` hold the
                answer.
            UnexpectedResponseError: The account or order answer isn't JSON, or the account
                answer isn't an object, and no cancel is sent; or Robinhood answered the
                cancel 2xx with a body that is neither JSON nor ``text/plain``, such as a
                gateway's HTML page, or with JSON other than a string that can't be read as
                an order or is a non-empty object with no order ``id`` or another order's;
                the cancel may have been accepted. Its ``status`` and ``body`` hold the
                answer.
            RequestTimeoutError: The account read or the order read got no answer in time,
                and no cancel is sent; or the cancel got none, and it may have been accepted.
            ConnectionFailedError: The account read or the order read couldn't reach
                Robinhood, and no cancel is sent; or the cancel couldn't, and it may have been
                accepted.
        """
        return await self._run(_cancel(self._state, order_id))

    async def cancel_all_crypto_api_orders(self) -> list[CryptoApiOrder]:
        """Cancel every open crypto order on the API's account, one at a time.

        The account's number is read first, from the account the API keys belong to; its open
        orders are read and cancelled on that account. The open orders are read as
        ``get_all_open_crypto_api_orders`` reads them, then each is cancelled once, in the order
        read, and never resent; an order listed twice is cancelled once. A failed cancel doesn't
        stop the rest: every open order the call can name is tried, then ``CancelAllError``
        names the ids cancelled and the ids that failed, such as an order cancelled between the
        read and its cancel, whose cancel Robinhood refuses. A cancel whose answer makes
        ``cancel_crypto_api_order`` raise ``UnexpectedResponseError`` counts as failed, though
        Robinhood may have cancelled the order.

        It also tries to cancel the open orders placed in the Robinhood app or through the
        library's other crypto order methods, such as ``order_buy_crypto_limit``: Robinhood
        keeps them in the same order history.

        A cancel answered 401 (``CryptoApiKeysRefusedError``) stops the run, since every cancel
        left would be refused too, and the cancels left aren't sent. Any other exception that
        isn't a ``RequestFailedError`` stops it the same way, and the cancel it stopped may have
        been accepted. Either carries a note counting the orders cancelled, failed, not
        attempted and not cancellable; a ``KeyboardInterrupt`` or a task cancellation carries no
        such note. An order counted as cancelled may still read open for a few seconds after its
        cancel is taken: read the open orders again with ``get_all_open_crypto_api_orders``
        after a moment to see what is left.

        An open order the call can't read or name isn't cancelled, and ``CancelAllError`` counts
        it in ``uncancelled``. Cancel the order in the Robinhood app, or, for an order placed
        through the official API, with ``cancel_crypto_api_order`` by the id its placement returned.
        For one placed through the library's other crypto order methods, use
        ``cancel_crypto_order``. "A crypto cancel-all leaves an unreadable order" on the
        Troubleshooting page says how to find it with ``get_all_crypto_api_orders``. An ended order
        the model can't read is left out.

        Returns:
            The open orders as read before cancelling, each once, as first read, when each
            was cancelled; ``[]``, with no cancel sent, when none is open.

        Raises:
            UnexpectedResponseError: A page isn't an object with a ``results`` list, or its
                ``next`` link leaves the official host or repeats a page, or the account answer
                isn't JSON or isn't an object; no cancel is sent.
            IncompleteResponseError: The account answer has no ``account_number``, or an empty
                one or one that isn't text; no cancel is sent.
            CryptoApiKeysMissingError: The client holds no keys; nothing is sent.
            CryptoApiKeysRefusedError: Robinhood refused the keys or the signature (401) on
                the read, and no cancel is sent, or on a cancel, which stops the run with a
                note.
            CancelAllError: At least one cancel failed, or at least one open order couldn't
                be read or named, after every other cancel was sent; ``uncancelled`` counts
                the open orders not cancelled.
            RequestRefusedError: Robinhood refused the account read or a page with another
                status; no cancel is sent.
            RequestTimeoutError: The account read or a page got no answer in time; no cancel is
                sent.
            ConnectionFailedError: The account read or a page couldn't reach Robinhood; no
                cancel is sent.
        """
        return await self._run(_cancel_all(self._state))
