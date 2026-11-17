"""The option lookups' exceptions: no tradable chain, no matching option, several matches.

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

    Raised after the instrument lookup, before any chain or option request.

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
    """No option matches the contract asked for, or Robinhood has no option of the id asked.

    A lookup by contract sets ``symbol``, ``expiration_date``, ``strike_price`` and
    ``option_type``; a lookup by id sets ``option_id``. The others are ``None``.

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
            option_id: The option id asked for.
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
        super().__init__(f"no option matches {asked}".rstrip())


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
