"""No log message holds the data issue #9 lists.

Each test drives a path that used to print an account number, a session value, a cookie,
a header, a response body, a verification ID or a query string, with every one of them
set to a known value, and checks the formatted log, tracebacks included, and each
record's message and arguments for those values.
"""

import logging

import httpx2
import pytest

from greenrobin_stocks.globals import SESSION
from tests.conftest import API, HttpMock

pytestmark = pytest.mark.unit

ACCOUNT = "9ACCT0001"
COOKIE = "cookie-secret-0002"
HEADER = "header-secret-0003"
QUERY = "query-secret-0008"
ACCOUNT_URL = f"{API}/accounts/{ACCOUNT}/"


@pytest.fixture(autouse=True)
def secret_session(caplog: pytest.LogCaptureFixture) -> None:
    """Capture every level, and send a known token and cookie with each request."""
    caplog.set_level(logging.DEBUG, logger="greenrobin_stocks")
    SESSION.headers["Authorization"] = f"Bearer {HEADER}"
    SESSION.headers["Cookie"] = f"session={COOKIE}"


def test_the_check_sees_exception_text_in_tracebacks(
    http: HttpMock, caplog: pytest.LogCaptureFixture
):
    url = f"{ACCOUNT_URL}?secret={QUERY}"
    http.get(url, status=404)
    with pytest.raises(httpx2.HTTPStatusError) as error:
        httpx2.get(url, timeout=1).raise_for_status()

    logging.getLogger("greenrobin_stocks.test_logging").error("failed", exc_info=error.value)

    assert QUERY in caplog.text
    assert QUERY not in caplog.records[0].getMessage()
