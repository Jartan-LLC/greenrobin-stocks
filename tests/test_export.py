"""Order exports when a request fails: the exception they raise today.

Issue #6 changes how a failed request reports, and these tests change with it.
"""

from pathlib import Path

import pytest
import responses

import greenrobin_stocks as rh
from tests.conftest import API, OPTION_ID, SYMBOL

pytestmark = pytest.mark.unit


def test_option_export_raises_type_error_when_the_instrument_request_fails(
    http: responses.RequestsMock, logged_in: None, tmp_path: Path
):
    option_url = f"{API}/options/instruments/{OPTION_ID}/"
    order = {"state": "filled", "chain_symbol": SYMBOL, "legs": [{"option": option_url}]}
    http.get(f"{API}/options/orders/", json={"results": [order], "next": None})
    http.get(option_url, status=500)

    with pytest.raises(TypeError):
        rh.export_completed_option_orders(tmp_path)
