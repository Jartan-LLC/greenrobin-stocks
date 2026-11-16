"""Suite-wide isolation for the unit tests and the doctests under src/.

Every test not marked ``integration`` runs with HOME in a temporary directory, no
real network, and the package's module-level state put back afterwards. The live
tests opt out entirely: they log in once per class and reuse the real stored session.
"""

from collections.abc import Iterator

import pytest
import requests
import responses

from greenrobin_stocks import crypto, sessions
from greenrobin_stocks.globals import SESSION


@pytest.fixture(autouse=True)
def _isolate(
    request: pytest.FixtureRequest, tmp_path_factory: pytest.TempPathFactory
) -> Iterator[responses.RequestsMock | None]:
    if request.node.get_closest_marker("integration"):
        yield None
        return

    mp = pytest.MonkeyPatch()
    mp.setenv("HOME", str(tmp_path_factory.mktemp("home")))
    headers = SESSION.headers.copy()
    symbol_cache = dict(crypto.SYMBOL_TO_ID_CACHE)
    crypto.SYMBOL_TO_ID_CACHE.clear()
    mock = responses.RequestsMock(assert_all_requests_are_fired=False)
    mock.start()
    try:
        yield mock
    finally:
        # request_post catches every exception, the ConnectionError for an unmocked
        # URL included, so an unmocked request is failed here instead of passing.
        unmatched = [
            f"{c.request.method} {c.request.url}"
            for c in mock.calls
            if isinstance(c.response, requests.ConnectionError)
        ]
        mock.stop()
        mock.reset()
        mp.undo()
        SESSION.headers = headers
        crypto.SYMBOL_TO_ID_CACHE.clear()
        crypto.SYMBOL_TO_ID_CACHE.update(symbol_cache)
        sessions.set_login_state(False)
    if unmatched:
        pytest.fail("unmocked request(s): " + ", ".join(unmatched), pytrace=False)


@pytest.fixture
def http(_isolate: responses.RequestsMock | None) -> responses.RequestsMock:
    """The active ``responses`` mock: register a URL's reply, then read ``http.calls``."""
    assert _isolate is not None, "integration tests have no HTTP mock"
    return _isolate


@pytest.fixture
def logged_in() -> None:
    """Let ``@login_required`` functions run; the root fixture logs out afterwards."""
    sessions.set_login_state(True)
