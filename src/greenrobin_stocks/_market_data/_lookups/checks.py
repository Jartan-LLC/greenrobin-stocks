"""Checks on the URLs and ids a caller passes, made before anything is sent.

A URL argument must lead to an instrument on a Robinhood host, so the session's
``Authorization`` header never reaches another host. Each refusal names the argument and
the rule broken, never the value. ``instrument_id_of_url`` reads an answer's instrument URL
by the same path rule.
"""

import re

import httpx2

_HEX = "[0-9a-fA-F]"
_ID = f"{_HEX}{{8}}-{_HEX}{{4}}-{_HEX}{{4}}-{_HEX}{{4}}-{_HEX}{{12}}"
_ID_PATTERN = re.compile(_ID)
_INSTRUMENT_PATH = re.compile(f"/instruments/({_ID})/?")


def is_robinhood_url(url: httpx2.URL) -> bool:
    """Say whether ``url`` is ``https`` on ``robinhood.com`` or one of its subdomains.

    The rule pagination applies to a ``next`` link, on the host as httpx2 parses it.

    Args:
        url: The parsed URL.

    Returns:
        Whether the URL may be sent the session's headers.
    """
    return url.scheme == "https" and (
        url.host == "robinhood.com" or url.host.endswith(".robinhood.com")
    )


def check_instrument_url(value: object, *, argument: str = "url") -> str:
    """Check that ``value`` is an instrument URL on a Robinhood host.

    Args:
        value: The caller's URL.
        argument: The argument's name, for the error messages.

    Returns:
        The URL as given.

    Raises:
        TypeError: ``value`` isn't a ``str``.
        ValueError: ``value`` doesn't parse, isn't ``https`` on a Robinhood host, has no
            ``/instruments/<id>/`` path, or has a query or fragment.
    """
    if not isinstance(value, str):
        msg = f"{argument} must be a str, not {type(value).__name__}"
        raise TypeError(msg)
    url = _parsed(value)
    if url is None:
        # Raised outside the except block, so httpx2's error isn't its context.
        msg = f"{argument} is not a valid URL"
        raise ValueError(msg)
    if not is_robinhood_url(url):
        msg = f"{argument} must be an https URL on robinhood.com or a subdomain"
        raise ValueError(msg)
    if not _INSTRUMENT_PATH.fullmatch(url.path):
        msg = f"{argument} must have the path /instruments/<id>/"
        raise ValueError(msg)
    if url.query or url.fragment:
        msg = f"{argument} must have no query or fragment"
        raise ValueError(msg)
    return value


def instrument_id_of_url(value: object) -> str | None:
    """Read the instrument id from an instrument URL in Robinhood's answer.

    Args:
        value: The answer's value, such as a record's ``instrument``.

    Returns:
        The id lower-cased, or ``None`` when ``value`` isn't a ``str`` that parses with the
        path ``/instruments/<id>/``.
    """
    if not isinstance(value, str):
        return None
    url = _parsed(value)
    match = None if url is None else _INSTRUMENT_PATH.fullmatch(url.path)
    return None if match is None else match.group(1).lower()


def _parsed(value: str) -> httpx2.URL | None:
    try:
        return httpx2.URL(value)
    except httpx2.InvalidURL:
        return None


def check_instrument_id(value: object, *, argument: str) -> str:
    """Check that ``value`` is an instrument id: 8-4-4-4-12 hexadecimal digits, either case.

    Args:
        value: The caller's id.
        argument: The argument's name, for the error messages.

    Returns:
        The id lower-cased, the form sent and matched.

    Raises:
        TypeError: ``value`` isn't a ``str``.
        ValueError: ``value`` isn't in that form.
    """
    if not isinstance(value, str):
        msg = f"{argument} must be a str, not {type(value).__name__}"
        raise TypeError(msg)
    if not _ID_PATTERN.fullmatch(value):
        msg = f"{argument} must be an instrument id (8-4-4-4-12 hexadecimal digits)"
        raise ValueError(msg)
    return value.lower()
