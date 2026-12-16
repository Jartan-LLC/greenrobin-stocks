"""The signed next-link rule lives once: ``pagination.is_signed_link``, which ``paginate`` applies.

The official API's open orders judge their first page's link with the same predicate, so it is
importable; the official API's host and prefix are defined in ``_crypto_trading_api.routes``,
not in the generic request package.
"""

import importlib
import inspect

import httpx2
import pytest

from greenrobin_stocks import UnexpectedResponseError
from greenrobin_stocks._crypto_trading_api import order_reads, routes
from greenrobin_stocks._request import JSONValue, SigningInput, pagination
from greenrobin_stocks._request.entries import Answer
from greenrobin_stocks._request.pagination import _link_step, _Page
from greenrobin_stocks._request.signing import SignedMode
from tests.request.support import API

pytestmark = pytest.mark.unit

FIRST = f"{API}/positions/"
CURRENT = _Page(FIRST, None, httpx2.URL(FIRST))
ROUTE = "/api/v2/crypto/trading/orders/?cursor=c2"
OFFICIAL_LINK = f"https://trading.robinhood.com{ROUTE}"


def never_signs(signing: SigningInput) -> dict[str, str]:
    raise AssertionError(f"a step signed {signing.method}")


SIGNED = SignedMode(signer=never_signs, host="trading.robinhood.com", path_prefix="/api/")


def link_step(after: JSONValue) -> _Page | None:
    answer = Answer(status=200, value={"results": [1], "next": after})
    return _link_step(after, answer, CURRENT, httpx2.URL(FIRST), signed=SIGNED)


# The one predicate


def test_the_rule_is_importable_under_its_public_name_and_the_private_one_is_gone():
    assert callable(pagination.is_signed_link)
    assert not hasattr(pagination, "_is_signed_page")


@pytest.mark.parametrize(
    "link",
    [
        pytest.param(OFFICIAL_LINK, id="official"),
        pytest.param(f"https://TRADING.ROBINHOOD.COM{ROUTE}", id="upper-host"),
        pytest.param(f"https://trading.robinhood.com:443{ROUTE}", id="explicit-443"),
        pytest.param(f"HTTPS://trading.robinhood.com{ROUTE}", id="upper-scheme"),
        pytest.param(f"https://trading.robinhood.com:{ROUTE}", id="empty-port"),
        pytest.param(f"https://@trading.robinhood.com{ROUTE}", id="empty-userinfo"),
    ],
)
def test_the_rule_accepts_a_spelling_of_the_modes_origin_under_its_prefix(link: str):
    assert pagination.is_signed_link(httpx2.URL(link), SIGNED)


@pytest.mark.parametrize(
    "link",
    [
        pytest.param(f"https://api.robinhood.com{ROUTE}", id="another-robinhood-host"),
        pytest.param(f"https://example.com{ROUTE}", id="off-robinhood"),
        pytest.param(f"http://trading.robinhood.com{ROUTE}", id="plain-http"),
        pytest.param(f"https://trading.robinhood.com:8443{ROUTE}", id="another-port"),
        pytest.param(f"https://synthetic@trading.robinhood.com{ROUTE}", id="userinfo"),
        pytest.param("https://trading.robinhood.com/v2/orders/", id="outside-the-prefix"),
        pytest.param("https://trading.robinhood.com/api/%2e%2e/orders/", id="encoded-dot-dot"),
    ],
)
def test_the_rule_refuses_a_link_off_the_modes_host_prefix_or_segments(link: str):
    assert not pagination.is_signed_link(httpx2.URL(link), SIGNED)


# paginate's link step asks the one predicate


@pytest.mark.parametrize(
    ("link", "verdict"),
    [
        pytest.param("https://example.com/positions/?cursor=c2", True, id="accepted-off-host"),
        pytest.param(OFFICIAL_LINK, False, id="refused-official"),
    ],
)
def test_the_signed_link_step_asks_is_signed_link_once_and_its_verdict_decides(
    monkeypatch: pytest.MonkeyPatch, link: str, verdict: bool
):
    asked: list[tuple[httpx2.URL, SignedMode]] = []

    def spy(parsed: httpx2.URL, signed: SignedMode) -> bool:
        asked.append((parsed, signed))
        return verdict

    monkeypatch.setattr(pagination, "is_signed_link", spy)

    if verdict:
        assert link_step(link) == _Page(link, None, httpx2.URL(link))
    else:
        with pytest.raises(UnexpectedResponseError, match=r"next link to .* refused$"):
            link_step(link)
    assert asked == [(httpx2.URL(link), SIGNED)]


# The official API's host and prefix live in its own package


def test_the_request_package_no_longer_defines_the_official_host_or_prefix():
    signing = importlib.import_module("greenrobin_stocks._request.signing")

    assert not hasattr(signing, "SIGNED_PAGE_HOST")
    assert not hasattr(signing, "SIGNED_PATH_PREFIX")


def test_routes_defines_the_host_and_prefix_and_builds_the_official_host_from_them():
    assert routes.SIGNED_PAGE_HOST == "trading.robinhood.com"
    assert routes.SIGNED_PATH_PREFIX == "/api/"
    assert routes.OFFICIAL_HOST == "https://trading.robinhood.com"


def test_routes_writes_the_prefix_once_and_the_open_orders_hold_no_host_test_of_their_own():
    assert inspect.getsource(routes).count('"/api/"') == 1
    assert 'OFFICIAL_HOST + "/"' not in inspect.getsource(order_reads)
