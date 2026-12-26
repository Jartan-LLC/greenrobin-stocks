"""The futures slot's reads: the futures and event-contract reads, their models and exceptions."""

# Re-exported in the form greenrobin_stocks._core.seam describes.

from greenrobin_stocks._core import AsyncCore, SyncCore, check_exports, check_members
from greenrobin_stocks._futures._reads import (
    errors,
    event_contract_methods,
    event_contract_models,
    futures_methods,
    futures_models,
)
from greenrobin_stocks._futures._reads.errors import (
    UnknownContract as UnknownContract,
    UnknownContractError as UnknownContractError,
)
from greenrobin_stocks._futures._reads.event_contract_models import (
    EventContractAccount as EventContractAccount,
    EventContractOrder as EventContractOrder,
    EventContractOrderLeg as EventContractOrderLeg,
    EventContractPosition as EventContractPosition,
    EventContractQuote as EventContractQuote,
)
from greenrobin_stocks._futures._reads.futures_models import (
    FuturesAccount as FuturesAccount,
    FuturesContract as FuturesContract,
    FuturesOrder as FuturesOrder,
    FuturesPnl as FuturesPnl,
    FuturesPosition as FuturesPosition,
    FuturesQuote as FuturesQuote,
)

_EXPORTERS = (errors, futures_models, event_contract_models)

__all__: list[str] = []
__all__ += errors.__all__
__all__ += futures_models.__all__
__all__ += event_contract_models.__all__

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
