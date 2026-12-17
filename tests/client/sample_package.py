"""A test-side package: the shipped package with the sample slot composed in.

Its clients derive from the shipped ones, so they reuse their constructors and never
change them. Its exports and the checks it passes at import take the same static form as
the package root's.
"""

import greenrobin_stocks
from greenrobin_stocks import GreenrobinStocksError, LoginRequiredError, RemovedNameError
from greenrobin_stocks._clients import SLOTS
from greenrobin_stocks._core import AsyncCore, SyncCore, check_exports, check_members
from tests.client import sample_area
from tests.client.sample_area import *  # noqa: F403

__all__: list[str] = [  # noqa: RUF022
    "Client",
    "AsyncClient",
    "GreenrobinStocksError",
    "LoginRequiredError",
    "RemovedNameError",
]
OWN_EXPORTS = tuple(__all__)
__all__ += sample_area.__all__


class Client(sample_area.SyncMethods, greenrobin_stocks.Client):
    """The shipped ``Client`` with the sample slot's methods."""


class AsyncClient(sample_area.AsyncMethods, greenrobin_stocks.AsyncClient):
    """The shipped ``AsyncClient`` with the sample slot's methods."""


check_members(Client, SyncCore, [*(slot.SyncMethods for slot in SLOTS), sample_area.SyncMethods])
check_members(
    AsyncClient, AsyncCore, [*(slot.AsyncMethods for slot in SLOTS), sample_area.AsyncMethods]
)
check_exports(
    [
        (__name__, globals(), OWN_EXPORTS),
        *((slot.__name__, vars(slot), slot.__all__) for slot in SLOTS),
        (sample_area.__name__, vars(sample_area), sample_area.__all__),
    ]
)
