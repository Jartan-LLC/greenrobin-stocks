"""The event-contract model: an event contract's quote.

It rests on the ``quote`` entry of the reachability finding
(``specs/release-4.0.0/futures-and-event-contracts.md``, ``## Event contracts``). No
contract model exists: the finding shows no contract lookup or listing for event contracts.
"""

import datetime
from decimal import Decimal

from greenrobin_stocks._models.base import (
    Model,
    id_field,
    number_field,
    text_field,
    timestamp_field,
)

__all__: list[str] = ["EventContractQuote"]


class EventContractQuote(Model):
    """An event contract's quote, with its exact Yes ask price.

    Robinhood's quote holds more keys than the finding names; they stay in ``.raw``. Every
    field is ``None`` when Robinhood leaves it out, sends ``null`` or sends ``""``.

    Attributes:
        instrument_id: The contract's id, a hyphenated UUID.
        symbol: The contract's symbol, as text.
        yes_ask_price: The price of buying Yes, an exact ``Decimal`` between 0 and 1, such
            as ``Decimal("0.37")``.
        updated_at: When the quote was made, a timezone-aware timestamp.
    """

    instrument_id: str | None = id_field()
    symbol: str | None = text_field()
    yes_ask_price: Decimal | None = number_field()
    updated_at: datetime.datetime | None = timestamp_field()
