"""A Python wrapper around the Robinhood API."""

__version__ = "3.4.16"

from typing import TYPE_CHECKING

from greenrobin_stocks._clients import AsyncClient, Client
from greenrobin_stocks._core import (
    REMOVED_NAMES,
    GreenrobinStocksError,
    LoginRequiredError,
    RemovedNameError,
    check_exports,
)

# Ordered, not sorted: the clients, the exceptions, then each slot's exports in slot order.
__all__ = ["Client", "AsyncClient", "GreenrobinStocksError", "LoginRequiredError"]  # noqa: RUF022

check_exports([("greenrobin_stocks", globals(), __all__)])

# Hidden from type checkers, so a caller's checker still reports a removed name as unknown.
if not TYPE_CHECKING:

    def __getattr__(name: str) -> object:
        if name in REMOVED_NAMES:
            raise RemovedNameError(name)
        msg = f"module {__name__!r} has no attribute {name!r}"
        raise AttributeError(msg)
