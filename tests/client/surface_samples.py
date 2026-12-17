"""Samples the whole-surface test must fail, each breaking one thing it checks.

Each pair of mixins contributes the way an area's slot does, and ``compose`` joins it into
test-side ``Client`` and ``AsyncClient`` classes deriving from the shipped ones, through the
member check the package runs. The exported-class samples stand for a slot's models
and exceptions. No sample method is ever called.
"""

import json
from typing import Literal, Self

import httpx2

import greenrobin_stocks
from greenrobin_stocks._clients import SLOTS
from greenrobin_stocks._core import AsyncCore, GreenrobinStocksError, SyncCore, check_members

Pair = tuple[type[greenrobin_stocks.Client], type[greenrobin_stocks.AsyncClient]]


def compose(sync_methods: type[SyncCore], async_methods: type[AsyncCore]) -> Pair:
    """Join a sample's mixins into a test-side ``Client`` and ``AsyncClient``."""

    # Pyright orders the bases as if each mixin were SyncCore or AsyncCore itself, which
    # the shipped client already derives from; each mixin is a subclass, so Python's own
    # method order is consistent, and check_members checks the result.
    class Client(sync_methods, greenrobin_stocks.Client):  # pyright: ignore[reportGeneralTypeIssues] -- Python's own order is consistent, as above
        """The shipped ``Client`` with the sample's methods."""

    class AsyncClient(async_methods, greenrobin_stocks.AsyncClient):  # pyright: ignore[reportGeneralTypeIssues] -- Python's own order is consistent, as above
        """The shipped ``AsyncClient`` with the sample's methods."""

    check_members(Client, SyncCore, [*(slot.SyncMethods for slot in SLOTS), sync_methods])
    check_members(AsyncClient, AsyncCore, [*(slot.AsyncMethods for slot in SLOTS), async_methods])
    return Client, AsyncClient


# A-2: an option with a default that a caller may pass by position, on both clients.


class A2BreakSyncMethods(SyncCore):
    def get_history(self, symbol: str, span: Literal["day", "week"] = "day") -> list[str]:
        raise NotImplementedError


class A2BreakAsyncMethods(AsyncCore):
    async def get_history(self, symbol: str, span: Literal["day", "week"] = "day") -> list[str]:
        raise NotImplementedError


A2_BREAK = compose(A2BreakSyncMethods, A2BreakAsyncMethods)


# One method on each client only.


class OneSidedSyncMethods(SyncCore):
    def get_watchlist(self) -> list[str]:
        raise NotImplementedError


class OneSidedAsyncMethods(AsyncCore):
    async def get_movers(self) -> list[str]:
        raise NotImplementedError


ONE_SIDED = compose(OneSidedSyncMethods, OneSidedAsyncMethods)


# One parameter differing between the twins: its name, order, kind, default or type.


class NameSyncMethods(SyncCore):
    def get_quote(self, symbol: str) -> str:
        raise NotImplementedError


class NameAsyncMethods(AsyncCore):
    async def get_quote(self, ticker: str) -> str:
        raise NotImplementedError


class OrderSyncMethods(SyncCore):
    def get_price(self, symbol: str, side: str) -> str:
        raise NotImplementedError


class OrderAsyncMethods(AsyncCore):
    async def get_price(self, side: str, symbol: str) -> str:
        raise NotImplementedError


class KindSyncMethods(SyncCore):
    def get_ratings(self, symbol: str) -> str:
        raise NotImplementedError


class KindAsyncMethods(AsyncCore):
    async def get_ratings(self, *, symbol: str) -> str:
        raise NotImplementedError


class DefaultSyncMethods(SyncCore):
    def get_news(self, symbol: str, *, limit: int = 10) -> list[str]:
        raise NotImplementedError


class DefaultAsyncMethods(AsyncCore):
    async def get_news(self, symbol: str, *, limit: int = 20) -> list[str]:
        raise NotImplementedError


class AnnotationSyncMethods(SyncCore):
    def get_fundamentals(self, symbol: str) -> str:
        raise NotImplementedError


class AnnotationAsyncMethods(AsyncCore):
    async def get_fundamentals(self, symbol: str | None) -> str:
        raise NotImplementedError


NAME = compose(NameSyncMethods, NameAsyncMethods)
ORDER = compose(OrderSyncMethods, OrderAsyncMethods)
KIND = compose(KindSyncMethods, KindAsyncMethods)
DEFAULT = compose(DefaultSyncMethods, DefaultAsyncMethods)
ANNOTATION = compose(AnnotationSyncMethods, AnnotationAsyncMethods)


# Coroutine-ness: a coroutine on Client, and a plain method on AsyncClient.


class CoroutineOnSyncMethods(SyncCore):
    async def get_splits(self) -> list[str]:
        raise NotImplementedError


class CoroutineOnAsyncMethods(AsyncCore):
    async def get_splits(self) -> list[str]:
        raise NotImplementedError


class PlainOnSyncMethods(SyncCore):
    def get_events(self) -> list[str]:
        raise NotImplementedError


class PlainOnAsyncMethods(AsyncCore):
    def get_events(self) -> list[str]:
        raise NotImplementedError


COROUTINE_ON_SYNC = compose(CoroutineOnSyncMethods, CoroutineOnAsyncMethods)
PLAIN_ON_ASYNC = compose(PlainOnSyncMethods, PlainOnAsyncMethods)


# A private helper that would break A-2 if it were checked, beside a conforming method.


class PrivateSyncMethods(SyncCore):
    def get_earnings(self, symbol: str) -> list[str]:
        raise NotImplementedError

    def _page(self, url: str, limit: int = 10) -> list[str]:
        raise NotImplementedError


class PrivateAsyncMethods(AsyncCore):
    async def get_earnings(self, symbol: str) -> list[str]:
        raise NotImplementedError

    async def _page(self, url: str, limit: int = 10) -> list[str]:
        raise NotImplementedError


PRIVATE = compose(PrivateSyncMethods, PrivateAsyncMethods)


# Constructors differing in a parameter's type other than http_client's.


class InitSync:
    def __init__(self, *, http_client: httpx2.Client | None = None, timeout: float = 1.0) -> None:
        raise NotImplementedError


class InitAsync:
    def __init__(self, *, http_client: httpx2.AsyncClient | None = None, timeout: int = 1) -> None:
        raise NotImplementedError


# Exported classes a slot could define.


class SampleOrder:
    """A model whose own constructor takes an option by position."""

    def __init__(self, symbol: str, quantity: int = 1) -> None:
        self.symbol = symbol
        self.quantity = quantity


class SampleInstrument:
    """A model whose public classmethod takes an option by position."""

    @classmethod
    def from_symbol(cls, symbol: str, exchange: str = "NYSE") -> Self:
        raise NotImplementedError


class SampleDecodeError(GreenrobinStocksError, json.JSONDecodeError):
    """An exception on the library's base and on a base from outside the package.

    ``json.JSONDecodeError`` defines its ``__init__`` in Python, so only the rule that
    skips what the package doesn't define keeps it from the checker.
    """

    def describe(self) -> str:
        return self.msg

    def _position(self, offset: int = 0) -> int:
        return self.pos + offset
