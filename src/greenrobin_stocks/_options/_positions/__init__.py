"""Option positions and price history (CAP-009 Scope 3, parent Scope 3).

Created empty by Scope 1; Scope 3 owns it. It imports the shared option vocabulary and
operations from ``greenrobin_stocks._options._lookups``, never from
``greenrobin_stocks._options``, which imports this package.

This sub-package holds the four option position reads and ``get_option_historicals`` of
``SyncMethods`` and ``AsyncMethods``, their models, and ``OptionHistoricalsKeywords``, the
historicals' keyword class. Nothing here is re-imported by the slot.
"""

# Each name is re-exported with a redundant alias, the form type checkers and ruff's F401
# read as an explicit re-export.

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
