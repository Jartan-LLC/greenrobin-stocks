"""The removals (#61): the three ``midlands/tags`` functions are on neither client.

They are an absence: no method defines them, so reading one raises Python's ordinary
``AttributeError``; the package root's removed-name error points callers to ``Client``.
That no method sends to ``midlands/tags/`` follows from every method case asserting its
exact requests on the suite mock, which fails a request nothing registered.
"""

import asyncio
import importlib.metadata

import pytest

import greenrobin_stocks
from greenrobin_stocks._core import RemovedNameError
from tests.conftest import HttpMock
from tests.harness import build_client

pytestmark = pytest.mark.unit

REMOVED = ["get_top_100", "get_top_movers", "get_all_stocks_from_market_tag"]
# The error names the published guide, which an installed package can reach; its docs/ can't.
DOCUMENTATION_URL = dict(
    entry.split(", ", 1)
    for entry in importlib.metadata.metadata("greenrobin-stocks").get_all("Project-URL", [])
)["Documentation"]


@pytest.mark.parametrize("name", REMOVED)
@pytest.mark.parametrize(
    "cls", [greenrobin_stocks.Client, greenrobin_stocks.AsyncClient], ids=lambda c: c.__name__
)
def test_a_removed_function_is_not_an_attribute_of_either_client_class(cls: type, name: str):
    with pytest.raises(AttributeError):
        getattr(cls, name)


@pytest.mark.parametrize("name", REMOVED)
def test_a_removed_function_is_not_an_attribute_of_a_client(http: HttpMock, name: str):
    client = build_client(greenrobin_stocks.Client, handler=http.handle)
    try:
        with pytest.raises(AttributeError):
            getattr(client, name)
    finally:
        client._state.http.close()  # pyright: ignore[reportAttributeAccessIssue,reportUnknownMemberType] -- a sync client's httpx2 client
    assert http.calls == []


@pytest.mark.parametrize("name", REMOVED)
def test_a_removed_function_is_not_an_attribute_of_an_async_client(http: HttpMock, name: str):
    client = build_client(greenrobin_stocks.AsyncClient, handler=http.handle)
    try:
        with pytest.raises(AttributeError):
            getattr(client, name)
    finally:
        asyncio.run(client._state.http.aclose())  # pyright: ignore[reportAttributeAccessIssue,reportUnknownMemberType,reportUnknownArgumentType] -- an async client's httpx2 client
    assert http.calls == []


@pytest.mark.parametrize("name", REMOVED)
def test_the_root_points_a_removed_function_to_client(name: str):
    with pytest.raises(RemovedNameError) as raised:
        getattr(greenrobin_stocks, name)

    message = str(raised.value)
    assert f"greenrobin_stocks.{name} " in message
    assert "greenrobin_stocks.Client" in message
    assert f"{DOCUMENTATION_URL}migrating.html" in message
    assert name not in greenrobin_stocks.__all__
