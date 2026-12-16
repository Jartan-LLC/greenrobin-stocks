"""The pure checks of a crypto order: its arguments, then each read it depends on.

Each check is a plain function called as soon as its input is in: :func:`check_order` by
the order methods before any request, then, by the placement routine, :func:`account_id_of`
after the account read, :func:`pair_terms` and :func:`check_on_increment` after the pairs
read, and :func:`quote_price` after a market order's quote read. So a refusal stops every
request after it. None sends a request; the package docstring states what else none does.
"""

from dataclasses import dataclass
from decimal import Decimal
from typing import Final, Literal, TypeAlias

from greenrobin_stocks._crypto.arithmetic import is_multiple, shortest
from greenrobin_stocks._crypto.models import CryptoAccount, CryptoCurrencyPair, CryptoQuote
from greenrobin_stocks._crypto.order_errors import (
    ABSENT_OR_NOT_POSITIVE,
    ACCOUNT_ID,
    ASK_PRICE,
    BID_PRICE,
    NO_ID,
    PAIR_ID,
    PRICE_INCREMENT,
    QUANTITY_INCREMENT,
    TOO_LONG_TO_WRITE,
    NoCryptoAccountError,
    UnusableCryptoDataError,
    UnusableField,
)
from greenrobin_stocks._crypto.reads import ORDER_QUOTE_CODE, parsed_symbol
from greenrobin_stocks._inputs.numeric_input import check_number, plain_decimal
from greenrobin_stocks._orders.choices import check_choice

Side: TypeAlias = Literal["buy", "sell"]
AmountKind: TypeAlias = Literal["quantity", "price"]

SIDES: Final[tuple[Side, ...]] = ("buy", "sell")
AMOUNT_KINDS: Final[tuple[AmountKind, ...]] = ("quantity", "price")
# The only time in force a crypto order takes: the check accepts it and the body sends it.
TIME_IN_FORCE: Final = "gtc"


@dataclass(frozen=True, slots=True)
class OrderSpec:
    """A crypto order's arguments once checked, those of every order kind.

    Attributes:
        symbol: The symbol as the caller gave it, which the errors about the account's, the
            pair's or the quote's data name.
        code: ``symbol`` trimmed and upper-cased: an asset code, or a pair quoted in USD. The
            pair is looked up by it, so the error for an unknown pair names it.
        side: ``"buy"`` or ``"sell"``.
        amount_in: ``"quantity"`` or ``"price"`` (a dollar amount).
        amount: The amount, an exact ``Decimal`` greater than zero.
        amount_name: The amount's argument name, as the caller wrote it.
    """

    symbol: str
    code: str
    side: Side
    amount_in: AmountKind
    amount: Decimal
    amount_name: str


@dataclass(frozen=True, slots=True)
class MarketOrderSpec(OrderSpec):
    """A checked market order: its price comes from the pair's quote."""


@dataclass(frozen=True, slots=True)
class LimitOrderSpec(OrderSpec):
    """A checked limit order.

    Attributes:
        limit_price: The limit price, an exact ``Decimal`` greater than zero.
    """

    limit_price: Decimal


@dataclass(frozen=True, slots=True)
class PairTerms:
    """What an order needs from its pair, each checked present and greater than zero.

    Attributes:
        pair_id: The pair's id.
        price_increment: The step an order's price must be a multiple of.
        quantity_step: The step an order's quantity must be a multiple of.
    """

    pair_id: str
    price_increment: Decimal
    quantity_step: Decimal


def check_order(  # noqa: PLR0913 -- the order's arguments and its method's fixed choices
    symbol: object,
    amount: object,
    side: object,
    *,
    amount_name: str,
    amount_in: object,
    limit_price: object,
    limit_required: bool,
    time_in_force: object,
) -> MarketOrderSpec | LimitOrderSpec:
    """Check an order's arguments before any request, raising for the first one refused.

    Args:
        symbol: The symbol, as the caller gave it.
        amount: The quantity or dollar amount, as given.
        side: The side, as given.
        amount_name: The amount's argument name in the method called.
        amount_in: ``"quantity"`` or ``"price"``, as given or fixed by the method.
        limit_price: The limit price, as given; ``None`` for a market order.
        limit_required: Whether the method requires a limit price, so ``None`` is refused.
        time_in_force: The time in force, as given: ``"gtc"`` in any case, surrounding spaces
            ignored.

    Returns:
        The checked order: a ``LimitOrderSpec`` when a limit price was checked, else a
        ``MarketOrderSpec``.

    Raises:
        TypeError: A number ``check_number`` refuses by type, ``None`` for a required limit
            price included; a ``side``, ``amount_in``, ``symbol`` or ``time_in_force`` that
            isn't a ``str``.
        ValueError: A malformed or non-finite number, a number zero or below, a ``side``
            or ``amount_in`` ``str`` outside its values, a ``symbol`` empty once trimmed or naming
            a pair quoted in another currency than USD, or a ``time_in_force`` other than
            ``"gtc"``.
    """
    checked_amount = check_number(amount, amount_name)
    checked_limit = None
    if limit_required or limit_price is not None:
        checked_limit = check_number(limit_price, "limit_price")
    _check_positive(amount_name, checked_amount)
    if checked_limit is not None:
        _check_positive("limit_price", checked_limit)
    checked_side = check_choice(side, "side", SIDES)
    checked_amount_in = check_choice(amount_in, "amount_in", AMOUNT_KINDS)
    if not isinstance(symbol, str):
        msg = f"symbol must be a str, not {type(symbol).__name__}"
        raise TypeError(msg)
    name = parsed_symbol(symbol)
    if name.quote_code not in {None, ORDER_QUOTE_CODE}:
        msg = (
            f"symbol must be an asset code or a pair quoted in {ORDER_QUOTE_CODE}: crypto orders "
            "are sized in US dollars"
        )
        raise ValueError(msg)
    code = name.text
    if not isinstance(time_in_force, str):
        msg = f"time_in_force must be a str, not {type(time_in_force).__name__}"
        raise TypeError(msg)
    if time_in_force.strip().lower() != TIME_IN_FORCE:
        msg = (
            f"time_in_force must be {TIME_IN_FORCE!r}, the only time in force crypto orders "
            f"accept; got {time_in_force!r}"
        )
        raise ValueError(msg)
    if checked_limit is None:
        return MarketOrderSpec(
            symbol=symbol,
            code=code,
            side=checked_side,
            amount_in=checked_amount_in,
            amount=checked_amount,
            amount_name=amount_name,
        )
    return LimitOrderSpec(
        symbol=symbol,
        code=code,
        side=checked_side,
        amount_in=checked_amount_in,
        amount=checked_amount,
        amount_name=amount_name,
        limit_price=checked_limit,
    )


def _check_positive(name: str, value: Decimal) -> None:
    if value <= 0:
        msg = f"{name} must be greater than zero; got {plain_decimal(value)}"
        raise ValueError(msg)


def account_id_of(account: CryptoAccount | None, symbol: str) -> str:
    """Return the crypto account's id, the one an order is placed in.

    Raises:
        NoCryptoAccountError: The login has no crypto account.
        UnusableCryptoDataError: The account read has no id.
    """
    if account is None:
        raise NoCryptoAccountError
    if account.id is None:
        raise UnusableCryptoDataError(symbol=symbol, crypto_id=None, field=ACCOUNT_ID, reason=NO_ID)
    return account.id


def pair_terms(pair: CryptoCurrencyPair, symbol: str) -> PairTerms:
    """Return the pair's id and increments, checked in that order.

    Every order uses both increments: a price is rounded to, or checked against, the price
    increment, and a quantity computed on, or checked against, the quantity step. So an
    increment too long to write refuses every order, even one whose values sent would fit.

    Raises:
        UnusableCryptoDataError: The id is absent, or an increment is absent, zero or
            negative, or too long to write.
    """
    if pair.id is None:
        raise UnusableCryptoDataError(symbol=symbol, crypto_id=None, field=PAIR_ID, reason=NO_ID)
    price_increment = _usable_value(
        pair.min_order_price_increment, PRICE_INCREMENT, symbol, pair.id
    )
    quantity_step = _usable_value(
        pair.min_order_quantity_increment, QUANTITY_INCREMENT, symbol, pair.id
    )
    return PairTerms(pair.id, price_increment, quantity_step)


def _usable_value(
    value: Decimal | None, field: UnusableField, symbol: str, crypto_id: str
) -> Decimal:
    if value is None or value <= 0:
        reason = ABSENT_OR_NOT_POSITIVE
    elif not _writable(value):
        reason = TOO_LONG_TO_WRITE
    else:
        return value
    raise UnusableCryptoDataError(symbol=symbol, crypto_id=crypto_id, field=field, reason=reason)


def _writable(value: Decimal) -> bool:
    # In its shortest form, the form a message or a computed value is written in.
    try:
        plain_decimal(shortest(value))
    except ValueError:
        return False
    return True


def check_on_increment(value: Decimal, step: Decimal, *, name: str, label: str) -> None:
    """Refuse a caller's value that isn't a whole multiple of the pair's step; never round it.

    Args:
        value: The caller's checked value.
        step: The pair's increment.
        name: The argument's name, as the caller wrote it.
        label: The increment's name in the message: ``"price increment"`` or
            ``"quantity step"``.

    Raises:
        ValueError: ``value`` isn't a whole multiple of ``step``.
    """
    if not is_multiple(value, step):
        msg = (
            f"{name} {plain_decimal(value)} is not a whole multiple of the pair's {label} "
            f"{plain_decimal(shortest(step))}; it is not rounded"
        )
        raise ValueError(msg)


def quote_price(quote: CryptoQuote, *, side: Side, symbol: str, pair_id: str) -> Decimal:
    """Return the quote price a market order uses: the ask for a buy, the bid for a sell.

    Raises:
        UnusableCryptoDataError: That price is absent, zero or negative, or too long to write.
    """
    if side == "buy":
        price, field = quote.ask_price, ASK_PRICE
    else:
        price, field = quote.bid_price, BID_PRICE
    return _usable_value(price, field, symbol, pair_id)
