"""The pure checks of a crypto order: its arguments, then each read it depends on.

Each check is a plain function the placement routine calls as soon as its input is in:
:func:`check_order` before any request, :func:`account_id_of` after the account read,
:func:`pair_terms` and :func:`check_on_increment` after the pairs read, and
:func:`quote_price` after a market order's quote read. So a refusal stops every request
after it. None sends, logs or remembers anything.
"""

from dataclasses import dataclass
from decimal import Decimal
from typing import Final, Literal, TypeAlias

from greenrobin_stocks._crypto.arithmetic import is_multiple, shortest
from greenrobin_stocks._crypto.models import CryptoAccount, CryptoQuote, CurrencyPair
from greenrobin_stocks._crypto.order_errors import (
    ABSENT_OR_NOT_POSITIVE,
    NO_ID,
    TOO_LONG_TO_WRITE,
    NoCryptoAccountError,
    UnusableCryptoDataError,
)
from greenrobin_stocks._crypto.reads import checked_symbol
from greenrobin_stocks._models.numeric_input import check_number, plain_decimal

Side: TypeAlias = Literal["buy", "sell"]
AmountKind: TypeAlias = Literal["quantity", "price"]

SIDES: Final[tuple[Side, ...]] = ("buy", "sell")
AMOUNT_KINDS: Final[tuple[AmountKind, ...]] = ("quantity", "price")


@dataclass(frozen=True, slots=True)
class CheckedOrder:
    """A crypto order's arguments once checked.

    Attributes:
        symbol: The symbol as the caller gave it; the pair read normalizes it.
        side: ``"buy"`` or ``"sell"``.
        amount_in: ``"quantity"`` or ``"price"`` (a dollar amount).
        amount: The amount, an exact ``Decimal`` greater than zero.
        amount_name: The amount's argument name, as the caller wrote it.
        limit_price: The limit price, an exact ``Decimal`` greater than zero, or ``None``
            for a market order.
        time_in_force: The time in force, sent as given; never ``"gtc"``, in any case and
            surrounding spaces ignored, on a market order.
    """

    symbol: str
    side: Side
    amount_in: AmountKind
    amount: Decimal
    amount_name: str
    limit_price: Decimal | None
    time_in_force: str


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
) -> CheckedOrder:
    """Check an order's arguments, before any request, in the order the refusals name.

    ``check_number`` on the amount, then on the limit price when one is given or required;
    each number greater than zero; ``side``; ``amount_in``; ``symbol``; ``time_in_force``, then
    a market order's ``time_in_force``.

    Args:
        symbol: The symbol, as the caller gave it.
        amount: The quantity or dollar amount, as given.
        side: The side, as given.
        amount_name: The amount's argument name in the method called.
        amount_in: ``"quantity"`` or ``"price"``, as given or fixed by the method.
        limit_price: The limit price, as given; ``None`` for a market order.
        limit_required: Whether the method requires a limit price, so ``None`` is refused.
        time_in_force: The time in force, as given.

    Returns:
        The checked order.

    Raises:
        TypeError: A number ``check_number`` refuses by type, ``None`` for a required limit
            price included; a ``symbol`` or ``time_in_force`` that isn't a ``str``.
        ValueError: A malformed or non-finite number, a number zero or below, a ``side``
            or ``amount_in`` outside its values, a ``symbol`` or ``time_in_force`` empty once
            trimmed, or a market order's ``time_in_force`` ``"gtc"`` in any case, surrounding
            spaces ignored.
    """
    checked_amount = check_number(amount, amount_name)
    checked_limit = None
    if limit_required or limit_price is not None:
        checked_limit = check_number(limit_price, "limit_price")
    _check_positive(amount_name, checked_amount)
    if checked_limit is not None:
        _check_positive("limit_price", checked_limit)
    if side not in SIDES:
        msg = f"side must be 'buy' or 'sell'; got {side!r}"
        raise ValueError(msg)
    if amount_in not in AMOUNT_KINDS:
        msg = f"amount_in must be 'quantity' or 'price'; got {amount_in!r}"
        raise ValueError(msg)
    checked_symbol(symbol)
    if not isinstance(time_in_force, str):
        msg = f"time_in_force must be a str, not {type(time_in_force).__name__}"
        raise TypeError(msg)
    if not time_in_force.strip():
        msg = f"time_in_force must name a time in force, got {time_in_force!r}"
        raise ValueError(msg)
    if checked_limit is None and time_in_force.strip().casefold() == "gtc":
        msg = (
            f"time_in_force {time_in_force!r} is refused for a market order, which isn't meant "
            'to rest: pass time_in_force="gfd"'
        )
        raise ValueError(msg)
    return CheckedOrder(
        # checked_symbol refused anything but a str.
        symbol=str(symbol),
        side=side,
        amount_in=amount_in,
        amount=checked_amount,
        amount_name=amount_name,
        limit_price=checked_limit,
        time_in_force=time_in_force,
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
        raise UnusableCryptoDataError(
            symbol=symbol, pair_id=None, field="CryptoAccount.id", reason=NO_ID
        )
    return account.id


def pair_terms(pair: CurrencyPair, symbol: str) -> PairTerms:
    """Return the pair's id and increments, checked in that order.

    Every order uses both increments: a price is rounded to, or checked against, the price
    increment, and a quantity computed on, or checked against, the quantity step. So an
    increment too long to write refuses every order, even one whose values sent would fit.

    Raises:
        UnusableCryptoDataError: The id is absent, or an increment is absent, zero or
            negative, or too long to write.
    """
    if pair.id is None:
        raise UnusableCryptoDataError(
            symbol=symbol, pair_id=None, field="CurrencyPair.id", reason=NO_ID
        )
    price_increment = _usable_increment(
        pair.min_order_price_increment, "min_order_price_increment", symbol, pair.id
    )
    quantity_step = _usable_increment(
        pair.min_order_quantity_increment, "min_order_quantity_increment", symbol, pair.id
    )
    return PairTerms(pair.id, price_increment, quantity_step)


def _usable_increment(value: Decimal | None, field: str, symbol: str, pair_id: str) -> Decimal:
    if value is None or value <= 0:
        reason = ABSENT_OR_NOT_POSITIVE
    elif not _writable(value):
        reason = TOO_LONG_TO_WRITE
    else:
        return value
    raise UnusableCryptoDataError(
        symbol=symbol, pair_id=pair_id, field=f"CurrencyPair.{field}", reason=reason
    )


def _writable(increment: Decimal) -> bool:
    # In its shortest form, the form a message or a computed value is written in.
    try:
        plain_decimal(shortest(increment))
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
        UnusableCryptoDataError: That price is absent, zero or negative.
    """
    if side == "buy":
        price, field = quote.ask_price, "CryptoQuote.ask_price"
    else:
        price, field = quote.bid_price, "CryptoQuote.bid_price"
    if price is None or price <= 0:
        raise UnusableCryptoDataError(
            symbol=symbol, pair_id=pair_id, field=field, reason=ABSENT_OR_NOT_POSITIVE
        )
    return price
