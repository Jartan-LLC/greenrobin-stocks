"""A logged exception's traceback carries text its record's message does not.

A query string in an httpx2 error reaches the formatted log through the traceback alone, so
a no-leak check has to read the formatted text, not each record's message.
"""

import logging

import httpx2
import pytest

from tests.conftest import API, HttpMock

pytestmark = pytest.mark.unit

QUERY = "query-secret-0008"


@pytest.fixture(autouse=True)
def capture_all_levels(caplog: pytest.LogCaptureFixture) -> None:
    """Capture every level."""
    caplog.set_level(logging.DEBUG, logger="greenrobin_stocks")


def test_the_check_sees_exception_text_in_tracebacks(
    http: HttpMock, caplog: pytest.LogCaptureFixture
):
    url = f"{API}/accounts/?secret={QUERY}"
    http.get(url, status=404)
    with pytest.raises(httpx2.HTTPStatusError) as error:
        httpx2.get(url, timeout=1).raise_for_status()

    logging.getLogger("greenrobin_stocks.test_logging").error("failed", exc_info=error.value)

    assert QUERY in caplog.text
    assert QUERY not in caplog.records[0].getMessage()
