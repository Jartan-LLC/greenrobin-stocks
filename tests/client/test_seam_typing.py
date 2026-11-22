# pyright: reportUnnecessaryTypeIgnoreComment=true
"""Strict type checking sees a slot's contributions on both clients and its exports.

``make check`` runs pyright over this file. The rule enabled above makes an ignore that
suppresses nothing an error, so if the unknown-argument call below stopped being reported,
pyright would fail on its ignore.
"""

import asyncio

import httpx2
import pytest

from tests.client import sample_package
from tests.client.sample_package import SampleKind, SampleQuote

pytestmark = pytest.mark.unit


def quote(request: httpx2.Request) -> httpx2.Response:
    return httpx2.Response(200, json={"symbol": "AAPL", "price": "187.2500"})


def test_a_caller_calls_the_sample_on_client():
    rh = sample_package.Client(http_client=httpx2.Client(transport=httpx2.MockTransport(quote)))

    result: SampleQuote = rh.get_sample_quote("AAPL")

    assert (result.symbol, result.price) == ("AAPL", "187.2500")


def test_a_caller_awaits_the_sample_on_async_client():
    http = httpx2.AsyncClient(transport=httpx2.MockTransport(quote))
    rh = sample_package.AsyncClient(http_client=http)

    async def call() -> SampleQuote:
        return await rh.get_sample_quote(symbol="AAPL")

    result: SampleQuote = asyncio.run(call())

    assert (result.symbol, result.price) == ("AAPL", "187.2500")


def test_an_unknown_argument_is_reported():
    rh = sample_package.Client(http_client=httpx2.Client(transport=httpx2.MockTransport(quote)))

    with pytest.raises(TypeError, match="unexpected keyword argument 'exchange'"):
        rh.get_sample_quote("AAPL", exchange="NYSE")  # pyright: ignore[reportCallIssue] -- the unknown argument under test


def test_the_export_is_importable_as_a_class():
    kind: type[SampleKind] = SampleKind

    assert isinstance(kind(), SampleKind)
