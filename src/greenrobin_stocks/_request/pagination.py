"""Paginated reads: every page's items, or an exception, never a partial list."""

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from functools import partial
from typing import TypeAlias

import httpx2

from greenrobin_stocks._core import ClientState, Routine
from greenrobin_stocks._request.entries import Answer, exchange
from greenrobin_stocks._request.errors import UnexpectedResponseError
from greenrobin_stocks._request.hosts import is_robinhood_url, parsed_url
from greenrobin_stocks._request.redaction import link_origin
from greenrobin_stocks._request.signing import SignedMode
from greenrobin_stocks._request.values import JSONValue, QueryParams


def paginate(  # noqa: PLR0913 -- the read's parts, each a keyword an area may pass
    state: ClientState,
    url: str,
    *,
    params: QueryParams | None = None,
    hooked: bool = True,
    headers: Mapping[str, str] | None = None,
    cursor_param: str | None = None,
    signed: SignedMode | None = None,
) -> Routine[list[JSONValue]]:
    """Read every page from ``url`` on, following each page's ``next`` as a link or a cursor.

    As a link (the default), ``next`` is followed only to a URL ``is_robinhood_url`` accepts
    (``https`` on ``robinhood.com`` or one of its subdomains, on the default port), for a
    signed read only to one on the mode's host under its path prefix, with no ``.`` or ``..``
    segment and no userinfo, and never back to a page already read, whatever the order of its
    query. As a cursor (``cursor_param`` given), each later request goes to ``url`` again with
    ``params`` and ``cursor_param`` set to the previous page's ``next``. A signed read
    (``signed`` given) signs each page's request over its own path and query. Raises what
    ``exchange`` raises, for any page.

    Args:
        state: The client's state.
        url: The first page's URL.
        params: The first page's query parameters; in cursor mode, every page's.
        hooked: Whether the session hook runs around each page's request.
        headers: Each page's request's own headers, as ``request`` takes them.
        cursor_param: The query parameter that sends ``next`` back, for cursor mode; the
            default ``None`` follows ``next`` as a link.
        signed: The signed mode of each page's request, as ``exchange`` takes it; ``None``,
            the default, reads with the client's login.

    Returns:
        Every page's ``results`` items, in page order.

    Raises:
        UnexpectedResponseError: A page isn't an object with a ``results`` list, its
            ``next`` link is refused, its ``next`` link or cursor would ask again for a page
            already read, or in cursor mode its ``next`` is neither ``None`` nor a non-empty
            string.
    """
    step: _Step
    if cursor_param is None:
        kind = "link"
        step = partial(_link_step, signed=signed)
    else:
        kind = "cursor"
        step = partial(_cursor_step, url=url, params=params, cursor_param=cursor_param)
    items: list[JSONValue] = []
    read: set[httpx2.URL] = set()
    first: httpx2.URL | None = None
    following: _Page | None = None
    page_url, page_params = url, params
    while True:
        answer = yield from exchange(
            state,
            "GET",
            page_url,
            params=page_params,
            json=None,
            data=None,
            hooked=hooked,
            headers=headers,
            signed=signed,
        )
        if first is None:
            # Parsed once its page is answered: a URL httpx2 can't parse has raised in exchange.
            first = httpx2.URL(url)
        page = _Page(url, params, _key(first, params)) if following is None else following
        read.add(page.key)
        results, after = _read_page(answer, page.url)
        items.extend(results)
        following = step(after, answer, page, first)
        if following is None:
            return items
        if following.key in read:
            raise UnexpectedResponseError(
                method="GET",
                url=page.url,
                status=answer.status,
                body=answer.value,
                detail=f"the next {kind} leads back to a page already read",
            )
        page_url, page_params = following.url, following.params


@dataclass(frozen=True)
class _Page:
    """A page to read: the URL sent as given, its params, and the page they name (``_key``)."""

    url: str
    params: QueryParams | None
    key: httpx2.URL


def _key(url: httpx2.URL, params: QueryParams | None) -> httpx2.URL:
    """Return ``url`` with ``params`` merged, its query sorted by name and no fragment.

    That is the page a request to ``url`` with ``params`` names: a reordered query or a
    fragment, which is never sent, leaves the page the same. The sort is stable: values given
    under one name keep their order, which may matter.
    """
    merged = url.copy_merge_params(params or {})
    return merged.copy_with(
        params=sorted(merged.params.multi_items(), key=lambda item: item[0]), fragment=None
    )


def _read_page(answer: Answer, url: str) -> tuple[list[JSONValue], JSONValue]:
    """Return a page's items and its ``next``, refusing a page without a ``results`` list."""
    page = answer.value
    if not isinstance(page, dict) or not isinstance(results := page.get("results"), list):
        raise UnexpectedResponseError(
            method="GET",
            url=url,
            status=answer.status,
            body=page,
            detail="the page has no results list",
        )
    return results, page.get("next")


# A paging mode's step: from the page just read to the next one, or ``None`` at the end.
_Step: TypeAlias = Callable[[JSONValue, Answer, _Page, httpx2.URL], _Page | None]


def _link_step(
    after: JSONValue, answer: Answer, page: _Page, first: httpx2.URL, *, signed: SignedMode | None
) -> _Page | None:
    """Return the page the ``next`` link names, if any, refusing one off Robinhood.

    A signed read's link is refused unless it is on the mode's host under its path prefix.
    The link is parsed once, for the rule, the refusal's origin and the page's key; the page
    is sent to the link as given. ``first`` is unused: a link names its whole page.
    """
    del first
    if after is None or after == "":
        return None
    parsed = parsed_url(after) if isinstance(after, str) else None
    if (
        isinstance(after, str)
        and parsed is not None
        and (is_robinhood_url(parsed) if signed is None else is_signed_link(parsed, signed))
    ):
        return _Page(after, None, _key(parsed, None))
    raise UnexpectedResponseError(
        method="GET", url=page.url, status=answer.status, body=answer.value, detail=_refusal(parsed)
    )


def _cursor_step(  # noqa: PLR0913 -- the step's four arguments, then the mode's three
    after: JSONValue,
    answer: Answer,
    page: _Page,
    first: httpx2.URL,
    *,
    url: str,
    params: QueryParams | None,
    cursor_param: str,
) -> _Page | None:
    """Return the read's ``url`` again with ``params`` and the ``next`` cursor, if any.

    A cursor that isn't a non-empty string is refused. The page is keyed on ``first``, the
    read's ``url`` already parsed.
    """
    if after is None:
        return None
    if not isinstance(after, str) or not after:
        raise UnexpectedResponseError(
            method="GET",
            url=page.url,
            status=answer.status,
            body=answer.value,
            detail="the next cursor isn't a non-empty string",
        )
    cursor_params = {**(params or {}), cursor_param: after}
    return _Page(url, cursor_params, _key(first, cursor_params))


def is_signed_link(parsed: httpx2.URL, signed: SignedMode) -> bool:
    """Return whether a signed read follows the ``next`` link ``parsed`` under ``signed``.

    The rule every signed read's links pass: a URL ``is_robinhood_url`` accepts, on the
    mode's host, whose path starts with its prefix, with no ``.`` or ``..`` segment and no
    userinfo. ``paginate`` applies it to each signed page's link; the official API's open
    orders apply it to the link of the first page they read alone.
    """
    return (
        is_robinhood_url(parsed)
        and parsed.host == signed.host
        # httpx2 removes literal dot segments; one left was percent-encoded, which a server
        # may still resolve out of the prefix.
        and parsed.path.startswith(signed.path_prefix)
        and not {".", ".."} & set(parsed.path.split("/"))
        # httpx2 turns a URL's userinfo into an Authorization header when auth is off.
        and not parsed.userinfo
    )


def _refusal(parsed: httpx2.URL | None) -> str:
    origin = None if parsed is None else link_origin(parsed)
    if origin is None:
        return "the next link isn't one the read follows"
    # A port link is named with its port, so it doesn't read as the plain host refused.
    port = "" if parsed is None or parsed.port is None else f":{parsed.port}"
    return f"the next link, to {origin}{port}, isn't one the read follows"
