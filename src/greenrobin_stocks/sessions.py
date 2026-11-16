"""Sets the login state and the session's headers."""

import greenrobin_stocks.globals as interim
from greenrobin_stocks.globals import SESSION


def set_login_state(logged_in: bool) -> None:
    """Sets the login state that ``login_required`` checks.

    Args:
        logged_in: True once a login succeeds, False after a logout.
    """
    interim.LOGGED_IN = logged_in


def update_session(key: str, value: str | None) -> None:
    """Sets a header on the session that every request uses.

    Args:
        key: The name of the header to add or update.
        value: The header's value, or None to remove the header.
    """
    if value is None:
        SESSION.headers.pop(key, None)
    else:
        SESSION.headers[key] = value
