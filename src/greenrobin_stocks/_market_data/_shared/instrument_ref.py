"""``InstrumentRef``: a symbol's instrument, the record the quotes give and other reads consume."""

from dataclasses import dataclass


@dataclass(frozen=True)
class InstrumentRef:
    """A symbol's instrument, by its id.

    Attributes:
        symbol: The symbol as it was sent.
        id: The instrument's id, lower-cased.
    """

    symbol: str
    id: str
