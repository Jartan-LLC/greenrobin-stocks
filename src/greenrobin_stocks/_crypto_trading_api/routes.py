"""The official Crypto Trading API's host, and the rules a path passes before a request is signed.

Every signed entry point in ``signed`` runs a caller's path through ``checked_path`` before the
keys are read or anything is sent: these rules are what keep the keys and their signature on the
official host.

Package-private: in no ``__all__``.
"""

import string
from typing import NewType

import httpx2

# The official API's host, the only one a signed read's ``next`` link is followed to.
SIGNED_PAGE_HOST = "trading.robinhood.com"
# The path prefix of every official API operation, and of every signed ``next`` link followed.
# Without its leading slash a path would join onto the host name, sending the keys elsewhere.
SIGNED_PATH_PREFIX = "/api/"

OFFICIAL_HOST = f"https://{SIGNED_PAGE_HOST}"

# The only characters a route may hold, before its query. With no '%' among them, no encoding
# reaches a server that may decode it into a separator, a path parameter or a '.' segment.
_ROUTE_CHARACTERS = frozenset(string.ascii_letters + string.digits + "-._~/")

# A URL on OFFICIAL_HOST whose path passed checked_path. Only checked_url makes one, so pyright
# refuses a URL that skipped the check where a signed send takes it.
CheckedUrl = NewType("CheckedUrl", str)


def checked_path(path: object) -> str:
    r"""Return ``path`` once it is an official API path that stays under ``/api/`` when sent.

    The rules, in order: a ``str``; starting ``/api/``; visible ASCII with no ``#``; holding
    only ASCII letters, digits, ``-``, ``.``, ``_``, ``~`` and ``/`` before its ``?``, so no
    percent-encoding there; no ``.`` or ``..`` segment before its ``?``; and still starting
    ``/api/`` once httpx2 builds it on ``OFFICIAL_HOST``. No message holds the path: its query
    may hold an account number. The rules run on a plain ``str`` copy of ``path``, which is what
    is returned, so callers send that copy and a subclass's own methods take no part.

    Raises:
        TypeError: ``path`` isn't a ``str``.
        ValueError: ``path`` breaks another rule.
    """
    if not isinstance(path, str):
        msg = f"path must be a str, not {type(path).__name__}"
        raise TypeError(msg)
    # A plain copy: a subclass's own methods could show the checks other text than is sent.
    path = str.__str__(path)
    if not path.startswith(SIGNED_PATH_PREFIX):
        msg = "path must be the official API's path, starting /api/"
        raise ValueError(msg)
    if not all("!" <= char <= "~" and char != "#" for char in path):
        msg = "path must be visible ASCII with no '#'"
        raise ValueError(msg)
    route = path.partition("?")[0]
    if not _ROUTE_CHARACTERS.issuperset(route):
        msg = "path must hold only ASCII letters, digits, '-', '.', '_', '~' and '/' before its '?'"
        raise ValueError(msg)
    if any(segment in {".", ".."} for segment in route.split("/")):
        msg = "path must have no '.' or '..' segment"
        raise ValueError(msg)
    # The rules above are what httpx2 normalizes today; this catches one a later httpx2 adds.
    try:
        built = httpx2.URL(OFFICIAL_HOST + path).raw_path
    except httpx2.InvalidURL:
        msg = "path can't be built into a URL"
        raise ValueError(msg) from None
    if not built.startswith(SIGNED_PATH_PREFIX.encode("ascii")):
        msg = "path must still start /api/ once normalized"
        raise ValueError(msg)
    return path


def checked_url(path: object) -> CheckedUrl:
    """Return ``OFFICIAL_HOST`` plus ``path``, once ``checked_path`` passes ``path``.

    Raises:
        TypeError: As ``checked_path`` raises it.
        ValueError: As ``checked_path`` raises it.
    """
    return CheckedUrl(OFFICIAL_HOST + checked_path(path))
