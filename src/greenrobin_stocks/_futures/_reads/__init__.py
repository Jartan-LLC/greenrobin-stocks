"""The futures slot's reads: futures and event-contract reads.

This sub-package holds the read methods of ``SyncMethods`` and ``AsyncMethods``, one module
set per product Robinhood serves reads for (``futures_*`` then ``event_contract_*``), and
what both products share: the exception and batch report in ``errors``, the argument checks
in ``checks``, the quote matching in ``quotes`` and the accounts list in ``accounts``. The
futures product's request base, its name, header and account, is ``futures_requests``. Its
mixins derive from the products' in that order, and ``__all__`` merges ``errors``' then each
product's models'. At import, a member two products define, or one defines beside the core
base, and a class two of them export, fail naming it.

The futures orders (``_orders``) import the futures request base's names from this
package, where they are re-exported; none is in ``__all__``.
"""

# Each name is re-exported with a redundant alias, the form type checkers and ruff's F401
# read as an explicit re-export.

from greenrobin_stocks._core import AsyncCore, SyncCore, check_exports, check_members
from greenrobin_stocks._futures._reads import (
    errors,
    event_contract_methods,
    event_contract_models,
    futures_methods,
    futures_models,
)
from greenrobin_stocks._futures._reads.errors import UnknownContract as UnknownContract
from greenrobin_stocks._futures._reads.errors import UnknownContractError as UnknownContractError
from greenrobin_stocks._futures._reads.event_contract_models import (
    EventContractAccount as EventContractAccount,
)
from greenrobin_stocks._futures._reads.event_contract_models import (
    EventContractOrder as EventContractOrder,
)
from greenrobin_stocks._futures._reads.event_contract_models import (
    EventContractOrderLeg as EventContractOrderLeg,
)
from greenrobin_stocks._futures._reads.event_contract_models import (
    EventContractPosition as EventContractPosition,
)
from greenrobin_stocks._futures._reads.event_contract_models import (
    EventContractQuote as EventContractQuote,
)
from greenrobin_stocks._futures._reads.futures_models import FuturesAccount as FuturesAccount
from greenrobin_stocks._futures._reads.futures_models import FuturesContract as FuturesContract
from greenrobin_stocks._futures._reads.futures_models import FuturesOrder as FuturesOrder
from greenrobin_stocks._futures._reads.futures_models import FuturesPnl as FuturesPnl
from greenrobin_stocks._futures._reads.futures_models import FuturesPosition as FuturesPosition
from greenrobin_stocks._futures._reads.futures_models import FuturesQuote as FuturesQuote
from greenrobin_stocks._futures._reads.futures_requests import PRODUCT as PRODUCT
from greenrobin_stocks._futures._reads.futures_requests import futures_post as futures_post
from greenrobin_stocks._futures._reads.futures_requests import (
    resolve_futures_account as resolve_futures_account,
)

_EXPORTERS = (errors, futures_models, event_contract_models)

__all__: list[str] = []
__all__ += errors.__all__
__all__ += futures_models.__all__
__all__ += event_contract_models.__all__

# Added to both clients' docstrings, through the slot.
CLIENT_DOC = ""


class SyncMethods(futures_methods.SyncMethods, event_contract_methods.SyncMethods):
    """The futures and event-contract read methods on ``Client``."""


class AsyncMethods(futures_methods.AsyncMethods, event_contract_methods.AsyncMethods):
    """The futures and event-contract read methods on ``AsyncClient``, as coroutines."""


check_members(
    SyncMethods, SyncCore, [futures_methods.SyncMethods, event_contract_methods.SyncMethods]
)
check_members(
    AsyncMethods, AsyncCore, [futures_methods.AsyncMethods, event_contract_methods.AsyncMethods]
)
check_exports((module.__name__, vars(module), module.__all__) for module in _EXPORTERS)
