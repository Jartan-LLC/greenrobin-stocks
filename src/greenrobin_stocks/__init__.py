"""An unofficial Python client for Robinhood's private API and official Crypto Trading API."""

__version__ = "3.4.16"

from typing import TYPE_CHECKING

from greenrobin_stocks import (
    _accounts,
    _banking,
    _clients,
    _crypto,
    _crypto_trading_api,
    _documents,
    _futures,
    _market_data,
    _models,
    _option_orders,
    _options,
    _order_export,
    _request,
    _sessions,
    _stock_orders,
    _streaming,
)
from greenrobin_stocks._accounts import *  # noqa: F403 -- see the __all__ merges below
from greenrobin_stocks._banking import *  # noqa: F403
from greenrobin_stocks._clients import AsyncClient, Client
from greenrobin_stocks._core import (
    REMOVED_NAMES as _REMOVED_NAMES,
    GreenrobinStocksError,
    LoginRequiredError,
    RemovedNameError,
    check_exports as _check_exports,
)
from greenrobin_stocks._core.seam import set_public_module as _set_public_module
from greenrobin_stocks._crypto import *  # noqa: F403
from greenrobin_stocks._crypto_trading_api import *  # noqa: F403
from greenrobin_stocks._documents import *  # noqa: F403
from greenrobin_stocks._futures import *  # noqa: F403
from greenrobin_stocks._market_data import *  # noqa: F403
from greenrobin_stocks._models import *  # noqa: F403
from greenrobin_stocks._option_orders import *  # noqa: F403
from greenrobin_stocks._options import *  # noqa: F403
from greenrobin_stocks._order_export import *  # noqa: F403
from greenrobin_stocks._request import *  # noqa: F403
from greenrobin_stocks._sessions import *  # noqa: F403
from greenrobin_stocks._stock_orders import *  # noqa: F403
from greenrobin_stocks._streaming import *  # noqa: F403

# Ordered, not sorted: the clients, the exceptions, then each slot's exports in slot order.
__all__: list[str] = [  # noqa: RUF022
    "Client",
    "AsyncClient",
    "GreenrobinStocksError",
    "LoginRequiredError",
    "RemovedNameError",
]
_own = tuple(__all__)
# Each slot's exports, in the form greenrobin_stocks._core.seam describes.
__all__ += _request.__all__
__all__ += _models.__all__
__all__ += _sessions.__all__
__all__ += _market_data.__all__
__all__ += _accounts.__all__
__all__ += _banking.__all__
__all__ += _options.__all__
__all__ += _stock_orders.__all__
__all__ += _option_orders.__all__
__all__ += _crypto.__all__
__all__ += _documents.__all__
__all__ += _order_export.__all__
__all__ += _futures.__all__
__all__ += _streaming.__all__
__all__ += _crypto_trading_api.__all__

_check_exports(
    [
        ("greenrobin_stocks", globals(), _own),
        *((slot.__name__, vars(slot), slot.__all__) for slot in _clients.SLOTS),
    ]
)
del _own
_set_public_module("greenrobin_stocks", globals(), __all__)

# Hidden from type checkers, so a caller's checker still reports a removed name as unknown.
if not TYPE_CHECKING:

    def __getattr__(name: str) -> object:
        if name in _REMOVED_NAMES:
            raise RemovedNameError(name)
        msg = f"module {__name__!r} has no attribute {name!r}"
        raise AttributeError(msg)


del TYPE_CHECKING
