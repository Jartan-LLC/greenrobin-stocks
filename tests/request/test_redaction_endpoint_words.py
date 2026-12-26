"""The redacted URL keeps the fixed endpoint words and still hides every id beside them.

``redacted_url`` shows ``v1``, ``v2``, ``sp500`` and ``oauth2`` as they are and every other
path segment holding a digit as ``{id}``. The URLs are the library's endpoint shapes with
synthetic ids; the end-to-end case reads the URL a refused request names in its exception,
its message and its DEBUG record.
"""

import logging

import pytest

from greenrobin_stocks import Client, RequestRefusedError
from greenrobin_stocks._core import ClientState, Routine
from greenrobin_stocks._request import JSONValue, request
from greenrobin_stocks._request.redaction import ENDPOINT_WORDS, redacted_url
from tests.conftest import HttpMock
from tests.harness import HarnessRun
from tests.request.support import ACCOUNT_NUMBER, API, REFUSAL, SAID, run_built

pytestmark = pytest.mark.unit

TRADING = "https://trading.robinhood.com"
ORDER_ID = "0b6c1d2e-3f40-4a5b-9c6d-7e8f90a1b2c3"
IDS = f"{ORDER_ID}/{ACCOUNT_NUMBER}"

# Each kept word in an endpoint shape the library sends, shown as is.
KEPT = [
    pytest.param(f"{TRADING}/api/v1/crypto/trading/orders/", id="v1"),
    pytest.param(f"{TRADING}/api/v2/crypto/trading/orders/", id="v2"),
    pytest.param(f"{API}/midlands/movers/sp500/", id="sp500"),
    pytest.param(f"{API}/oauth2/token/", id="oauth2"),
]

# The same shapes with an order id and an account number beside the word.
BESIDE = [
    pytest.param(
        f"{TRADING}/api/v1/crypto/trading/orders/{IDS}/cancel/",
        f"{TRADING}/api/v1/crypto/trading/orders/{{id}}/{{id}}/cancel/",
        id="v1",
    ),
    pytest.param(
        f"{TRADING}/api/v2/{IDS}/crypto/trading/orders/",
        f"{TRADING}/api/v2/{{id}}/{{id}}/crypto/trading/orders/",
        id="v2",
    ),
    pytest.param(
        f"{API}/midlands/movers/sp500/{IDS}/",
        f"{API}/midlands/movers/sp500/{{id}}/{{id}}/",
        id="sp500",
    ),
    pytest.param(
        f"{API}/{IDS}/oauth2/token/",
        f"{API}/{{id}}/{{id}}/oauth2/token/",
        id="oauth2",
    ),
]

# Segments that look like a kept word but aren't one, each in a kept word's place.
NEAR_MISSES = [
    pytest.param(
        f"{TRADING}/api/v10/crypto/trading/orders/",
        f"{TRADING}/api/{{id}}/crypto/trading/orders/",
        id="v10",
    ),
    pytest.param(
        f"{TRADING}/api/V1/crypto/trading/orders/",
        f"{TRADING}/api/{{id}}/crypto/trading/orders/",
        id="V1",
    ),
    pytest.param(f"{API}/oauth2x/token/", f"{API}/{{id}}/token/", id="oauth2x"),
    pytest.param(f"{API}/midlands/movers/sp5000/", f"{API}/midlands/movers/{{id}}/", id="sp5000"),
    pytest.param(
        f"{TRADING}/api/%76%31/crypto/trading/orders/",
        f"{TRADING}/api/{{id}}/crypto/trading/orders/",
        id="percent-encoded-v1",
    ),
]


def test_the_kept_words_are_the_four_endpoint_words():
    assert frozenset({"v1", "v2", "sp500", "oauth2"}) == ENDPOINT_WORDS


@pytest.mark.parametrize("url", KEPT)
def test_each_kept_word_is_shown_as_is(url: str):
    assert redacted_url(url) == url


@pytest.mark.parametrize(("url", "shown"), BESIDE)
def test_an_id_and_an_account_number_beside_a_kept_word_are_still_redacted(url: str, shown: str):
    assert redacted_url(url) == shown
    assert ORDER_ID not in redacted_url(url)
    assert ACCOUNT_NUMBER not in redacted_url(url)


@pytest.mark.parametrize(("url", "shown"), NEAR_MISSES)
def test_a_segment_only_like_a_kept_word_is_redacted(url: str, shown: str):
    assert redacted_url(url) == shown


@pytest.mark.parametrize("url", KEPT)
def test_redacting_a_kept_word_url_twice_changes_nothing(url: str):
    assert redacted_url(redacted_url(url)) == redacted_url(url)


@pytest.mark.parametrize(("url", "shown"), BESIDE + NEAR_MISSES)
def test_redacting_a_redacted_url_changes_nothing(url: str, shown: str):
    assert redacted_url(redacted_url(url)) == shown


# End to end: a refused request names the word in its exception, message and record


def test_a_refused_request_shows_the_kept_word_and_hides_the_ids(
    caplog: pytest.LogCaptureFixture, harness_run: HarnessRun, client: Client, http: HttpMock
):
    asked = f"{TRADING}/api/v1/crypto/trading/orders/{IDS}/"
    shown = f"{TRADING}/api/v1/crypto/trading/orders/{{id}}/{{id}}/"
    http.get(asked, status=404, json=REFUSAL)
    caplog.set_level(logging.DEBUG, logger="greenrobin_stocks")

    def make(state: ClientState) -> Routine[JSONValue]:
        return request(state, "GET", asked)

    with pytest.raises(RequestRefusedError) as raised:
        run_built(harness_run.kind, make, own=True)

    assert raised.value.url == shown
    assert str(raised.value) == f"Robinhood refused: GET {shown}, status 404{SAID}"
    records = [
        (r.levelname, r.getMessage())
        for r in caplog.records
        if r.name == "greenrobin_stocks._request.attempt"
    ]
    assert records == [("DEBUG", f"Sent GET {shown}: status 404")]
