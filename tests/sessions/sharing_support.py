"""A client call on its own thread and the clients' closers, for the refresh-token sharing tests."""

import threading
from collections.abc import Callable
from typing import cast

import httpx2

from greenrobin_stocks import AsyncClient, Client
from tests.sessions.cross_process import WAIT_SECONDS
from tests.sessions.renewal_support import AsyncGuardedClient


class Running:
    """One call running on its own thread; ``join`` returns its result or what it raised."""

    def __init__(self, call: Callable[[], object]) -> None:
        self._result: object = None
        self._thread = threading.Thread(target=self._run, args=(call,), daemon=True)
        self._thread.start()

    def _run(self, call: Callable[[], object]) -> None:
        try:
            self._result = call()
        except Exception as error:  # the case asserts on every result
            self._result = error

    def alive(self) -> bool:
        return self._thread.is_alive()

    def join(self) -> object:
        self._thread.join(WAIT_SECONDS)
        assert not self._thread.is_alive(), "a sharer thread deadlocked"
        return self._result


def close_sync(*clients: Client | AsyncClient) -> None:
    for client in clients:
        cast("httpx2.Client", client._state.http).close()


async def close_async(*clients: AsyncGuardedClient) -> None:
    for client in clients:
        await cast("httpx2.AsyncClient", client._state.http).aclose()
