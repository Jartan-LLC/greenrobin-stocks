"""Checks on the URLs and ids a caller passes, made before anything is sent.

A URL argument must lead to an instrument on a Robinhood host, using ``is_robinhood_url``
from the request package, so the session's ``Authorization`` header never reaches another
host. Each refusal names the argument and the rule broken, never the value, and a
``ValueError`` ends by saying the value isn't shown. The value is withheld because it may be
private: a URL can be an account's, or carry a query, a user name or a password, and an
account number, which records such as positions hold beside an id, is easy to pass for one and
fails the id rule.
``instrument_id_of_url`` reads an answer's instrument URL by the same
``/instruments/<id>/`` rule.
"""

import re

from greenrobin_stocks._models.base import ID_REGEX
from greenrobin_stocks._request import is_robinhood_url, parsed_url

# The models' id form, so a checked id and one an id field read are the same kind of value.
_ID_PATTERN = re.compile(ID_REGEX)
_INSTRUMENT_PATH = re.compile(f"/instruments/({ID_REGEX})/?")
_NOT_SHOWN = "the value isn't shown"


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
            ``/instruments/<id>/`` path, or has a query, fragment, user name or password.
    """
    if not isinstance(value, str):
        msg = f"{argument} must be a str, not {type(value).__name__}"
        raise TypeError(msg)
    url = parsed_url(value)
    if url is None:
        msg = f"{argument} must be a valid URL; {_NOT_SHOWN}"
        raise ValueError(msg)
    if not is_robinhood_url(url):
        msg = f"{argument} must be an https URL on robinhood.com or a subdomain; {_NOT_SHOWN}"
        raise ValueError(msg)
    if not _INSTRUMENT_PATH.fullmatch(url.path):
        msg = f"{argument} must have the path /instruments/<id>/; {_NOT_SHOWN}"
        raise ValueError(msg)
    # Read from the string: httpx2 parses a bare "?" or "#" as an empty query or fragment.
    if "?" in value or "#" in value:
        msg = f"{argument} must have no query or fragment; {_NOT_SHOWN}"
        raise ValueError(msg)
    if url.userinfo:
        msg = f"{argument} must have no user name or password; {_NOT_SHOWN}"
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
    url = parsed_url(value)
    match = None if url is None else _INSTRUMENT_PATH.fullmatch(url.path)
    return None if match is None else match.group(1).lower()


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
        msg = f"{argument} must be an instrument id, 8-4-4-4-12 hexadecimal digits; {_NOT_SHOWN}"
        raise ValueError(msg)
    return value.lower()
