"""Paginated reads: every page's items, or an exception, never a partial list."""

from collections.abc import Mapping

import httpx2

from greenrobin_stocks._core import ClientState, Routine
from greenrobin_stocks._request.entries import Answer, exchange
from greenrobin_stocks._request.errors import UnexpectedResponseError
from greenrobin_stocks._request.redaction import link_origin
from greenrobin_stocks._request.signing import SIGNED_PAGE_HOST, Signer
from greenrobin_stocks._request.values import JSONValue, QueryParams


def paginate(  # noqa: PLR0913 -- the read's parts, each a keyword an area may pass
    state: ClientState,
    url: str,
    *,
    params: QueryParams | None = None,
    hooked: bool = True,
    headers: Mapping[str, str] | None = None,
    cursor_param: str | None = None,
    signer: Signer | None = None,
) -> Routine[list[JSONValue]]:
    """Read every page from ``url`` on, following each page's ``next`` as a link or a cursor.

    By default the first request carries ``params`` and each later one goes to its link as
    given. A link is followed only to ``https`` on ``robinhood.com`` or one of its
    subdomains, and never back to a page already read, whatever the order of its query: the
    first page is ``url`` with ``params`` merged into its query, so a link to ``url`` alone
    is a different page. In cursor mode no link is followed: each later request goes to
    ``url`` again, with ``params`` and ``cursor_param`` set to the previous page's ``next``,
    and a ``next`` that would ask again for a page already read is refused. The two modes
    run in one loop because they share the set of pages read and its repeat refusal.

    A signed read (``signer`` given) sends each page as ``request`` sends a signed request,
    each signed over its own path and query; its ``next`` link is followed only to
    ``SIGNED_PAGE_HOST`` over https on the default port, with no userinfo, and any other is
    refused before another request is sent.

    Args:
        state: The client's state.
        url: The first page's URL.
        params: The first page's query parameters; in cursor mode, every page's.
        hooked: Whether the session hook runs around each page's request.
        headers: Each page's request's own headers, as ``request`` takes them.
        cursor_param: The query parameter that sends ``next`` back, for cursor mode; the
            default ``None`` follows ``next`` as a link.
        signer: Signs each page's request, as ``request`` takes it; ``None``, the default,
            reads with the client's login.

    Returns:
        Every page's ``results`` items, in page order.

    Raises:
        UnexpectedResponseError: A page isn't an object with a ``results`` list, its
            ``next`` link is refused, its ``next`` link or cursor would ask again for a page
            already read, or in cursor mode its ``next`` is neither ``None`` nor a non-empty
            string; also as ``request`` raises it.
        RetryLaterError: As ``request`` raises it, for any page.
        RequestRefusedError: As ``request`` raises it, for any page.
        RequestTimeoutError: As ``request`` raises it, for any page.
        ConnectionFailedError: As ``request`` raises it, for any page.
        httpx2.InvalidURL: As ``request`` raises it.
        ValueError: As ``request`` raises it; nothing is sent.
    """
    items: list[JSONValue] = []
    read: set[httpx2.URL] = set()
    page_url: str | None = url
    page_params = params
    while page_url is not None:
        answer = yield from exchange(
            state,
            "GET",
            page_url,
            params=page_params,
            json=None,
            data=None,
            hooked=hooked,
            headers=headers,
            signer=signer,
        )
        read.add(_page(page_url, page_params))
        results, after = _read_page(answer, page_url)
        items.extend(results)
        if cursor_param is None:
            kind = "link"
            following = _next_link(after, answer, page_url, signed=signer is not None)
            following_params = None
        else:
            kind = "cursor"
            cursor = _next_cursor(after, answer, page_url)
            following = None if cursor is None else url
            following_params = None if cursor is None else {**(params or {}), cursor_param: cursor}
        if following is not None and _page(following, following_params) in read:
            raise UnexpectedResponseError(
                method="GET",
                url=page_url,
                status=answer.status,
                body=answer.value,
                detail=f"next {kind} repeats a page",
            )
        page_url = following
        page_params = following_params
    return items


def _page(url: str, params: QueryParams | None) -> httpx2.URL:
    """Return ``url`` with ``params`` merged, its query sorted by name and no fragment.

    That is the page a request to ``url`` with ``params`` names: a reordered query or a
    fragment, which is never sent, leaves the page the same. The sort is stable: values given
    under one name keep their order, which may matter.
    """
    merged = httpx2.URL(url).copy_merge_params(params or {})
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
            detail="page has no results list",
        )
    return results, page.get("next")


def _next_link(link: JSONValue, answer: Answer, url: str, *, signed: bool) -> str | None:
    """Return the ``next`` link to follow, if any, refusing one off Robinhood.

    A signed read's link is refused unless it is on the official API's host.
    """
    if link is None or link == "":
        return None
    allowed = _is_signed_page_host if signed else is_robinhood_link
    if isinstance(link, str) and allowed(link):
        return link
    raise UnexpectedResponseError(
        method="GET", url=url, status=answer.status, body=answer.value, detail=_refusal(link)
    )


def _next_cursor(cursor: JSONValue, answer: Answer, url: str) -> str | None:
    """Return the ``next`` cursor, if any, refusing one that isn't a non-empty string."""
    if cursor is None or (isinstance(cursor, str) and cursor):
        return cursor
    raise UnexpectedResponseError(
        method="GET", url=url, status=answer.status, body=answer.value, detail="next cursor refused"
    )


def parsed_url(value: str) -> httpx2.URL | None:
    """Parse ``value`` as httpx2 does, for ``is_robinhood_url`` to check.

    Args:
        value: The URL as a string.

    Returns:
        The parsed URL, or ``None`` when httpx2 can't parse it.
    """
    try:
        return httpx2.URL(value)
    except httpx2.InvalidURL:
        return None


def is_robinhood_url(url: httpx2.URL) -> bool:
    """Say whether ``url`` is ``https`` on ``robinhood.com`` or one of its subdomains.

    The one rule for where the session's ``Authorization`` header may go: the ``next``
    links followed here and the URLs areas take from a caller are both checked by it.

    Args:
        url: The URL, as httpx2 parses it.

    Returns:
        Whether the URL may be sent the session's headers.
    """
    return url.scheme == "https" and (
        url.host == "robinhood.com" or url.host.endswith(".robinhood.com")
    )


def is_robinhood_link(link: str) -> bool:
    """Say whether ``link``, parsed as httpx2 parses it, is a URL ``is_robinhood_url`` accepts.

    Args:
        link: The URL as a string.

    Returns:
        Whether httpx2 can parse it and it may be sent the session's headers.
    """
    parsed = parsed_url(link)
    return parsed is not None and is_robinhood_url(parsed)


def _is_signed_page_host(link: str) -> bool:
    parsed = parsed_url(link)
    return (
        parsed is not None
        and parsed.scheme == "https"
        and parsed.host == SIGNED_PAGE_HOST
        and parsed.port is None
        # httpx2 turns a URL's userinfo into an Authorization header when auth is off.
        and not parsed.userinfo
    )


def _refusal(link: JSONValue) -> str:
    parsed = parsed_url(link) if isinstance(link, str) else None
    origin = None if parsed is None else link_origin(parsed)
    return "next link refused" if origin is None else f"next link to {origin} refused"
