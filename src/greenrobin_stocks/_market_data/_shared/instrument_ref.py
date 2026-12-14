"""``InstrumentRef``: a symbol's instrument, the record the quotes give and other reads consume."""

from dataclasses import dataclass


@dataclass(frozen=True)
class InstrumentRef:
    """A symbol's instrument, by its id and URL.

    Attributes:
        symbol: The symbol as it was sent.
        id: The instrument's id, lower-cased.
        url: The instrument's URL as Robinhood's quote sent it, unchecked: pass it through
            ``check_instrument_url`` before sending a request to it.
    """

    symbol: str
    id: str
    url: str
