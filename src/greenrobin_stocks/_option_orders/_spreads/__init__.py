"""Option spread placement (CAP-011 Scope 3).

Created empty by Scope 1; Scope 3 owns it. It imports from
``greenrobin_stocks._option_orders._placement`` and
``greenrobin_stocks._option_orders._history``, never from ``greenrobin_stocks._option_orders``,
which imports this package.

A spread runs in stages: the leg keys and stage-1 checks (``legs``), the legs' lookups in
two passes and the found-option checks (``resolution``), the leg-underlying rule
(``underlying``) and placement (``pipeline``), whose account, body and send step are
placement's. The leg-underlying rule is re-imported here, for the index orders of Scope 4
to extend in place; nothing is exported from the package.
"""

# Re-imported with a redundant alias, the form type checkers and ruff's F401 read as an
# explicit re-export.
from greenrobin_stocks._option_orders._spreads.methods import AsyncMethods as AsyncMethods
from greenrobin_stocks._option_orders._spreads.methods import SyncMethods as SyncMethods
from greenrobin_stocks._option_orders._spreads.underlying import (
    check_leg_underlyings as check_leg_underlyings,
)

__all__: list[str] = []

# Added to both clients' docstrings, through the slot.
CLIENT_DOC = ""
