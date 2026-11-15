"""Market lookups when a request fails: the exception they raise today.

Issue #6 changes how a failed request reports, and these tests change with it.
"""

from collections.abc import Callable
from typing import Any

import pytest
import responses

import greenrobin_stocks as rh
from tests.conftest import API

pytestmark = pytest.mark.unit


@pytest.mark.parametrize(
    ("call", "tag"),
    [(rh.get_top_100, "100-most-popular"), (rh.get_top_movers, "top-movers")],
    ids=["get_top_100", "get_top_movers"],
)
def test_tag_quotes_raise_type_error_when_the_tag_request_fails(
    call: Callable[[], Any], tag: str, http: responses.RequestsMock
):
    http.get(f"{API}/midlands/tags/tag/{tag}/", status=500)

    with pytest.raises(TypeError):
        call()
