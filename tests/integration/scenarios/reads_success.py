"""Every read case of the case modules imported here, on one generic 200 answer with planted values.

Loaded with ``-p`` too, so its hooks run in the child. Its ``pytest_configure`` sets the run's
client source to a ``RecordingClient`` whose every request the generic handler answers with
one page: an item mapping holding every field the cases take from a source, and the item
again as the page's only result, with no next page. So a list read and a single-model read
both convert, and every page ends. The handler records each request in the offline plugin's
mock, which writes them to the parent's request record.

``RecordingClient`` records each public ``Client`` method called while an item's call phase
runs, with its depth: 0 for a case's own call, more for a call made inside another one. The
run's fixture work, the client's login and its closing at the end of the session, falls
outside every call phase, so it isn't recorded. The record is written beside the request
record, as ``methods.json``.
"""

import contextvars
import dataclasses
import functools
import inspect
import json
import os
from collections.abc import Callable, Generator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Final, cast

import httpx2
import pytest

from greenrobin_stocks import Client
from tests.conftest import Call, HttpMock
from tests.harness import build_client
from tests.integration.cases import (
    accounts,
    banking,
    client,
    crypto,
    documents,
    market_data,
    option_orders,
    options,
    sessions,
    stock_orders,
)
from tests.integration.live_run import RUN_CONFIG
from tests.integration.offline import OFFLINE_HTTP, REQUESTS_ENV
from tests.integration.registry import Registry

PLANTED_ID: Final = "5f0c2e71-9b4d-4a3e-8c6f-1d7b2a9e4c58"
PLANTED_OTHER_ID: Final = "a83d6b14-2e7f-4c90-b5a1-6f9e0d3c7b22"
PLANTED_URL: Final = f"https://api.robinhood.com/instruments/{PLANTED_ID}/"
PLANTED_INSTRUMENT: Final = f"https://api.robinhood.com/instruments/{PLANTED_OTHER_ID}/"
PLANTED_DOWNLOAD_URL: Final = f"https://api.robinhood.com/documents/{PLANTED_OTHER_ID}/download/"
PLANTED_SYMBOL: Final = "QZXWV"
PLANTED_NAME: Final = "name-Hb3Kc"
PLANTED_DISPLAY_NAME: Final = "disp-Rt7Lm"
PLANTED_DATE: Final = "2031-04-17"
PLANTED_DECIMAL: Final = "4817.2593"
PLANTED_UNDECLARED: Final = "und-Pq2Xs"
PLANTED_BODY: Final = "body-Nv5Tg"
PLANTED: Final = (
    PLANTED_ID,
    PLANTED_OTHER_ID,
    PLANTED_URL,
    PLANTED_INSTRUMENT,
    PLANTED_DOWNLOAD_URL,
    PLANTED_SYMBOL,
    PLANTED_NAME,
    PLANTED_DISPLAY_NAME,
    PLANTED_DATE,
    PLANTED_DECIMAL,
    PLANTED_UNDECLARED,
    PLANTED_BODY,
)

METHODS_FILE: Final = "methods.json"

OWN_MODULES: Final = (
    accounts,
    banking,
    client,
    crypto,
    documents,
    market_data,
    option_orders,
    options,
    sessions,
    stock_orders,
)
REGISTRY: Final = Registry(
    tuple(case for module in OWN_MODULES for case in module.CASES),
    tuple(entry for module in OWN_MODULES for entry in module.NEVER_CALL),
)

ITEM: Final = {
    "id": PLANTED_ID,
    "url": PLANTED_URL,
    "instrument": PLANTED_INSTRUMENT,
    "symbol": PLANTED_SYMBOL,
    "chain_symbol": PLANTED_SYMBOL,
    "name": PLANTED_NAME,
    "display_name": PLANTED_DISPLAY_NAME,
    "expiration_date": PLANTED_DATE,
    "expiration_dates": [PLANTED_DATE],
    "strike_price": PLANTED_DECIMAL,
    "type": "call",
    "download_url": PLANTED_DOWNLOAD_URL,
    "undeclared": PLANTED_UNDECLARED,
}

Answer = Callable[[httpx2.Request], httpx2.Response]


def answer(_request: httpx2.Request) -> httpx2.Response:
    """The generic answer: one page whose only result is the item, which it also holds."""
    return httpx2.Response(200, json={**ITEM, "results": [ITEM], "next": None})


@dataclass
class _Recorder:
    recording: bool = False
    calls: list[tuple[str, int]] = field(default_factory=list[tuple[str, int]])


_RECORDER: Final = _Recorder()
_DEPTH: Final = contextvars.ContextVar("depth", default=0)


def _recorded(name: str, method: Callable[..., object]) -> Callable[..., object]:
    @functools.wraps(method)
    def call(self: Client, *args: object, **kwargs: object) -> object:
        depth = _DEPTH.get()
        if _RECORDER.recording:
            _RECORDER.calls.append((name, depth))
        token = _DEPTH.set(depth + 1)
        try:
            return method(self, *args, **kwargs)
        finally:
            _DEPTH.reset(token)

    return call


def _recording_class() -> type[Client]:
    namespace: dict[str, object] = {}
    for name in dir(Client):
        if name.startswith("_") or not callable(getattr(Client, name)):
            continue
        method = inspect.getattr_static(Client, name)
        if not inspect.isfunction(method):
            raise TypeError(f"{name} is not a plain function and can't be recorded")
        namespace[name] = _recorded(name, method)
    return cast("type[Client]", type("RecordingClient", (Client,), namespace))


RecordingClient: Final = _recording_class()


def replies(http: HttpMock) -> None:
    """Register nothing: the generic handler answers every request."""


def configure_run(config: pytest.Config, reply: Answer) -> None:
    """Set the run's client source to a ``RecordingClient`` that ``reply`` answers.

    Each request is recorded in the offline plugin's mock, as the mock records its own.
    """
    http = config.stash[OFFLINE_HTTP]

    def handle(request: httpx2.Request) -> httpx2.Response:
        request.read()
        response = reply(request)
        http.calls.append(Call(request, response))
        return response

    config.stash[RUN_CONFIG] = dataclasses.replace(
        config.stash[RUN_CONFIG],
        client_source=lambda: build_client(RecordingClient, handler=handle),
    )


def pytest_configure(config: pytest.Config) -> None:
    """Answer every request with the generic page, after the offline plugin's configuration."""
    configure_run(config, answer)


@pytest.hookimpl(wrapper=True)
def pytest_runtest_call(item: pytest.Item) -> Generator[None]:
    """Record the public methods called while ``item``'s call phase runs, and only then."""
    _RECORDER.recording = True
    try:
        return (yield)
    finally:
        _RECORDER.recording = False


def pytest_unconfigure(config: pytest.Config) -> None:
    """Write the recorded calls, as ``[[method, depth], ...]``, beside the request record."""
    record = os.environ.get(REQUESTS_ENV)
    if record:
        methods = Path(record).with_name(METHODS_FILE)
        methods.write_text(json.dumps(_RECORDER.calls), encoding="utf-8")
