"""Paginated reads: every page's items, or an exception, never a partial list."""

from collections.abc import Mapping

import httpx2

from greenrobin_stocks._core import ClientState, Routine
from greenrobin_stocks._request.entries import Answer, exchange
from greenrobin_stocks._request.errors import UnexpectedResponseError
from greenrobin_stocks._request.redaction import link_origin
from greenrobin_stocks._request.values import JSONValue, QueryParams


def paginate(  # noqa: PLR0913 -- the read's parts, each a keyword an area may pass
    state: ClientState,
    url: str,
    *,
    params: QueryParams | None = None,
    hooked: bool = True,
    headers: Mapping[str, str] | None = None,
    cursor_param: str | None = None,
) -> Routine[list[JSONValue]]:
    """Read every page from ``url`` on, following each page's ``next`` as a link or a cursor.

    By default the first request carries ``params`` and each later one goes to its link as
    given. A link is followed only to ``https`` on ``robinhood.com`` or one of its
    subdomains, and never back to a page already read, whatever the order of its query: the
    first page is ``url`` with ``params`` merged into its query, so a link to ``url`` alone
    is a different page. In cursor mode no link is followed: each later request goes to
    ``url`` again, with ``params`` and ``cursor_param`` set to the previous page's ``next``,
    and a ``next`` equal to the cursor just sent is refused. A cursor that repeats one sent
    before the last is not detected.

    Args:
        state: The client's state.
        url: The first page's URL.
        params: The first page's query parameters; in cursor mode, every page's.
        hooked: Whether the session hook runs around each page's request.
        headers: Each page's request's own headers, as ``request`` takes them.
        cursor_param: The query parameter that sends ``next`` back, for cursor mode; the
            default ``None`` follows ``next`` as a link.

    Returns:
        Every page's ``results`` items, in page order.

    Raises:
        UnexpectedResponseError: A page isn't an object with a ``results`` list, its
            ``next`` link is refused or repeats a page, or in cursor mode its ``next`` is
            neither ``None`` nor a non-empty string, or is the cursor just sent; also as
            ``request`` raises it.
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
    sent_cursor: str | None = None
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
        )
        read.add(_page(httpx2.URL(page_url).copy_merge_params(page_params or {})))
        results, after = _read_page(answer, page_url)
        items.extend(results)
        if cursor_param is None:
            link = _next_link(after, answer, page_url)
            if link is not None and _page(httpx2.URL(link)) in read:
                raise UnexpectedResponseError(
                    method="GET",
                    url=page_url,
                    status=answer.status,
                    body=answer.value,
                    detail="next link repeats a page",
                )
            page_url = link
            page_params = None
        else:
            cursor = _next_cursor(after, answer, page_url, sent=sent_cursor)
            if cursor is None:
                page_url = None
            else:
                sent_cursor = cursor
                page_params = {**(params or {}), cursor_param: cursor}
    return items


def _page(url: httpx2.URL) -> httpx2.URL:
    """Return ``url`` with its query sorted by name and no fragment, as the page it names.

    A reordered query or a fragment, which is never sent, leaves the page the same. The sort is
    stable: values given under one name keep their order, which may matter.
    """
    return url.copy_with(
        params=sorted(url.params.multi_items(), key=lambda item: item[0]), fragment=None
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


def _next_link(link: JSONValue, answer: Answer, url: str) -> str | None:
    """Return the ``next`` link to follow, if any, refusing one off Robinhood."""
    if link is None or link == "":
        return None
    if isinstance(link, str) and is_robinhood_link(link):
        return link
    raise UnexpectedResponseError(
        method="GET", url=url, status=answer.status, body=answer.value, detail=_refusal(link)
    )


def _next_cursor(cursor: JSONValue, answer: Answer, url: str, *, sent: str | None) -> str | None:
    """Return the ``next`` cursor, if any, refusing one that isn't a non-empty string.

    A cursor equal to ``sent``, the one that asked for this page, would ask for it again
    without end, so it is refused too.
    """
    if cursor is None or (isinstance(cursor, str) and cursor and cursor != sent):
        return cursor
    detail = "next cursor repeats the one sent" if cursor == sent else "next cursor refused"
    raise UnexpectedResponseError(
        method="GET", url=url, status=answer.status, body=answer.value, detail=detail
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


def _refusal(link: JSONValue) -> str:
    parsed = parsed_url(link) if isinstance(link, str) else None
    origin = None if parsed is None else link_origin(parsed)
    return "next link refused" if origin is None else f"next link to {origin} refused"
