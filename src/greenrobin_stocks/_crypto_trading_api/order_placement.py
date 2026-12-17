"""Crypto orders through the official Crypto Trading API: placed exactly as asked, sent once.

Every call is signed through ``signed``, and none falls back to the app's private crypto
endpoints or the session's request path. An order is placed on v1 (``PLACEMENT_PATH``), the
placement seen working live; v2's placement takes an ``account_number``.

A placement checks its input in two stages before its POST: first everything that needs no
data, before any request; then, after the pair's read, each quantity and price against the
pair's increment, exactly, never rounding. Each order kind has its spec, holding exactly its
method's arguments, whose ``checked`` runs the first stage; ``place`` takes one spec and runs the
rest. The POST carries the caller's client order id, or a fresh one, and goes out once; every
failure after it carries that id (``order_errors``). Its 2xx answer is read as the order placed
only when it agrees with the body sent on every field both hold (``order_echo``).
"""

import uuid
from dataclasses import dataclass
from decimal import Decimal
from typing import ClassVar, Final, cast

from greenrobin_stocks._core import AsyncCore, ClientState, Routine, SyncCore
from greenrobin_stocks._crypto.arithmetic import is_multiple
from greenrobin_stocks._crypto.errors import UnknownCryptoPairError
from greenrobin_stocks._crypto.order_errors import (
    ABSENT_OR_NOT_POSITIVE,
    ASSET_INCREMENT,
    QUOTE_INCREMENT,
    UnusableCryptoDataError,
    UnusableField,
)
from greenrobin_stocks._crypto_trading_api.checks import joined, positive
from greenrobin_stocks._crypto_trading_api.order_echo import differing_field
from greenrobin_stocks._crypto_trading_api.order_errors import (
    SENT_KINDS,
    IncrementField,
    sent_error,
)
from greenrobin_stocks._crypto_trading_api.order_models import CryptoApiOrder
from greenrobin_stocks._crypto_trading_api.order_vocabulary import (
    PLACEMENT_PATH,
    SIDES,
    TIMES_IN_FORCE,
)
from greenrobin_stocks._crypto_trading_api.read_models import CryptoApiTradingPair
from greenrobin_stocks._crypto_trading_api.reads import trading_pairs_for_normalized_symbols
from greenrobin_stocks._crypto_trading_api.routes import OFFICIAL_HOST
from greenrobin_stocks._crypto_trading_api.signed import signed_exchange
from greenrobin_stocks._inputs.numeric_input import plain_decimal
from greenrobin_stocks._market_data import UnknownSymbol, normalize_symbol
from greenrobin_stocks._models.base import UnreadableFieldError, build
from greenrobin_stocks._orders.choices import check_choice
from greenrobin_stocks._request import JSONValue, RequestRefusedError
from greenrobin_stocks._request.entries import Answer, reply_record, unreadable_reply

AMOUNT_FORMS = ("quantity", "price")
_BAD_REQUEST = 400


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
    # Not ``check_choice`` on ``checked``: its message would quote the trimmed value, not the caller's.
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


# The name an UnusableCryptoDataError gives each increment: the official pair's model and field.
_UNUSABLE_FIELDS: Final[dict[IncrementField, UnusableField]] = {
    "asset_increment": ASSET_INCREMENT,
    "quote_increment": QUOTE_INCREMENT,
}


def _check_increment(  # noqa: PLR0913 -- the symbol twice: as given, for the error, and as sent
    symbol: str,
    name: str,
    value: Decimal,
    increment: Decimal | None,
    field: IncrementField,
    *,
    given: object,
) -> None:
    """Refuse ``value`` unless it is a whole multiple of ``increment``, the pair's ``field``.

    Args:
        symbol: The caller's symbol trimmed and upper-cased, which the ``ValueError`` names.
        name: The argument's name.
        value: The argument's checked value.
        increment: The pair's ``field``, as read.
        field: The pair's increment checked against.
        given: The caller's ``symbol`` as given, which the ``UnusableCryptoDataError`` names.

    Raises:
        UnusableCryptoDataError: ``increment`` is absent, zero or negative.
        ValueError: ``value`` isn't a whole multiple of it.
    """
    if increment is None or increment <= 0:
        # normalize_symbol has refused anything but a str, so str(given) is the caller's text.
        raise UnusableCryptoDataError(
            symbol=str(given),
            crypto_id=None,
            field=_UNUSABLE_FIELDS[field],
            reason=ABSENT_OR_NOT_POSITIVE,
        )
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
            raise UnknownCryptoPairError(symbol=str(symbol), noun="symbol")
        return pair
    # Raised once the handler has exited, so it chains the refusal alone.
    raise UnknownCryptoPairError(symbol=str(symbol), noun="symbol") from refused


def _placed_order(answer: Answer, sent: dict[str, JSONValue]) -> CryptoApiOrder:
    """Read the POST's 2xx answer as the order placed, the one ``sent``.

    The one place that decides what a success answer that isn't the order sent raises;
    ``_send`` maps it to the subclass that says the order may have been placed.

    It reads it with ``reply_record``, with no outcome: the subclass adds it. The order read is
    then compared with ``sent`` by ``differing_field``, on every field both hold.

    Raises:
        UnexpectedResponseError: The answer has no body, can't be read as an order (chained
            from the ``UnreadableFieldError``), reads as one with no ``id``, as ``{}`` or a
            gateway's ``{"detail": ...}`` does, or names on a field ``sent`` holds a value
            other than the one sent, its message naming the field's path and neither value;
            ``status`` and ``body`` hold it.
    """
    url = OFFICIAL_HOST + PLACEMENT_PATH
    # An id the cancels refuse (``is_order_id``) is still accepted here: the order was
    # placed, so its record is returned rather than raised as one that may have been placed.
    order = reply_record(
        answer,
        lambda value: build(CryptoApiOrder, value),
        lambda order: order.id,
        url=url,
        record="an order",
        outcome=None,
    )
    path = differing_field(order, sent)
    if path is not None:
        raise unreadable_reply(
            answer,
            url=url,
            record="an order",
            reason=f"its {path} isn't the one sent",
            outcome=None,
        )
    return order


def _send(
    state: ClientState, body: dict[str, JSONValue], client_order_id: str
) -> Routine[CryptoApiOrder]:
    """Send the order's POST once and read its answer, mapping failures to carry the id.

    Raises:
        CryptoApiOrderSentError: The POST or reading its answer failed, or the answer is no
            order, or not the order ``body`` sent, as the subclass of the kind raised.
    """
    try:
        answer = yield from signed_exchange(state, "POST", PLACEMENT_PATH, json=body)
        return _placed_order(answer, body)
    except SENT_KINDS as error:
        sent = sent_error(error, client_order_id)
        read_error = error.__cause__ if isinstance(error.__cause__, UnreadableFieldError) else None
    # Raised once the handler has exited, so the mapped error doesn't chain the kind it
    # copies, only the read error of an answer that can't be read as an order.
    raise sent from read_error


@dataclass(frozen=True, slots=True, kw_only=True)
class CheckedOrder:
    """One order's arguments as its kind's checks return them, before the pair's read.

    ``limit_price``, ``stop_price`` and ``time_in_force`` are ``None`` for a kind that takes
    none; ``by_quantity`` says whether ``amount`` is an asset quantity or a dollar amount.
    """

    order_type: str
    symbol: str
    amount_name: str
    amount: Decimal
    by_quantity: bool
    side: str
    client_order_id: str
    limit_price: Decimal | None = None
    stop_price: Decimal | None = None
    time_in_force: str | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class MarketSpec:
    """A market order as ``order_crypto_api_market`` takes it: a quantity, no time in force."""

    ORDER_TYPE: ClassVar[str] = "market"

    symbol: object
    quantity: object
    side: object
    client_order_id: object

    def checked(self) -> CheckedOrder:
        """Return the order checked in the method's argument order, before any request.

        Raises:
            TypeError: An argument's type is refused, as the method's Raises say.
            ValueError: An argument's value is refused, as the method's Raises say.
        """
        symbol = normalize_symbol(self.symbol)
        quantity = positive(self.quantity, "quantity")
        side = check_choice(self.side, "side", SIDES)
        return CheckedOrder(
            order_type=self.ORDER_TYPE,
            symbol=symbol,
            amount_name="quantity",
            amount=quantity,
            by_quantity=True,
            side=side,
            client_order_id=_checked_client_order_id(self.client_order_id),
        )


@dataclass(frozen=True, slots=True, kw_only=True)
class LimitSpec:
    """A limit order as ``order_crypto_api_limit`` takes it: a limit price, no time in force."""

    # No time in force: Robinhood's published v1 schema (``AddOrder``, on
    # https://docs.robinhood.com/crypto/trading/) gives ``limit_order_config`` none.
    ORDER_TYPE: ClassVar[str] = "limit"

    symbol: object
    quantity_or_price: object
    side: object
    limit_price: object
    amount_in: object
    client_order_id: object

    def checked(self) -> CheckedOrder:
        """Return the order checked in the method's argument order, before any request.

        Raises:
            TypeError: An argument's type is refused, as the method's Raises say.
            ValueError: An argument's value is refused, as the method's Raises say.
        """
        symbol = normalize_symbol(self.symbol)
        amount = positive(self.quantity_or_price, "quantity_or_price")
        side = check_choice(self.side, "side", SIDES)
        limit_price = positive(self.limit_price, "limit_price")
        amount_in = check_choice(self.amount_in, "amount_in", AMOUNT_FORMS)
        return CheckedOrder(
            order_type=self.ORDER_TYPE,
            symbol=symbol,
            amount_name="quantity_or_price",
            amount=amount,
            by_quantity=amount_in == "quantity",
            side=side,
            client_order_id=_checked_client_order_id(self.client_order_id),
            limit_price=limit_price,
        )


@dataclass(frozen=True, slots=True, kw_only=True)
class StopLossSpec:
    """A stop-loss order as ``order_crypto_api_stop_loss`` takes it: a stop price."""

    ORDER_TYPE: ClassVar[str] = "stop_loss"

    symbol: object
    quantity_or_price: object
    side: object
    stop_price: object
    amount_in: object
    time_in_force: object
    client_order_id: object

    def checked(self) -> CheckedOrder:
        """Return the order checked in the method's argument order, before any request.

        Raises:
            TypeError: An argument's type is refused, as the method's Raises say.
            ValueError: An argument's value is refused, as the method's Raises say.
        """
        symbol = normalize_symbol(self.symbol)
        amount = positive(self.quantity_or_price, "quantity_or_price")
        side = check_choice(self.side, "side", SIDES)
        stop_price = positive(self.stop_price, "stop_price")
        amount_in = check_choice(self.amount_in, "amount_in", AMOUNT_FORMS)
        time_in_force = _checked_time_in_force(self.time_in_force)
        return CheckedOrder(
            order_type=self.ORDER_TYPE,
            symbol=symbol,
            amount_name="quantity_or_price",
            amount=amount,
            by_quantity=amount_in == "quantity",
            side=side,
            client_order_id=_checked_client_order_id(self.client_order_id),
            stop_price=stop_price,
            time_in_force=time_in_force,
        )


@dataclass(frozen=True, slots=True, kw_only=True)
class StopLimitSpec:
    """A stop-limit order as ``order_crypto_api_stop_limit`` takes it: a limit and a stop price."""

    ORDER_TYPE: ClassVar[str] = "stop_limit"

    symbol: object
    quantity_or_price: object
    side: object
    limit_price: object
    stop_price: object
    amount_in: object
    time_in_force: object
    client_order_id: object

    def checked(self) -> CheckedOrder:
        """Return the order checked in the method's argument order, before any request.

        Raises:
            TypeError: An argument's type is refused, as the method's Raises say.
            ValueError: An argument's value is refused, as the method's Raises say.
        """
        symbol = normalize_symbol(self.symbol)
        amount = positive(self.quantity_or_price, "quantity_or_price")
        side = check_choice(self.side, "side", SIDES)
        limit_price = positive(self.limit_price, "limit_price")
        stop_price = positive(self.stop_price, "stop_price")
        amount_in = check_choice(self.amount_in, "amount_in", AMOUNT_FORMS)
        time_in_force = _checked_time_in_force(self.time_in_force)
        return CheckedOrder(
            order_type=self.ORDER_TYPE,
            symbol=symbol,
            amount_name="quantity_or_price",
            amount=amount,
            by_quantity=amount_in == "quantity",
            side=side,
            client_order_id=_checked_client_order_id(self.client_order_id),
            limit_price=limit_price,
            stop_price=stop_price,
            time_in_force=time_in_force,
        )


OrderSpec = MarketSpec | LimitSpec | StopLossSpec | StopLimitSpec
"""One official-API order, as the method placing its kind takes it."""


def place(state: ClientState, spec: OrderSpec) -> Routine[CryptoApiOrder]:
    """Check, then place, the official-API order ``spec`` holds.

    The spec's own checks run first, before any request; then, after the pair's read, the
    amount (when it is a quantity) and each price the kind takes against the pair's increment.
    """
    order = spec.checked()
    pair = yield from _read_pair(state, order.symbol, spec.symbol)
    # Robinhood's docs name ``quote_increment`` the price increment and give a dollar amount
    # no increment, so Robinhood, not this check, takes or refuses one.
    if order.by_quantity:
        _check_increment(
            order.symbol,
            order.amount_name,
            order.amount,
            pair.asset_increment,
            "asset_increment",
            given=spec.symbol,
        )
    config: dict[str, JSONValue] = {
        "asset_quantity" if order.by_quantity else "quote_amount": plain_decimal(order.amount)
    }
    if order.limit_price is not None:
        _check_increment(
            order.symbol,
            "limit_price",
            order.limit_price,
            pair.quote_increment,
            "quote_increment",
            given=spec.symbol,
        )
        config["limit_price"] = plain_decimal(order.limit_price)
    if order.stop_price is not None:
        _check_increment(
            order.symbol,
            "stop_price",
            order.stop_price,
            pair.quote_increment,
            "quote_increment",
            given=spec.symbol,
        )
        config["stop_price"] = plain_decimal(order.stop_price)
    if order.time_in_force is not None:
        config["time_in_force"] = order.time_in_force
    body: dict[str, JSONValue] = {
        "symbol": order.symbol,
        "client_order_id": order.client_order_id,
        "side": order.side,
        "type": order.order_type,
        f"{order.order_type}_order_config": config,
    }
    return (yield from _send(state, body, order.client_order_id))


class SyncMethods(SyncCore):
    """The official Crypto Trading API order placements on ``Client``."""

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
            The order Robinhood placed, as its reply reads, which agrees with every value
            sent that the reply holds.

        Raises:
            TypeError: ``symbol`` or ``side`` isn't a ``str``, ``quantity`` is a ``bool``, a
                ``float`` or another type, or ``client_order_id`` is neither a ``str`` nor
                ``None``; nothing is sent.
            ValueError: ``symbol`` or ``client_order_id`` is empty after trimming, ``symbol`` holds
                a comma, ``client_order_id`` isn't a UUID in lower case with hyphens, ``quantity``
                isn't a finite decimal number greater than zero with at most 100 digits on either
                side of the decimal point, or ``side`` is neither ``"buy"`` nor ``"sell"``, and
                nothing is sent; or ``quantity`` isn't a whole multiple of the pair's
                ``asset_increment``, and only the pair was read.
            UnknownCryptoPairError: The pair read doesn't know ``symbol``; no order is sent.
            UnreadableFieldError: The pair read holds a value its model can't read; no order
                is sent.
            UnusableCryptoDataError: The pair's ``asset_increment`` is absent, zero or
                negative; no order is sent. Its ``symbol`` is as given, its ``crypto_id``
                ``None`` and its ``field`` ``"CryptoApiTradingPair.asset_increment"``.
            CryptoApiKeysMissingError: The client holds no keys; nothing is sent.
            CryptoApiKeysRefusedError: Robinhood refused the keys on the pair read (401).
            RequestFailedError: The pair read failed; no order is sent.
            CryptoApiOrderSentError: The order's POST was sent or tried, then failed; it is also
                that failure's kind, and carries the ``client_order_id`` sent. A success
                answer that isn't a readable order, or that names on a field the request
                sent a value other than the one sent (an id or a word in another letter
                case, or a number with other trailing zeros, is the same value), raises
                ``CryptoApiOrderUnexpectedResponseError``, with ``status`` and ``body``.
                Unless the connection failed before the POST went out, the order may have
                been placed: before placing it again, look for ``client_order_id`` in
                ``get_all_crypto_api_orders(symbol=...)``.
        """
        return self._run(
            place(
                self._state,
                MarketSpec(
                    symbol=symbol, quantity=quantity, side=side, client_order_id=client_order_id
                ),
            )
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
            The order Robinhood placed, as its reply reads, which agrees with every value
            sent that the reply holds.

        Raises:
            TypeError: An argument has a type it can't take; nothing is sent.
            ValueError: ``symbol`` or ``client_order_id`` is empty after trimming, ``symbol`` holds
                a comma, ``client_order_id`` isn't a UUID in lower case with hyphens, a number isn't
                a finite decimal number greater than zero with at most 100 digits on either side of
                the decimal point, or ``side`` or ``amount_in`` isn't one of its values, and nothing
                is sent; or a number isn't a whole multiple of the pair's increment for it, and only
                the pair was read.
            UnknownCryptoPairError: The pair read doesn't know ``symbol``; no order is sent.
            UnreadableFieldError: The pair read holds a value its model can't read; no order
                is sent.
            UnusableCryptoDataError: An increment the order needs is absent, zero or
                negative; no order is sent. Its ``symbol`` is as given, its ``crypto_id``
                ``None`` and its ``field`` ``"CryptoApiTradingPair.asset_increment"`` or
                ``"CryptoApiTradingPair.quote_increment"``.
            CryptoApiKeysMissingError: The client holds no keys; nothing is sent.
            CryptoApiKeysRefusedError: Robinhood refused the keys on the pair read (401).
            RequestFailedError: The pair read failed; no order is sent.
            CryptoApiOrderSentError: The order's POST was sent or tried, then failed; it is also
                that failure's kind, and carries the ``client_order_id`` sent. A success
                answer that isn't a readable order, or that names on a field the request
                sent a value other than the one sent (an id or a word in another letter
                case, or a number with other trailing zeros, is the same value), raises
                ``CryptoApiOrderUnexpectedResponseError``, with ``status`` and ``body``.
                Unless the connection failed before the POST went out, the order may have
                been placed: before placing it again, look for ``client_order_id`` in
                ``get_all_crypto_api_orders(symbol=...)``.
        """
        return self._run(
            place(
                self._state,
                LimitSpec(
                    symbol=symbol,
                    quantity_or_price=quantity_or_price,
                    side=side,
                    limit_price=limit_price,
                    amount_in=amount_in,
                    client_order_id=client_order_id,
                ),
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
            The order Robinhood placed, as its reply reads, which agrees with every value
            sent that the reply holds.

        Raises:
            TypeError: An argument has a type it can't take; nothing is sent.
            ValueError: ``symbol`` or ``client_order_id`` is empty after trimming, ``symbol`` holds
                a comma, ``client_order_id`` isn't a UUID in lower case with hyphens, a number isn't
                a finite decimal number greater than zero with at most 100 digits on either side of
                the decimal point, or ``side``, ``amount_in`` or ``time_in_force`` isn't one of its
                values, and nothing is sent; or a number isn't a whole multiple of the pair's
                increment for it, and only the pair was read.
            UnknownCryptoPairError: The pair read doesn't know ``symbol``; no order is sent.
            UnreadableFieldError: The pair read holds a value its model can't read; no order
                is sent.
            UnusableCryptoDataError: An increment the order needs is absent, zero or
                negative; no order is sent. Its ``symbol`` is as given, its ``crypto_id``
                ``None`` and its ``field`` ``"CryptoApiTradingPair.asset_increment"`` or
                ``"CryptoApiTradingPair.quote_increment"``.
            CryptoApiKeysMissingError: The client holds no keys; nothing is sent.
            CryptoApiKeysRefusedError: Robinhood refused the keys on the pair read (401).
            RequestFailedError: The pair read failed; no order is sent.
            CryptoApiOrderSentError: The order's POST was sent or tried, then failed; it is also
                that failure's kind, and carries the ``client_order_id`` sent. A success
                answer that isn't a readable order, or that names on a field the request
                sent a value other than the one sent (an id or a word in another letter
                case, or a number with other trailing zeros, is the same value), raises
                ``CryptoApiOrderUnexpectedResponseError``, with ``status`` and ``body``.
                Unless the connection failed before the POST went out, the order may have
                been placed: before placing it again, look for ``client_order_id`` in
                ``get_all_crypto_api_orders(symbol=...)``.
        """
        return self._run(
            place(
                self._state,
                StopLossSpec(
                    symbol=symbol,
                    quantity_or_price=quantity_or_price,
                    side=side,
                    stop_price=stop_price,
                    amount_in=amount_in,
                    time_in_force=time_in_force,
                    client_order_id=client_order_id,
                ),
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
            The order Robinhood placed, as its reply reads, which agrees with every value
            sent that the reply holds.

        Raises:
            TypeError: An argument has a type it can't take; nothing is sent.
            ValueError: ``symbol`` or ``client_order_id`` is empty after trimming, ``symbol`` holds
                a comma, ``client_order_id`` isn't a UUID in lower case with hyphens, a number isn't
                a finite decimal number greater than zero with at most 100 digits on either side of
                the decimal point, or ``side``, ``amount_in`` or ``time_in_force`` isn't one of its
                values, and nothing is sent; or a number isn't a whole multiple of the pair's
                increment for it, and only the pair was read.
            UnknownCryptoPairError: The pair read doesn't know ``symbol``; no order is sent.
            UnreadableFieldError: The pair read holds a value its model can't read; no order
                is sent.
            UnusableCryptoDataError: An increment the order needs is absent, zero or
                negative; no order is sent. Its ``symbol`` is as given, its ``crypto_id``
                ``None`` and its ``field`` ``"CryptoApiTradingPair.asset_increment"`` or
                ``"CryptoApiTradingPair.quote_increment"``.
            CryptoApiKeysMissingError: The client holds no keys; nothing is sent.
            CryptoApiKeysRefusedError: Robinhood refused the keys on the pair read (401).
            RequestFailedError: The pair read failed; no order is sent.
            CryptoApiOrderSentError: The order's POST was sent or tried, then failed; it is also
                that failure's kind, and carries the ``client_order_id`` sent. A success
                answer that isn't a readable order, or that names on a field the request
                sent a value other than the one sent (an id or a word in another letter
                case, or a number with other trailing zeros, is the same value), raises
                ``CryptoApiOrderUnexpectedResponseError``, with ``status`` and ``body``.
                Unless the connection failed before the POST went out, the order may have
                been placed: before placing it again, look for ``client_order_id`` in
                ``get_all_crypto_api_orders(symbol=...)``.
        """
        return self._run(
            place(
                self._state,
                StopLimitSpec(
                    symbol=symbol,
                    quantity_or_price=quantity_or_price,
                    side=side,
                    limit_price=limit_price,
                    stop_price=stop_price,
                    amount_in=amount_in,
                    time_in_force=time_in_force,
                    client_order_id=client_order_id,
                ),
            )
        )


class AsyncMethods(AsyncCore):
    """The official Crypto Trading API order placements on ``AsyncClient``, as coroutines."""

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
            The order Robinhood placed, as its reply reads, which agrees with every value
            sent that the reply holds.

        Raises:
            TypeError: ``symbol`` or ``side`` isn't a ``str``, ``quantity`` is a ``bool``, a
                ``float`` or another type, or ``client_order_id`` is neither a ``str`` nor
                ``None``; nothing is sent.
            ValueError: ``symbol`` or ``client_order_id`` is empty after trimming, ``symbol`` holds
                a comma, ``client_order_id`` isn't a UUID in lower case with hyphens, ``quantity``
                isn't a finite decimal number greater than zero with at most 100 digits on either
                side of the decimal point, or ``side`` is neither ``"buy"`` nor ``"sell"``, and
                nothing is sent; or ``quantity`` isn't a whole multiple of the pair's
                ``asset_increment``, and only the pair was read.
            UnknownCryptoPairError: The pair read doesn't know ``symbol``; no order is sent.
            UnreadableFieldError: The pair read holds a value its model can't read; no order
                is sent.
            UnusableCryptoDataError: The pair's ``asset_increment`` is absent, zero or
                negative; no order is sent. Its ``symbol`` is as given, its ``crypto_id``
                ``None`` and its ``field`` ``"CryptoApiTradingPair.asset_increment"``.
            CryptoApiKeysMissingError: The client holds no keys; nothing is sent.
            CryptoApiKeysRefusedError: Robinhood refused the keys on the pair read (401).
            RequestFailedError: The pair read failed; no order is sent.
            CryptoApiOrderSentError: The order's POST was sent or tried, then failed; it is also
                that failure's kind, and carries the ``client_order_id`` sent. A success
                answer that isn't a readable order, or that names on a field the request
                sent a value other than the one sent (an id or a word in another letter
                case, or a number with other trailing zeros, is the same value), raises
                ``CryptoApiOrderUnexpectedResponseError``, with ``status`` and ``body``.
                Unless the connection failed before the POST went out, the order may have
                been placed: before placing it again, look for ``client_order_id`` in
                ``get_all_crypto_api_orders(symbol=...)``.
        """
        return await self._run(
            place(
                self._state,
                MarketSpec(
                    symbol=symbol, quantity=quantity, side=side, client_order_id=client_order_id
                ),
            )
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
            The order Robinhood placed, as its reply reads, which agrees with every value
            sent that the reply holds.

        Raises:
            TypeError: An argument has a type it can't take; nothing is sent.
            ValueError: ``symbol`` or ``client_order_id`` is empty after trimming, ``symbol`` holds
                a comma, ``client_order_id`` isn't a UUID in lower case with hyphens, a number isn't
                a finite decimal number greater than zero with at most 100 digits on either side of
                the decimal point, or ``side`` or ``amount_in`` isn't one of its values, and nothing
                is sent; or a number isn't a whole multiple of the pair's increment for it, and only
                the pair was read.
            UnknownCryptoPairError: The pair read doesn't know ``symbol``; no order is sent.
            UnreadableFieldError: The pair read holds a value its model can't read; no order
                is sent.
            UnusableCryptoDataError: An increment the order needs is absent, zero or
                negative; no order is sent. Its ``symbol`` is as given, its ``crypto_id``
                ``None`` and its ``field`` ``"CryptoApiTradingPair.asset_increment"`` or
                ``"CryptoApiTradingPair.quote_increment"``.
            CryptoApiKeysMissingError: The client holds no keys; nothing is sent.
            CryptoApiKeysRefusedError: Robinhood refused the keys on the pair read (401).
            RequestFailedError: The pair read failed; no order is sent.
            CryptoApiOrderSentError: The order's POST was sent or tried, then failed; it is also
                that failure's kind, and carries the ``client_order_id`` sent. A success
                answer that isn't a readable order, or that names on a field the request
                sent a value other than the one sent (an id or a word in another letter
                case, or a number with other trailing zeros, is the same value), raises
                ``CryptoApiOrderUnexpectedResponseError``, with ``status`` and ``body``.
                Unless the connection failed before the POST went out, the order may have
                been placed: before placing it again, look for ``client_order_id`` in
                ``get_all_crypto_api_orders(symbol=...)``.
        """
        return await self._run(
            place(
                self._state,
                LimitSpec(
                    symbol=symbol,
                    quantity_or_price=quantity_or_price,
                    side=side,
                    limit_price=limit_price,
                    amount_in=amount_in,
                    client_order_id=client_order_id,
                ),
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
            The order Robinhood placed, as its reply reads, which agrees with every value
            sent that the reply holds.

        Raises:
            TypeError: An argument has a type it can't take; nothing is sent.
            ValueError: ``symbol`` or ``client_order_id`` is empty after trimming, ``symbol`` holds
                a comma, ``client_order_id`` isn't a UUID in lower case with hyphens, a number isn't
                a finite decimal number greater than zero with at most 100 digits on either side of
                the decimal point, or ``side``, ``amount_in`` or ``time_in_force`` isn't one of its
                values, and nothing is sent; or a number isn't a whole multiple of the pair's
                increment for it, and only the pair was read.
            UnknownCryptoPairError: The pair read doesn't know ``symbol``; no order is sent.
            UnreadableFieldError: The pair read holds a value its model can't read; no order
                is sent.
            UnusableCryptoDataError: An increment the order needs is absent, zero or
                negative; no order is sent. Its ``symbol`` is as given, its ``crypto_id``
                ``None`` and its ``field`` ``"CryptoApiTradingPair.asset_increment"`` or
                ``"CryptoApiTradingPair.quote_increment"``.
            CryptoApiKeysMissingError: The client holds no keys; nothing is sent.
            CryptoApiKeysRefusedError: Robinhood refused the keys on the pair read (401).
            RequestFailedError: The pair read failed; no order is sent.
            CryptoApiOrderSentError: The order's POST was sent or tried, then failed; it is also
                that failure's kind, and carries the ``client_order_id`` sent. A success
                answer that isn't a readable order, or that names on a field the request
                sent a value other than the one sent (an id or a word in another letter
                case, or a number with other trailing zeros, is the same value), raises
                ``CryptoApiOrderUnexpectedResponseError``, with ``status`` and ``body``.
                Unless the connection failed before the POST went out, the order may have
                been placed: before placing it again, look for ``client_order_id`` in
                ``get_all_crypto_api_orders(symbol=...)``.
        """
        return await self._run(
            place(
                self._state,
                StopLossSpec(
                    symbol=symbol,
                    quantity_or_price=quantity_or_price,
                    side=side,
                    stop_price=stop_price,
                    amount_in=amount_in,
                    time_in_force=time_in_force,
                    client_order_id=client_order_id,
                ),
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
            The order Robinhood placed, as its reply reads, which agrees with every value
            sent that the reply holds.

        Raises:
            TypeError: An argument has a type it can't take; nothing is sent.
            ValueError: ``symbol`` or ``client_order_id`` is empty after trimming, ``symbol`` holds
                a comma, ``client_order_id`` isn't a UUID in lower case with hyphens, a number isn't
                a finite decimal number greater than zero with at most 100 digits on either side of
                the decimal point, or ``side``, ``amount_in`` or ``time_in_force`` isn't one of its
                values, and nothing is sent; or a number isn't a whole multiple of the pair's
                increment for it, and only the pair was read.
            UnknownCryptoPairError: The pair read doesn't know ``symbol``; no order is sent.
            UnreadableFieldError: The pair read holds a value its model can't read; no order
                is sent.
            UnusableCryptoDataError: An increment the order needs is absent, zero or
                negative; no order is sent. Its ``symbol`` is as given, its ``crypto_id``
                ``None`` and its ``field`` ``"CryptoApiTradingPair.asset_increment"`` or
                ``"CryptoApiTradingPair.quote_increment"``.
            CryptoApiKeysMissingError: The client holds no keys; nothing is sent.
            CryptoApiKeysRefusedError: Robinhood refused the keys on the pair read (401).
            RequestFailedError: The pair read failed; no order is sent.
            CryptoApiOrderSentError: The order's POST was sent or tried, then failed; it is also
                that failure's kind, and carries the ``client_order_id`` sent. A success
                answer that isn't a readable order, or that names on a field the request
                sent a value other than the one sent (an id or a word in another letter
                case, or a number with other trailing zeros, is the same value), raises
                ``CryptoApiOrderUnexpectedResponseError``, with ``status`` and ``body``.
                Unless the connection failed before the POST went out, the order may have
                been placed: before placing it again, look for ``client_order_id`` in
                ``get_all_crypto_api_orders(symbol=...)``.
        """
        return await self._run(
            place(
                self._state,
                StopLimitSpec(
                    symbol=symbol,
                    quantity_or_price=quantity_or_price,
                    side=side,
                    limit_price=limit_price,
                    stop_price=stop_price,
                    amount_in=amount_in,
                    time_in_force=time_in_force,
                    client_order_id=client_order_id,
                ),
            )
        )
