"""Holdings: positions joined with their instruments, quotes and fundamentals.

This sub-package holds ``build_holdings`` and ``build_all_holdings`` on ``SyncMethods`` and
``AsyncMethods``, and the ``Holding`` model. It imports the account selection from
``greenrobin_stocks._accounts._selection`` and the routines it reads positions and
dividends with from ``greenrobin_stocks._accounts._records``, never from
``greenrobin_stocks._accounts``, which imports this package. No other sub-package or slot
consumes anything from here; only the classes in ``__all__`` are exported from the package.
"""

# Each name is re-exported with a redundant alias, the form type checkers and ruff's F401
# read as an explicit re-export.

from greenrobin_stocks._accounts._holdings.methods import AsyncMethods as AsyncMethods
from greenrobin_stocks._accounts._holdings.methods import SyncMethods as SyncMethods
from greenrobin_stocks._accounts._holdings.models import Holding as Holding

__all__: list[str] = ["Holding"]

CLIENT_DOC = ""
