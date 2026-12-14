"""The Robinhood host rule, the one URL rule of the request path, and the parsing before it.

``parsed_url`` and ``is_robinhood_link`` parse a URL given as text as httpx2 does, so the rule
checks the URL httpx2 would send to.
"""

import httpx2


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
    """Say whether ``url`` is ``https`` on ``robinhood.com`` or a subdomain, on the default port.

    httpx2 reads an explicit ``:443`` on an ``https`` URL as no port, so ``:443`` is accepted
    and any other port refused.

    The one rule for where the session's ``Authorization`` header, or a request's body, may
    go: the ``next`` links ``paginate`` follows, the redirect hops ``send_following`` would
    send a POST, PATCH or DELETE body on, and the URLs areas take from a caller are all
    checked by it.

    Args:
        url: The URL, as httpx2 parses it.

    Returns:
        Whether the URL may be sent the session's headers.
    """
    return (
        url.scheme == "https"
        and url.port is None
        and (url.host == "robinhood.com" or url.host.endswith(".robinhood.com"))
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
