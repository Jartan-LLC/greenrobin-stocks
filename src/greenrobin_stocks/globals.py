"""Holds the interim session, the login flag and the login guard."""

from collections.abc import Callable
from functools import wraps
from typing import ParamSpec, TypeVar

from requests import Session

# Keeps track on if the user is logged in or not.
LOGGED_IN = False
# The session object for making get and post requests.
SESSION = Session()
SESSION.headers.update(
    {
        "Accept": "*/*",
        "Accept-Encoding": "gzip,deflate,br",
        "Accept-Language": "en-US,en;q=1",
        "Content-Type": "application/json",
        "X-Robinhood-API-Version": "1.431.4",
        "Origin": "https://robinhood.com",
        "Referer": "https://robinhood.com/",
        "Connection": "keep-alive",
        "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
    }
)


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
