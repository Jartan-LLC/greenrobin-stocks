"""The option lookups' exceptions.

Each message holds only the values the caller asked for, and the candidates' ids and chain
symbols for an ambiguous match; never another value from Robinhood's answer.
"""

from collections.abc import Iterable
from decimal import Decimal

from greenrobin_stocks._core import GreenrobinStocksError
from greenrobin_stocks._models.numeric_input import plain_decimal


def _asked(
    *,
    symbol: str | None,
    expiration_date: str | None,
    strike_price: Decimal | None,
    option_type: str | None,
    option_id: str | None = None,
) -> str:
    """The attributes set, as ``name='value'`` joined by a comma and a space."""
    pairs = [
        ("symbol", symbol),
        ("expiration_date", expiration_date),
        ("strike_price", None if strike_price is None else plain_decimal(strike_price)),
        ("option_type", option_type),
        ("option_id", option_id),
    ]
    return ", ".join(f"{name}={value!r}" for name, value in pairs if value is not None)


class NoTradableChainError(GreenrobinStocksError):
    """The symbol has no tradable option chain, so no option of it can be looked up.

    Raised after the symbol's instrument or index record is read, before any chain or option
    request.

    Attributes:
        symbol: The symbol as it was sent: trimmed and upper-cased.
    """

    def __init__(self, symbol: str) -> None:
        """Build the exception for ``symbol``.

        Args:
            symbol: The symbol without a tradable chain.
        """
        self.symbol = symbol
        super().__init__(f"no tradable option chain for symbol {symbol!r}")


class OptionNotFoundError(GreenrobinStocksError):
    """No option matches what was asked, or Robinhood has no market data for an option.

    Raised when:

    - No option matches the contract asked for. ``symbol``, ``expiration_date``,
      ``strike_price`` and ``option_type`` are set.
    - Robinhood has no option of the id asked. ``option_id`` is set.
    - A market-data answer has no entry for an option asked, whether the option was
      found by contract or asked for by id, or, for a read whose result is the quote,
      holds ``null`` for it. ``option_id`` is set.

    The attributes not set are ``None``. With ``option_id`` set, the message opens "no
    option or no market data for", as either of the last two cases may have raised it;
    otherwise it opens "no option matches".

    Attributes:
        symbol: The symbol as it was sent, or ``None``.
        expiration_date: The expiration date as sent, ``YYYY-MM-DD``, or ``None``.
        strike_price: The strike as checked, or ``None``.
        option_type: ``"call"`` or ``"put"``, or ``None``.
        option_id: The option id, lower-cased, or ``None``.
    """

    def __init__(
        self,
        *,
        symbol: str | None = None,
        expiration_date: str | None = None,
        strike_price: Decimal | None = None,
        option_type: str | None = None,
        option_id: str | None = None,
    ) -> None:
        """Build the exception from what was asked.

        Args:
            symbol: The symbol asked for.
            expiration_date: The expiration date asked for.
            strike_price: The strike asked for.
            option_type: The option type asked for.
            option_id: The id of the option asked for, or of the option without market
                data.
        """
        self.symbol = symbol
        self.expiration_date = expiration_date
        self.strike_price = strike_price
        self.option_type = option_type
        self.option_id = option_id
        asked = _asked(
            symbol=symbol,
            expiration_date=expiration_date,
            strike_price=strike_price,
            option_type=option_type,
            option_id=option_id,
        )
        # One lead for both id cases: telling them apart here would take another parameter
        # or a subclass, either one new public surface on this exported exception. The
        # attributes and the method that raised already tell the cases apart.
        lead = "no option matches" if option_id is None else "no option or no market data for"
        super().__init__(f"{lead} {asked}".rstrip())


class AmbiguousOptionError(GreenrobinStocksError):
    """Several candidates match what was asked: two options, or two chains of one symbol.

    The lookup raises rather than pick one, so an order is never built on an option the
    caller didn't name.

    Attributes:
        symbol: The symbol as it was sent.
        expiration_date: The expiration date asked for, ``YYYY-MM-DD``, or ``None``.
        strike_price: The strike asked for, or ``None``.
        option_type: The option type asked for, or ``None``.
        candidate_ids: The ids of the matching candidates, in the order found.
    """

    def __init__(
        self,
        symbol: str,
        candidates: Iterable[tuple[str, str | None]],
        *,
        expiration_date: str | None = None,
        strike_price: Decimal | None = None,
        option_type: str | None = None,
    ) -> None:
        """Build the exception from what was asked and the candidates found.

        Args:
            symbol: The symbol asked for.
            candidates: Each candidate's id and chain symbol, the chain symbol possibly
                ``None``.
            expiration_date: The expiration date asked for.
            strike_price: The strike asked for.
            option_type: The option type asked for.
        """
        found = list(candidates)
        self.symbol = symbol
        self.expiration_date = expiration_date
        self.strike_price = strike_price
        self.option_type = option_type
        self.candidate_ids = tuple(candidate_id for candidate_id, _ in found)
        asked = _asked(
            symbol=symbol,
            expiration_date=expiration_date,
            strike_price=strike_price,
            option_type=option_type,
        )
        named = ", ".join(
            f"{candidate_id!r} ({'no chain symbol' if chain is None else repr(chain)})"
            for candidate_id, chain in found
        )
        super().__init__(f"several candidates match {asked}: {named}")


class InactiveOptionError(GreenrobinStocksError):
    """An order that opens a position names, by id, an option that isn't active.

    Raised by a single-leg ``_by_id`` order method with ``position_effect="open"``, and by a
    spread method for a leg that gives ``option_id`` with ``effect`` ``"open"``, once the
    option is read and before any further request.

    Attributes:
        option_id: The option id, lower-cased.
        state: The option's ``state`` as Robinhood sent it.
    """

    def __init__(self, option_id: str, state: str) -> None:
        """Build the exception for the option ``option_id`` in ``state``.

        Args:
            option_id: The id of the option that isn't active.
            state: The option's ``state``.
        """
        self.option_id = option_id
        self.state = state
        super().__init__(
            f"option_id={option_id!r} names an option that isn't active; "
            "an order that opens a position on it is not sent"
        )
