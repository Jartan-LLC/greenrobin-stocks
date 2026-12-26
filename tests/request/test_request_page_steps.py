"""``paginate``'s per-mode steps, each driven alone: the next page, ``None``, or a refusal.

``_link_step`` follows a ``next`` link and ``_cursor_step`` sends a ``next`` cursor back to
the read's URL. Both take the same arguments, and ``paginate`` picks one before its loop.
"""

import ast
import inspect
import textwrap
from collections.abc import Callable

import httpx2
import pytest

from greenrobin_stocks import UnexpectedResponseError
from greenrobin_stocks._crypto_trading_api.routes import SIGNED_PAGE_HOST, SIGNED_PATH_PREFIX
from greenrobin_stocks._request import JSONValue, SigningInput, pagination
from greenrobin_stocks._request.entries import Answer
from greenrobin_stocks._request.pagination import _cursor_step, _link_step, _Page
from greenrobin_stocks._request.signing import SignedMode
from tests.request.support import API
from tests.support import ANSWER_CLAUSE

pytestmark = pytest.mark.unit

FIRST = f"{API}/positions/"
CURRENT = _Page(FIRST, None, httpx2.URL(FIRST))
OFFICIAL_LINK = f"https://{SIGNED_PAGE_HOST}{SIGNED_PATH_PREFIX}orders/?cursor=c2"


def never_signs(signing: SigningInput) -> dict[str, str]:
    raise AssertionError(f"a step signed {signing.method}")


SIGNED = SignedMode(signer=never_signs, host=SIGNED_PAGE_HOST, path_prefix=SIGNED_PATH_PREFIX)


def answer(after: JSONValue) -> Answer:
    return Answer(status=200, value={"results": [1], "next": after})


def link_step(after: JSONValue, *, signed: SignedMode | None = None) -> _Page | None:
    return _link_step(after, answer(after), CURRENT, httpx2.URL(FIRST), signed=signed)


def cursor_step(after: JSONValue, params: dict[str, str] | None = None) -> _Page | None:
    first = httpx2.URL(FIRST)
    return _cursor_step(
        after, answer(after), CURRENT, first, url=FIRST, params=params, cursor_param="cursor"
    )


def refusal(
    error: pytest.ExceptionInfo[UnexpectedResponseError], after: JSONValue, detail: str
) -> None:
    assert (error.value.status, error.value.body) == (200, answer(after).value)
    assert (
        str(error.value) == f"unexpected answer: GET {FIRST}, status 200: {detail}; {ANSWER_CLAUSE}"
    )


# The link step


def test_the_link_step_returns_the_link_sent_as_given_and_keyed_with_its_query_sorted():
    link = f"{API}/positions/?page_size=2&cursor=c2#top"

    following = link_step(link)

    assert following == _Page(link, None, httpx2.URL(f"{API}/positions/?cursor=c2&page_size=2"))


def test_the_link_step_of_a_signed_read_follows_a_link_on_the_modes_host_and_prefix():
    following = link_step(OFFICIAL_LINK, signed=SIGNED)

    assert following == _Page(OFFICIAL_LINK, None, httpx2.URL(OFFICIAL_LINK))


@pytest.mark.parametrize("after", [None, ""], ids=["none", "empty"])
def test_the_link_step_ends_the_read_on_no_link(after: JSONValue):
    assert link_step(after) is None


def test_the_link_step_refuses_a_link_off_robinhood_naming_its_origin():
    after = "https://example.com/positions/?cursor=c2"

    with pytest.raises(UnexpectedResponseError) as error:
        link_step(after)

    refusal(error, after, "the next link, to https://example.com, isn't one the read follows")


@pytest.mark.parametrize(
    "after", [5, True, ["x"], {"href": FIRST}], ids=["int", "bool", "list", "obj"]
)
def test_the_link_step_refuses_a_link_that_isnt_a_string(after: JSONValue):
    with pytest.raises(UnexpectedResponseError) as error:
        link_step(after)

    refusal(error, after, "the next link isn't one the read follows")


def test_the_link_step_of_a_signed_read_refuses_a_robinhood_link_off_the_modes_host():
    after = f"{API}{SIGNED_PATH_PREFIX}orders/?cursor=c2"

    with pytest.raises(UnexpectedResponseError) as error:
        link_step(after, signed=SIGNED)

    refusal(error, after, f"the next link, to {API}, isn't one the read follows")


# The cursor step


def test_the_cursor_step_returns_the_reads_url_with_its_params_and_the_cursor():
    following = cursor_step("c2", {"symbol": "AAPL"})

    assert following == _Page(
        FIRST,
        {"symbol": "AAPL", "cursor": "c2"},
        httpx2.URL(f"{FIRST}?cursor=c2&symbol=AAPL"),
    )


def test_the_cursor_step_of_a_read_without_params_sends_the_cursor_alone():
    assert cursor_step("c2") == _Page(FIRST, {"cursor": "c2"}, httpx2.URL(f"{FIRST}?cursor=c2"))


def test_the_cursor_step_ends_the_read_on_no_cursor():
    assert cursor_step(None, {"symbol": "AAPL"}) is None


@pytest.mark.parametrize(
    "after", ["", 5, True, ["c2"], {"c": "2"}], ids=["empty", "int", "bool", "list", "obj"]
)
def test_the_cursor_step_refuses_a_cursor_that_isnt_a_non_empty_string(after: JSONValue):
    with pytest.raises(UnexpectedResponseError) as error:
        cursor_step(after)

    refusal(error, after, "the next cursor isn't a non-empty string")


# One signature, picked once


def test_both_steps_take_the_same_positional_arguments():
    def positional(step: Callable[..., object]) -> list[inspect.Parameter]:
        parameters = inspect.signature(step).parameters.values()
        return [p for p in parameters if p.kind is not inspect.Parameter.KEYWORD_ONLY]

    assert positional(_link_step) == positional(_cursor_step)
    assert [p.name for p in positional(_link_step)] == ["after", "answer", "page", "first"]


def test_paginates_loop_tests_no_cursor_param():
    tree = ast.parse(textwrap.dedent(inspect.getsource(pagination.paginate)))
    loops = [node for node in ast.walk(tree) if isinstance(node, ast.While)]

    names = {node.id for loop in loops for node in ast.walk(loop) if isinstance(node, ast.Name)}

    assert len(loops) == 1
    assert "cursor_param" not in names
