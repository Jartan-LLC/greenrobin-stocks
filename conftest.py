"""Suite-wide isolation for the unit tests and the doctests under src/.

Every test not marked ``integration`` runs with HOME in a temporary directory, every
httpx2 request answered by the suite's mock instead of the network, and the interim
module-level state put back afterwards. The live tests opt out entirely: they log in
once per class and reuse the real stored session.
"""

from collections.abc import Iterator

import httpx2
import pytest

from greenrobin_stocks import crypto, sessions
from greenrobin_stocks.globals import SESSION
from tests.conftest import HttpMock, fail_on_unmatched

# The harness's own tests run inner test sessions in-process.
pytest_plugins = ["pytester"]


def _is_live(request: pytest.FixtureRequest) -> bool:
    return request.node.get_closest_marker("integration") is not None


@pytest.fixture(autouse=True)
def _isolate(
    request: pytest.FixtureRequest, tmp_path_factory: pytest.TempPathFactory
) -> Iterator[HttpMock | None]:
    if _is_live(request):
        yield None
        return

    mock = HttpMock()

    def handle_request(_: httpx2.HTTPTransport, req: httpx2.Request) -> httpx2.Response:
        return mock.handle(req)

    async def handle_async_request(
        _: httpx2.AsyncHTTPTransport, req: httpx2.Request
    ) -> httpx2.Response:
        await req.aread()
        return mock.handle(req)

    # Patching the default transport classes reaches every client that uses one: the
    # interim session built at import, the top-level httpx2.get/post, and any test's own.
    mp = pytest.MonkeyPatch()
    mp.setenv("HOME", str(tmp_path_factory.mktemp("home")))
    mp.setattr(httpx2.HTTPTransport, "handle_request", handle_request)
    mp.setattr(httpx2.AsyncHTTPTransport, "handle_async_request", handle_async_request)
    try:
        yield mock
    finally:
        mp.undo()
    fail_on_unmatched(mock)


@pytest.fixture(autouse=True)
def _reset_interim(request: pytest.FixtureRequest) -> Iterator[None]:
    if _is_live(request):
        yield
        return

    headers = SESSION.headers.copy()
    symbol_cache = dict(crypto.SYMBOL_TO_ID_CACHE)
    crypto.SYMBOL_TO_ID_CACHE.clear()
    try:
        yield
    finally:
        SESSION.headers = headers
        crypto.SYMBOL_TO_ID_CACHE.clear()
        crypto.SYMBOL_TO_ID_CACHE.update(symbol_cache)
        sessions.set_login_state(False)


@pytest.fixture
def http(_isolate: HttpMock | None) -> HttpMock:
    """The active suite mock: register a URL's reply, then read ``http.calls``."""
    assert _isolate is not None, "integration tests have no HTTP mock"
    return _isolate


@pytest.fixture
def logged_in() -> None:
    """Let ``@login_required`` functions run; ``_reset_interim`` logs out afterwards."""
    sessions.set_login_state(True)
