"""The Robinhood host rule, and the parsing the request layer does before it checks a link."""

import httpx2
import pytest

from greenrobin_stocks import _request
from greenrobin_stocks._market_data._lookups import checks
from greenrobin_stocks._request import attempt, hosts, is_robinhood_url, pagination, parsed_url

pytestmark = pytest.mark.unit

# Page-link hosts refused, then followed.
REFUSED_HOSTS = [
    "http://api.robinhood.com/",
    "https://example.com/",
    "https://robinhood.com.example.com/",
    "https://evilrobinhood.com/",
    "https://api.robinhood.com@example.com/",
    "https://api.robinhood.com:8443/",
    "https://api.robinhood.com:80/",
]
ACCEPTED_HOSTS = [
    "https://robinhood.com/",
    "https://api.robinhood.com/",
    "https://nummus.robinhood.com/",
    # https's default port, which httpx2 reads as no port.
    "https://api.robinhood.com:443/",
]


@pytest.mark.parametrize("origin", REFUSED_HOSTS)
def test_a_link_off_robinhoods_https_hosts_is_refused(origin: str):
    assert not is_robinhood_url(httpx2.URL(f"{origin}path/?cursor=c"))


@pytest.mark.parametrize("origin", ACCEPTED_HOSTS)
def test_a_link_on_robinhoods_https_hosts_is_accepted(origin: str):
    assert is_robinhood_url(httpx2.URL(f"{origin}path/?cursor=c"))


def test_the_url_checks_pagination_and_the_redirect_hops_share_one_host_rule():
    assert vars(checks)["is_robinhood_url"] is hosts.is_robinhood_url
    assert _request.is_robinhood_url is hosts.is_robinhood_url
    assert vars(pagination)["is_robinhood_url"] is hosts.is_robinhood_url
    assert vars(attempt)["is_robinhood_url"] is hosts.is_robinhood_url


@pytest.mark.parametrize("origin", ACCEPTED_HOSTS)
def test_a_url_httpx2_can_parse_is_returned_as_httpx2_parses_it(origin: str):
    value = f"{origin}path/?cursor=c"

    assert parsed_url(value) == httpx2.URL(value)


@pytest.mark.parametrize(
    "value",
    ["https://api.robinhood.com:abc/instruments/", "https://[::1/"],
    ids=["non-numeric-port", "unclosed-ipv6-host"],
)
def test_a_url_httpx2_refuses_reads_as_none_without_raising(value: str):
    with pytest.raises(httpx2.InvalidURL):
        httpx2.URL(value)

    assert parsed_url(value) is None
