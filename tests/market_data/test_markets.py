"""Market lookups when a request fails: the exception they raise today.

Issue #6 changes how a failed request reports, and these tests change with it.
"""

from collections.abc import Callable
from typing import Any

import pytest

from greenrobin_stocks import markets
from tests.conftest import API, HttpMock

pytestmark = pytest.mark.unit


@pytest.mark.parametrize(
    ("call", "tag"),
    [(markets.get_top_100, "100-most-popular"), (markets.get_top_movers, "top-movers")],
    ids=["get_top_100", "get_top_movers"],
)
def test_tag_quotes_raise_type_error_when_the_tag_request_fails(
    call: Callable[[], Any], tag: str, http: HttpMock
):
    http.get(f"{API}/midlands/tags/tag/{tag}/", status=500)

    with pytest.raises(TypeError):
        call()
