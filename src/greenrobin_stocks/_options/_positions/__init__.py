"""Option positions, option events and price history: their methods and models.

Only the classes in ``__all__`` reach the package; no routine here is used by another slot.
"""

# Re-exported in the form greenrobin_stocks._core.seam describes.

from greenrobin_stocks._options._positions.methods import (
    AsyncMethods as AsyncMethods,
    SyncMethods as SyncMethods,
)
from greenrobin_stocks._options._positions.models import (
    OptionAggregatePosition as OptionAggregatePosition,
    OptionAggregatePositionLeg as OptionAggregatePositionLeg,
    OptionEvent as OptionEvent,
    OptionHistoricalBar as OptionHistoricalBar,
    OptionPosition as OptionPosition,
)

# Ordered, not sorted: the positions, the history, then the events.
__all__: list[str] = [  # noqa: RUF022
    "OptionPosition",
    "OptionAggregatePosition",
    "OptionAggregatePositionLeg",
    "OptionHistoricalBar",
    "OptionEvent",
]
