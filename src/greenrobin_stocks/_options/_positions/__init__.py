"""Option positions, option events and price history.

Where it imports the shared option vocabulary and operations from is set in the
``greenrobin_stocks._options`` docstring.

This sub-package holds the option position reads, ``get_events`` and
``get_option_historicals`` of ``SyncMethods`` and ``AsyncMethods``, the position and
history models, and ``OptionHistoricalsKeywords``, the historicals' keyword class. The
events' model, ``OptionEvent``, is the market-data slot's and is exported from there. No
operation here is re-imported for other slots; only the classes in ``__all__`` reach the
package.
"""

# Re-exported in the form greenrobin_stocks._core.seam describes.

from greenrobin_stocks._options._positions.history import (
    OptionHistoricalsKeywords as OptionHistoricalsKeywords,
)
from greenrobin_stocks._options._positions.methods import AsyncMethods as AsyncMethods
from greenrobin_stocks._options._positions.methods import SyncMethods as SyncMethods
from greenrobin_stocks._options._positions.models import (
    OptionAggregatePosition as OptionAggregatePosition,
)
from greenrobin_stocks._options._positions.models import (
    OptionAggregatePositionLeg as OptionAggregatePositionLeg,
)
from greenrobin_stocks._options._positions.models import (
    OptionHistoricalBar as OptionHistoricalBar,
)
from greenrobin_stocks._options._positions.models import OptionPosition as OptionPosition

# Ordered, not sorted: the models, then the keyword class.
__all__: list[str] = [  # noqa: RUF022
    "OptionPosition",
    "OptionAggregatePosition",
    "OptionAggregatePositionLeg",
    "OptionHistoricalBar",
    "OptionHistoricalsKeywords",
]
