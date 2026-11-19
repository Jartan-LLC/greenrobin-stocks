"""Crypto orders through the official Crypto Trading API: placed exactly as asked, sent once.

Every call uses the v1 endpoints, signed through LI-002, and none falls back to the app's
private crypto endpoints or the session's request path. A placement checks its input in
two stages before its POST: first everything that needs no data, before any request; then,
after LI-003's read of the pair, each value against the pair's increment, exactly, never
rounding. The POST carries a fresh client order id and goes out once; every failure after it
carries that id (``order_errors``).
"""

import uuid
from collections.abc import Sequence
from decimal import Decimal

from greenrobin_stocks._core import AsyncCore, ClientState, Routine, SyncCore
from greenrobin_stocks._crypto.arithmetic import is_multiple
from greenrobin_stocks._crypto_trading_api.order_errors import (
    SENT_KINDS,
    CryptoApiPairUnusableError,
    sent_error,
)
from greenrobin_stocks._crypto_trading_api.order_models import CryptoApiOrder
from greenrobin_stocks._crypto_trading_api.read_models import CryptoApiTradingPair
from greenrobin_stocks._crypto_trading_api.reads import trading_pairs_for_symbols
from greenrobin_stocks._crypto_trading_api.signed import signed_request
from greenrobin_stocks._market_data import UnknownSymbol, UnknownSymbolError, normalize_symbol
from greenrobin_stocks._models.base import build
from greenrobin_stocks._models.numeric_input import check_number, plain_decimal
from greenrobin_stocks._request import JSONValue

ORDERS_PATH = "/api/v1/crypto/trading/orders/"
SIDES = ("buy", "sell")
AMOUNT_FORMS = ("quantity", "price")
TIMES_IN_FORCE = ("gtc", "gfd", "gfw", "gfm")

_QUANTITY_FIELD = "asset_increment"
_PRICE_FIELD = "quote_increment"

# Passed for an option the order's kind doesn't take, so it is neither checked nor sent;
# ``None`` from a caller is still refused.
_NOT_TAKEN = object()


def new_client_order_id() -> str:
    """Return a fresh client order id for one placement: a random UUID4, as text.

    The one point a test replaces to fix the id an exact body carries.
    """
    return str(uuid.uuid4())


def _joined(values: Sequence[str]) -> str:
    quoted = [repr(value) for value in values]
    return f"{', '.join(quoted[:-1])} or {quoted[-1]}"


def _choice(value: object, name: str, values: Sequence[str]) -> str:
    """Return ``value`` when it is one of ``values``, as given.

    Raises:
        TypeError: ``value`` isn't a ``str``.
        ValueError: ``value`` isn't one of ``values``.
    """
    if not isinstance(value, str):
        msg = f"{name} must be a str, one of {_joined(values)}, not {type(value).__name__}"
        raise TypeError(msg)
    if value not in values:
        one_of = "" if len(values) == 2 else "one of "  # noqa: PLR2004 -- "a or b" reads plainer
        msg = f"{name} must be {one_of}{_joined(values)}, not {value!r}"
        raise ValueError(msg)
    return value


def _positive(value: object, name: str) -> Decimal:
    """Return ``value`` as the exact ``Decimal`` it is, when it is greater than zero.

    Raises:
        TypeError: ``value`` is a ``bool``, a ``float`` or another type the numeric rule
            refuses.
        ValueError: ``value`` is malformed, not finite, or zero or below.
    """
    checked = check_number(value, name)
    if checked <= 0:
        msg = f"{name} must be greater than zero, not {plain_decimal(checked)}"
        raise ValueError(msg)
    return checked


def _check_increment(
    pair: CryptoApiTradingPair, symbol: str, name: str, value: Decimal, field: str
) -> None:
    """Refuse ``value`` unless it is a whole multiple of the pair's ``field``.

    Raises:
        CryptoApiPairUnusableError: The pair's ``field`` is absent, zero or negative.
        ValueError: ``value`` isn't a whole multiple of it.
    """
    increment: Decimal | None = getattr(pair, field)
    if increment is None or increment <= 0:
        raise CryptoApiPairUnusableError(symbol, field)
    if not is_multiple(value, increment):
        msg = (
            f"{name} {plain_decimal(value)} is not a whole multiple of {symbol}'s {field} "
            f"{plain_decimal(increment)}"
        )
        raise ValueError(msg)


def _read_pair(state: ClientState, symbol: str) -> Routine[CryptoApiTradingPair]:
    (pair,) = yield from trading_pairs_for_symbols(state, [symbol])
    if isinstance(pair, UnknownSymbol):
        raise UnknownSymbolError(symbol)
    return pair


def _send(state: ClientState, body: JSONValue, client_order_id: str) -> Routine[CryptoApiOrder]:
    """Send the order's POST once and read its answer, mapping failures to carry the id.

    Raises:
        CryptoApiOrderSentError: The POST or reading its answer failed, as the subclass
            of the kind raised.
    """
    try:
        answer = yield from signed_request(state, "POST", ORDERS_PATH, json=body)
        return build(CryptoApiOrder, answer)
    except SENT_KINDS as error:
        sent = sent_error(error, client_order_id)
    # Raised once the handler has exited, so the mapped error chains nothing.
    raise sent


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
) -> Routine[CryptoApiOrder]:
    """Check, then place, one official-API order of ``order_type``.

    ``amount`` and each of ``prices`` pair an argument's name with its value. A kind without
    an amount form or a time in force leaves it out: an asset quantity, and no time in force.
    """
    checked_symbol = normalize_symbol(symbol)
    amount_name, amount_value = amount
    checked_amount = _positive(amount_value, amount_name)
    checked_side = _choice(side, "side", SIDES)
    checked_prices = [(name, _positive(value, name)) for name, value in prices]
    form = "quantity" if amount_in is _NOT_TAKEN else _choice(amount_in, "amount_in", AMOUNT_FORMS)
    checked_time_in_force = (
        None
        if time_in_force is _NOT_TAKEN
        else _choice(time_in_force, "time_in_force", TIMES_IN_FORCE)
    )

    pair = yield from _read_pair(state, checked_symbol)
    by_quantity = form == "quantity"
    _check_increment(
        pair,
        checked_symbol,
        amount_name,
        checked_amount,
        _QUANTITY_FIELD if by_quantity else _PRICE_FIELD,
    )
    for name, value in checked_prices:
        _check_increment(pair, checked_symbol, name, value, _PRICE_FIELD)

    config: dict[str, JSONValue] = {
        "asset_quantity" if by_quantity else "quote_amount": plain_decimal(checked_amount)
    }
    config |= {name: plain_decimal(value) for name, value in checked_prices}
    if checked_time_in_force is not None:
        config["time_in_force"] = checked_time_in_force
    client_order_id = new_client_order_id()
    body: dict[str, JSONValue] = {
        "symbol": checked_symbol,
        "client_order_id": client_order_id,
        "side": checked_side,
        "type": order_type,
        f"{order_type}_order_config": config,
    }
    return (yield from _send(state, body, client_order_id))


def _market(
    state: ClientState, symbol: object, quantity: object, side: object
) -> Routine[CryptoApiOrder]:
    return _place(state, "market", symbol, ("quantity", quantity), side)


def _limit(  # noqa: PLR0913 -- the method's arguments, passed on
    state: ClientState,
    symbol: object,
    quantity_or_price: object,
    side: object,
    *,
    limit_price: object,
    amount_in: object,
) -> Routine[CryptoApiOrder]:
    return _place(
        state,
        "limit",
        symbol,
        ("quantity_or_price", quantity_or_price),
        side,
        prices=[("limit_price", limit_price)],
        amount_in=amount_in,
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
    )


class SyncMethods(SyncCore):
    """The official Crypto Trading API order methods on ``Client``."""

    def order_crypto_api_market(
        self, symbol: str, quantity: Decimal | str | int, side: str
    ) -> CryptoApiOrder:
        """Place a market order for a quantity of a crypto pair through the official API.

        Two requests are sent, in this order: the read of the pair, for its increments, then
        one POST of the order. The order is sent once and never again: after a failure, look
        for the exception's ``client_order_id`` in ``get_all_crypto_api_orders()`` before
        placing the order again. Every value is sent as given, or refused, and never
        rounded: ``quantity`` must be a whole multiple of the pair's ``asset_increment``.

        Args:
            symbol: The pair's symbol, such as ``"BTC-USD"``; trimmed and upper-cased.
            quantity: The quantity of the asset, greater than zero, as a ``Decimal``, a
                ``str`` or an ``int``.
            side: ``"buy"`` or ``"sell"``.

        Returns:
            The order Robinhood placed, with the client order id it carried.

        Raises:
            TypeError: ``symbol`` or ``side`` isn't a ``str``, or ``quantity`` is a
                ``bool``, a ``float`` or another type; nothing is sent.
            ValueError: ``symbol`` is empty after trimming, ``quantity`` isn't a finite
                decimal number greater than zero, or ``side`` is neither ``"buy"`` nor
                ``"sell"``, and nothing is sent; or ``quantity`` isn't a whole multiple of
                the pair's ``asset_increment``, and only the pair was read.
            UnknownSymbolError: The pair read doesn't know ``symbol``; no order is sent.
            CryptoApiPairUnusableError: The pair's ``asset_increment`` is absent, zero or
                negative; no order is sent.
            CryptoApiKeysMissingError: The client holds no keys; nothing is sent.
            CryptoApiKeysRefusedError: Robinhood refused the keys on the pair read (401).
            RequestFailedError: The pair read failed; no order is sent.
            CryptoApiOrderSentError: The order's POST went out, then failed: Robinhood
                refused it, answered something that isn't an order, timed out or couldn't
                be reached. It is also that failure's kind, such as
                ``RequestTimeoutError``, and carries the ``client_order_id`` sent.
        """
        return self._run(_market(self._state, symbol, quantity, side))

    def order_crypto_api_limit(
        self,
        symbol: str,
        quantity_or_price: Decimal | str | int,
        side: str,
        limit_price: Decimal | str | int,
        *,
        amount_in: str = "quantity",
    ) -> CryptoApiOrder:
        """Place a limit order for a crypto pair, by quantity or dollar amount, through the official API.

        Two requests are sent, in this order: the read of the pair, for its increments, then
        one POST of the order. The order is sent once and never again: after a failure, look
        for the exception's ``client_order_id`` in ``get_all_crypto_api_orders()`` before
        placing the order again. Every value is sent as given, or refused, and never
        rounded: a quantity must be a whole multiple of the pair's ``asset_increment``, and
        a dollar amount and ``limit_price`` of its ``quote_increment``. The official API
        takes no time in force on a limit order.

        Args:
            symbol: The pair's symbol, such as ``"BTC-USD"``; trimmed and upper-cased.
            quantity_or_price: The quantity of the asset, or with ``amount_in="price"`` the
                amount in the quote currency, greater than zero, as a ``Decimal``, a ``str``
                or an ``int``.
            side: ``"buy"`` or ``"sell"``.
            limit_price: The limit price, greater than zero, as a ``Decimal``, a ``str`` or
                an ``int``.
            amount_in: ``"quantity"`` or ``"price"``: what ``quantity_or_price`` is.

        Returns:
            The order Robinhood placed, with the client order id it carried.

        Raises:
            TypeError: An argument has a type it can't take; nothing is sent.
            ValueError: ``symbol`` is empty after trimming, a number isn't a finite decimal
                number greater than zero, or ``side`` or ``amount_in`` isn't one of its
                values, and nothing is sent; or a number isn't a whole multiple of the
                pair's increment for it, and only the pair was read.
            UnknownSymbolError: The pair read doesn't know ``symbol``; no order is sent.
            CryptoApiPairUnusableError: An increment the order needs is absent, zero or
                negative; no order is sent.
            CryptoApiKeysMissingError: The client holds no keys; nothing is sent.
            CryptoApiKeysRefusedError: Robinhood refused the keys on the pair read (401).
            RequestFailedError: The pair read failed; no order is sent.
            CryptoApiOrderSentError: The order's POST went out, then failed; it is also
                that failure's kind, and carries the ``client_order_id`` sent.
        """
        return self._run(
            _limit(
                self._state,
                symbol,
                quantity_or_price,
                side,
                limit_price=limit_price,
                amount_in=amount_in,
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
    ) -> CryptoApiOrder:
        """Place a stop-loss order for a crypto pair, by quantity or dollar amount, through the official API.

        Two requests are sent, in this order: the read of the pair, for its increments, then
        one POST of the order. The order is sent once and never again: after a failure, look
        for the exception's ``client_order_id`` in ``get_all_crypto_api_orders()`` before
        placing the order again. Every value is sent as given, or refused, and never
        rounded: a quantity must be a whole multiple of the pair's ``asset_increment``, and
        a dollar amount and ``stop_price`` of its ``quote_increment``.

        Args:
            symbol: The pair's symbol, such as ``"BTC-USD"``; trimmed and upper-cased.
            quantity_or_price: The quantity of the asset, or with ``amount_in="price"`` the
                amount in the quote currency, greater than zero, as a ``Decimal``, a ``str``
                or an ``int``.
            side: ``"buy"`` or ``"sell"``.
            stop_price: The stop price, greater than zero, as a ``Decimal``, a ``str`` or an
                ``int``.
            amount_in: ``"quantity"`` or ``"price"``: what ``quantity_or_price`` is.
            time_in_force: ``"gtc"``, ``"gfd"``, ``"gfw"`` or ``"gfm"``.

        Returns:
            The order Robinhood placed, with the client order id it carried.

        Raises:
            TypeError: An argument has a type it can't take; nothing is sent.
            ValueError: ``symbol`` is empty after trimming, a number isn't a finite decimal
                number greater than zero, or ``side``, ``amount_in`` or ``time_in_force``
                isn't one of its values, and nothing is sent; or a number isn't a whole
                multiple of the pair's increment for it, and only the pair was read.
            UnknownSymbolError: The pair read doesn't know ``symbol``; no order is sent.
            CryptoApiPairUnusableError: An increment the order needs is absent, zero or
                negative; no order is sent.
            CryptoApiKeysMissingError: The client holds no keys; nothing is sent.
            CryptoApiKeysRefusedError: Robinhood refused the keys on the pair read (401).
            RequestFailedError: The pair read failed; no order is sent.
            CryptoApiOrderSentError: The order's POST went out, then failed; it is also
                that failure's kind, and carries the ``client_order_id`` sent.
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
    ) -> CryptoApiOrder:
        """Place a stop-limit order for a crypto pair, by quantity or dollar amount, through the official API.

        Two requests are sent, in this order: the read of the pair, for its increments, then
        one POST of the order. The order is sent once and never again: after a failure, look
        for the exception's ``client_order_id`` in ``get_all_crypto_api_orders()`` before
        placing the order again. Every value is sent as given, or refused, and never
        rounded: a quantity must be a whole multiple of the pair's ``asset_increment``, and
        a dollar amount, ``limit_price`` and ``stop_price`` of its ``quote_increment``.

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
            time_in_force: ``"gtc"``, ``"gfd"``, ``"gfw"`` or ``"gfm"``.

        Returns:
            The order Robinhood placed, with the client order id it carried.

        Raises:
            TypeError: An argument has a type it can't take; nothing is sent.
            ValueError: ``symbol`` is empty after trimming, a number isn't a finite decimal
                number greater than zero, or ``side``, ``amount_in`` or ``time_in_force``
                isn't one of its values, and nothing is sent; or a number isn't a whole
                multiple of the pair's increment for it, and only the pair was read.
            UnknownSymbolError: The pair read doesn't know ``symbol``; no order is sent.
            CryptoApiPairUnusableError: An increment the order needs is absent, zero or
                negative; no order is sent.
            CryptoApiKeysMissingError: The client holds no keys; nothing is sent.
            CryptoApiKeysRefusedError: Robinhood refused the keys on the pair read (401).
            RequestFailedError: The pair read failed; no order is sent.
            CryptoApiOrderSentError: The order's POST went out, then failed; it is also
                that failure's kind, and carries the ``client_order_id`` sent.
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
            )
        )


class AsyncMethods(AsyncCore):
    """The official Crypto Trading API order methods on ``AsyncClient``, as coroutines."""

    async def order_crypto_api_market(
        self, symbol: str, quantity: Decimal | str | int, side: str
    ) -> CryptoApiOrder:
        """Place a market order through the official API, as ``Client``'s does.

        The pair is read, then one POST is sent, once. Every value is sent as given and
        never rounded: ``quantity`` must be a whole multiple of the pair's
        ``asset_increment``. After a failure, look for the exception's ``client_order_id``
        in ``get_all_crypto_api_orders()`` before placing the order again.

        Args:
            symbol: The pair's symbol, such as ``"BTC-USD"``.
            quantity: The quantity of the asset, greater than zero.
            side: ``"buy"`` or ``"sell"``.

        Returns:
            The order Robinhood placed.

        Raises:
            TypeError: An argument has a type it can't take; nothing is sent.
            ValueError: An argument has a value it can't take, or a number is off the pair's
                increment; no order is sent.
            UnknownSymbolError: The pair read doesn't know ``symbol``; no order is sent.
            CryptoApiPairUnusableError: The increment the order needs can't be used.
            CryptoApiKeysMissingError: The client holds no keys; nothing is sent.
            CryptoApiOrderSentError: The order's POST went out, then failed.
        """
        return await self._run(_market(self._state, symbol, quantity, side))

    async def order_crypto_api_limit(
        self,
        symbol: str,
        quantity_or_price: Decimal | str | int,
        side: str,
        limit_price: Decimal | str | int,
        *,
        amount_in: str = "quantity",
    ) -> CryptoApiOrder:
        """Place a limit order through the official API, as ``Client``'s does.

        The pair is read, then one POST is sent, once. Every value is sent as given and
        never rounded: a quantity must be a whole multiple of the pair's
        ``asset_increment``, and a dollar amount and ``limit_price`` of its
        ``quote_increment``. After a failure, look for the exception's ``client_order_id``
        in ``get_all_crypto_api_orders()`` before placing the order again.

        Args:
            symbol: The pair's symbol, such as ``"BTC-USD"``.
            quantity_or_price: The quantity, or with ``amount_in="price"`` the dollar amount.
            side: ``"buy"`` or ``"sell"``.
            limit_price: The limit price, greater than zero.
            amount_in: ``"quantity"`` or ``"price"``.

        Returns:
            The order Robinhood placed.

        Raises:
            TypeError: An argument has a type it can't take; nothing is sent.
            ValueError: An argument has a value it can't take, or a number is off the pair's
                increment; no order is sent.
            UnknownSymbolError: The pair read doesn't know ``symbol``; no order is sent.
            CryptoApiPairUnusableError: An increment the order needs can't be used.
            CryptoApiKeysMissingError: The client holds no keys; nothing is sent.
            CryptoApiOrderSentError: The order's POST went out, then failed.
        """
        return await self._run(
            _limit(
                self._state,
                symbol,
                quantity_or_price,
                side,
                limit_price=limit_price,
                amount_in=amount_in,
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
    ) -> CryptoApiOrder:
        """Place a stop-loss order through the official API, as ``Client``'s does.

        The pair is read, then one POST is sent, once. Every value is sent as given and
        never rounded: a quantity must be a whole multiple of the pair's
        ``asset_increment``, and a dollar amount and ``stop_price`` of its
        ``quote_increment``. After a failure, look for the exception's ``client_order_id``
        in ``get_all_crypto_api_orders()`` before placing the order again.

        Args:
            symbol: The pair's symbol, such as ``"BTC-USD"``.
            quantity_or_price: The quantity, or with ``amount_in="price"`` the dollar amount.
            side: ``"buy"`` or ``"sell"``.
            stop_price: The stop price, greater than zero.
            amount_in: ``"quantity"`` or ``"price"``.
            time_in_force: ``"gtc"``, ``"gfd"``, ``"gfw"`` or ``"gfm"``.

        Returns:
            The order Robinhood placed.

        Raises:
            TypeError: An argument has a type it can't take; nothing is sent.
            ValueError: An argument has a value it can't take, or a number is off the pair's
                increment; no order is sent.
            UnknownSymbolError: The pair read doesn't know ``symbol``; no order is sent.
            CryptoApiPairUnusableError: An increment the order needs can't be used.
            CryptoApiKeysMissingError: The client holds no keys; nothing is sent.
            CryptoApiOrderSentError: The order's POST went out, then failed.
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
    ) -> CryptoApiOrder:
        """Place a stop-limit order through the official API, as ``Client``'s does.

        The pair is read, then one POST is sent, once. Every value is sent as given and
        never rounded: a quantity must be a whole multiple of the pair's
        ``asset_increment``, and a dollar amount, ``limit_price`` and ``stop_price`` of its
        ``quote_increment``. After a failure, look for the exception's ``client_order_id``
        in ``get_all_crypto_api_orders()`` before placing the order again.

        Args:
            symbol: The pair's symbol, such as ``"BTC-USD"``.
            quantity_or_price: The quantity, or with ``amount_in="price"`` the dollar amount.
            side: ``"buy"`` or ``"sell"``.
            limit_price: The limit price, greater than zero.
            stop_price: The stop price, greater than zero.
            amount_in: ``"quantity"`` or ``"price"``.
            time_in_force: ``"gtc"``, ``"gfd"``, ``"gfw"`` or ``"gfm"``.

        Returns:
            The order Robinhood placed.

        Raises:
            TypeError: An argument has a type it can't take; nothing is sent.
            ValueError: An argument has a value it can't take, or a number is off the pair's
                increment; no order is sent.
            UnknownSymbolError: The pair read doesn't know ``symbol``; no order is sent.
            CryptoApiPairUnusableError: An increment the order needs can't be used.
            CryptoApiKeysMissingError: The client holds no keys; nothing is sent.
            CryptoApiOrderSentError: The order's POST went out, then failed.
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
            )
        )
