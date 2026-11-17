"""Holds the interim session, the login flag and the login guard."""

from collections.abc import Callable
from functools import wraps
from typing import ParamSpec, TypeVar

import httpx2

from greenrobin_stocks._core.headers import DEFAULT_HEADERS

# Keeps track on if the user is logged in or not.
LOGGED_IN = False
# The session every interim request goes through. It follows redirects and sets no
# timeout of its own, as 3.4.16's session did.
SESSION = httpx2.Client(follow_redirects=True, timeout=None, headers=DEFAULT_HEADERS)


_P = ParamSpec("_P")
_R = TypeVar("_R")


def login_required(func: Callable[_P, _R]) -> Callable[_P, _R]:
    """Decorates a function that needs a logged-in session.

    Args:
        func: The function to wrap.

    Returns:
        The wrapped function. Calling it before a login raises ``Exception``.
    """

    @wraps(func)
    def login_wrapper(*args: _P.args, **kwargs: _P.kwargs) -> _R:
        if not LOGGED_IN:
            raise Exception(f"{func.__name__} can only be called when logged in")
        return func(*args, **kwargs)

    return login_wrapper
