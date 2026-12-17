"""Option positions, option events and price history.

Where it imports the shared option vocabulary and operations from is set in the
``greenrobin_stocks._options`` docstring.

This sub-package holds the option position reads, ``get_events`` and
``get_option_historicals`` of ``SyncMethods`` and ``AsyncMethods``, and the position, event
and history models. No operation here is re-imported for other slots; only the classes in
``__all__`` reach the package.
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
