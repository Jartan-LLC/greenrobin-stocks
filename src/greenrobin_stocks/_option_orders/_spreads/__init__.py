"""Option spread placement.

It imports from ``greenrobin_stocks._option_orders._placement`` and
``greenrobin_stocks._option_orders._history``, never from ``greenrobin_stocks._option_orders``,
which imports this package.

A spread runs in stages: the leg keys and argument checks (``legs``), every leg checked before
any leg's request; the legs' lookups and the found-option checks (``resolution``); the
leg-underlying rule (``underlying``); and placement (``pipeline``). The find step with its
opening rule, and the account, body and send step, are placement's, the definitions the single
leg calls. Nothing is exported from the package.
"""

# Re-imported with a redundant alias, the form type checkers and ruff's F401 read as an
# explicit re-export.
from greenrobin_stocks._option_orders._spreads.methods import AsyncMethods as AsyncMethods
from greenrobin_stocks._option_orders._spreads.methods import SyncMethods as SyncMethods

__all__: list[str] = []

# Added to both clients' docstrings, through the slot.
CLIENT_DOC = ""
