"""``paginate`` parses each ``next`` link once, and a cursor read's ``url`` once.

The one parse of a link serves the URL rule, a refusal's origin and the repeat-page key, and
the link is sent as received. Each case runs on both clients, on a client built for the case,
with ``pagination.parsed_url`` and pagination's own ``httpx2.URL`` replaced by recorders that
parse as before.
"""

from types import SimpleNamespace
from typing import Any

import httpx2
import pytest

from greenrobin_stocks import Client, UnexpectedResponseError
from greenrobin_stocks._core import ClientState, Routine
from greenrobin_stocks._crypto_trading_api.routes import SIGNED_PAGE_HOST, SIGNED_PATH_PREFIX
from greenrobin_stocks._request import JSONValue, SigningInput, paginate, pagination
from greenrobin_stocks._request.signing import SignedMode
from tests.conftest import HttpMock
from tests.harness import HarnessRun
from tests.request.support import API, OTHER_HOST, assert_unchained, run_built
from tests.support import ANSWER_CLAUSE

pytestmark = pytest.mark.unit

OFFICIAL = f"https://{SIGNED_PAGE_HOST}"
CURSOR_URL = f"{API}/synthetic-cursor-pages/"
FILTER = {"contractType": "OUTRIGHT"}


def sign(signing: SigningInput) -> dict[str, str]:
    return {"x-api-key": "rh-api-synthetic", "x-signature": f"sig-{signing.method}"}


SIGNED = SignedMode(signer=sign, host=SIGNED_PAGE_HOST, path_prefix=SIGNED_PATH_PREFIX)
# Each read's host and mode: the client's login on api, or signed on the official API's host.
MODES = [pytest.param(API, None, id="unsigned"), pytest.param(OFFICIAL, SIGNED, id="signed")]


class Parses:
    """Each string ``paginate`` passes to ``parsed_url`` and to its own ``httpx2.URL``."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self.parsed: list[str] = []
        self.built: list[str] = []
        parse_as_before = pagination.parsed_url

        def parse(value: str) -> httpx2.URL | None:
            self.parsed.append(value)
            return parse_as_before(value)

        def build(url: str | httpx2.URL = "", **kwargs: Any) -> httpx2.URL:
            self.built.append(str(url))
            return httpx2.URL(url, **kwargs)

        monkeypatch.setattr(pagination, "parsed_url", parse)
        # Only URL: any other httpx2 name pagination reads fails the case.
        monkeypatch.setattr(pagination, "httpx2", SimpleNamespace(URL=build))


@pytest.fixture
def parses(monkeypatch: pytest.MonkeyPatch) -> Parses:
    return Parses(monkeypatch)


def page(items: list[JSONValue], link: JSONValue) -> dict[str, JSONValue]:
    return {"results": items, "next": link}


def read(
    kind: str, url: str, *, signed: SignedMode | None, cursor_param: str | None = None
) -> list[JSONValue]:
    params = FILTER if cursor_param else None

    def make(state: ClientState) -> Routine[list[JSONValue]]:
        return paginate(state, url, params=params, cursor_param=cursor_param, signed=signed)

    return run_built(kind, make, own=True)


def refused(kind: str, url: str, *, signed: SignedMode | None) -> UnexpectedResponseError:
    with pytest.raises(UnexpectedResponseError) as raised:
        read(kind, url, signed=signed)
    assert_unchained(raised.value)
    return raised.value


@pytest.mark.parametrize(("host", "signed"), MODES)
def test_each_next_link_of_a_three_page_read_is_parsed_once_and_sent_as_received(  # noqa: PLR0913, PLR0917 -- pytest fixtures and parameters
    harness_run: HarnessRun,
    client: Client,
    http: HttpMock,
    parses: Parses,
    host: str,
    signed: SignedMode | None,
):
    first = f"{host}/api/synthetic-pages/"
    # Its query out of the order the repeat key sorts it in, so sending the key would show.
    second = f"{host}/api/synthetic-pages/?size=two&cursor=second"
    third = f"{host}/api/synthetic-pages/?cursor=third"
    http.get(first, json=page([1], second))
    http.get(second, json=page([2], third))
    http.get(third, json=page([3], None))

    assert read(harness_run.kind, first, signed=signed) == [1, 2, 3]

    assert parses.parsed == [second, third]
    assert not {second, third} & set(parses.built)
    assert [str(call.request.url) for call in http.calls] == [first, second, third]


@pytest.mark.parametrize(("host", "signed"), MODES)
def test_a_refused_link_is_parsed_once_and_named_by_its_origin(  # noqa: PLR0913, PLR0917 -- pytest fixtures and parameters
    harness_run: HarnessRun,
    client: Client,
    http: HttpMock,
    parses: Parses,
    host: str,
    signed: SignedMode | None,
):
    first = f"{host}/api/synthetic-pages/"
    link = f"{OTHER_HOST}/api/synthetic-pages/?cursor=hidden"
    http.get(first, json=page([1], link))

    exc = refused(harness_run.kind, first, signed=signed)

    assert (
        str(exc)
        == f"unexpected answer: GET {first}, status 200: the next link, to {OTHER_HOST}, isn't one the read follows; {ANSWER_CLAUSE}"
    )
    assert parses.parsed == [link]
    assert link not in parses.built
    assert len(http.calls) == 1


@pytest.mark.parametrize(("host", "signed"), MODES)
def test_an_unparsable_link_is_parsed_once_and_refused_without_an_origin(  # noqa: PLR0913, PLR0917 -- pytest fixtures and parameters
    harness_run: HarnessRun,
    client: Client,
    http: HttpMock,
    parses: Parses,
    host: str,
    signed: SignedMode | None,
):
    first = f"{host}/api/synthetic-pages/"
    link = "https://[::1/api/synthetic-pages/"
    http.get(first, json=page([1], link))

    exc = refused(harness_run.kind, first, signed=signed)

    assert (
        str(exc)
        == f"unexpected answer: GET {first}, status 200: the next link isn't one the read follows; {ANSWER_CLAUSE}"
    )
    assert parses.parsed == [link]
    assert link not in parses.built
    assert len(http.calls) == 1


@pytest.mark.parametrize(("host", "signed"), MODES)
def test_a_link_repeating_a_page_is_parsed_once_and_refused(  # noqa: PLR0913, PLR0917 -- pytest fixtures and parameters
    harness_run: HarnessRun,
    client: Client,
    http: HttpMock,
    parses: Parses,
    host: str,
    signed: SignedMode | None,
):
    first = f"{host}/api/synthetic-pages/"
    second = f"{host}/api/synthetic-pages/?cursor=second&size=two"
    # The second page again, its query reordered.
    again = f"{host}/api/synthetic-pages/?size=two&cursor=second"
    http.get(first, json=page([1], second))
    http.get(second, json=page([2], again))

    exc = refused(harness_run.kind, first, signed=signed)

    assert (
        str(exc)
        == f"unexpected answer: GET {first}, status 200: the next link leads back to a page already read; {ANSWER_CLAUSE}"
    )
    assert parses.parsed == [second, again]
    assert not {second, again} & set(parses.built)
    assert len(http.calls) == 2


def test_a_three_page_cursor_read_parses_its_url_once(
    harness_run: HarnessRun, client: Client, http: HttpMock, parses: Parses
):
    http.get(CURSOR_URL, query=FILTER, json=page([1], "c2"))
    http.get(CURSOR_URL, query={**FILTER, "cursor": "c2"}, json=page([2], "c3"))
    http.get(CURSOR_URL, query={**FILTER, "cursor": "c3"}, json=page([3], None))

    assert read(harness_run.kind, CURSOR_URL, signed=None, cursor_param="cursor") == [1, 2, 3]

    assert [*parses.parsed, *parses.built] == [CURSOR_URL]
    assert len(http.calls) == 3
