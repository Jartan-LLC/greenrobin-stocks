"""What a message may say about a URL: the redacted URL, or a refused link's scheme and host.

A refusal's quoted reason (``errors.robinhood_reason``) shows what it masks as ``ID_PLACEHOLDER``
too, so a URL and a reason mark an identifier alike.
"""

from typing import Final
from urllib.parse import urlsplit, urlunsplit

import httpx2

# The library's fixed endpoint words that hold a digit: names, never identifiers.
# ``tests/request/test_redaction_words.py`` keeps the set equal to the source's URLs.
ENDPOINT_WORDS: Final = frozenset({"oauth2", "sp500", "v1", "v2"})
ID_PLACEHOLDER: Final = "{id}"


def redacted_url(url: str) -> str:
    """Return ``url`` fit for a message: no userinfo, no query string, and no IDs in its path.

    Every path segment holding a digit becomes ``{id}``: account numbers, order,
    challenge and machine IDs all carry one. The fixed endpoint words in
    ``ENDPOINT_WORDS`` (``v1``, ``v2``, ``sp500`` and ``oauth2``) are kept as they are; a
    segment is kept only when it equals one exactly, letter case included. Redacting a
    redacted URL changes nothing.
    It never raises, so a message naming the URL can always be written.

    Args:
        url: The request URL.

    Returns:
        The URL without its user name, password, query string and fragment, with those
        segments replaced; ``<unparsable URL>`` when ``urlsplit`` refuses the URL, as it
        does some that httpx2 sends.

    >>> redacted_url("https://api.robinhood.com/accounts/5QR00000/?nonzero=true")
    'https://api.robinhood.com/accounts/{id}/'
    >>> redacted_url(
    ...     "https://trading.robinhood.com/api/v1/crypto/trading/orders/"
    ...     "0b6c1d2e-3f40-4a5b-9c6d-7e8f90a1b2c3/cancel/"
    ... )
    'https://trading.robinhood.com/api/v1/crypto/trading/orders/{id}/cancel/'
    >>> redacted_url("https://user:pw@api.robinhood.com:443/markets/")
    'https://api.robinhood.com:443/markets/'
    >>> redacted_url("http://[a@c/")
    '<unparsable URL>'
    """
    try:
        parts = urlsplit(url)
    except ValueError:
        # None of it is shown: without the split, no part is known not to be the userinfo.
        return "<unparsable URL>"
    path = "/".join(
        ID_PLACEHOLDER
        if segment not in ENDPOINT_WORDS and any(c.isdigit() for c in segment)
        else segment
        for segment in parts.path.split("/")
    )
    host = parts.netloc.rpartition("@")[2]
    return urlunsplit((parts.scheme, host, path, "", ""))


def link_origin(link: httpx2.URL) -> str | None:
    """Return ``scheme://host`` of a parsed link, or ``None`` when either is empty.

    >>> link_origin(httpx2.URL("https://user@Example.COM/path/?q=1"))
    'https://example.com'
    """
    if not link.scheme or not link.host:
        return None
    return f"{link.scheme}://{link.host}"
