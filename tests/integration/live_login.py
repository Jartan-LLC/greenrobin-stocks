"""The live login: log a client in from the operator's stored session, or stop.

``log_in`` runs the public ``login()`` with no username or password while the terminal
prompts raise ``SessionStop``. A full login's first step is the username prompt, before any
request, so the stop means the stored session can't be renewed: the stored-session check and
the refresh grant may have been sent, and nothing after them. A session that logs in but has
no refresh token or no device token can't be renewed either, so it stops too. Any other
failure of ``login()`` propagates as it raised. Nothing here reads ``.env``, sends a password,
prompts or starts a full login.
"""

import builtins
import getpass
from typing import Final, NoReturn

from greenrobin_stocks import Client
from greenrobin_stocks._sessions.state import SessionState
from tests.integration.setup_session import SETUP_COMMAND

SETUP_MESSAGE: Final = (
    f"The stored session can't be renewed: run {SETUP_COMMAND} from the checkout root, "
    "with the owner present to approve the login in the Robinhood app."
)


class SessionStop(Exception):  # noqa: N818 -- a stop
    """The stored session can't be renewed; the message is always ``SETUP_MESSAGE``."""

    def __init__(self) -> None:
        """Build the stop with the setup message."""
        super().__init__(SETUP_MESSAGE)


def _stop(*_args: object, **_kwargs: object) -> NoReturn:
    raise SessionStop


def log_in(client: Client) -> None:
    """Log ``client`` in from its stored session, or raise ``SessionStop``.

    For the call, ``builtins.input`` and ``getpass.getpass`` raise ``SessionStop`` in the
    whole process, every thread included; both are restored when it returns or raises.

    Args:
        client: A logged-out client the caller built, storing its session.

    Raises:
        SessionStop: The stored session is absent, unusable or refused and its refresh
            failed, or it has no refresh token or no device token.
    """
    saved = builtins.input, getpass.getpass
    builtins.input, getpass.getpass = _stop, _stop
    try:
        client.login()
    finally:
        builtins.input, getpass.getpass = saved
    current = client._state.get(SessionState).current
    if (
        current is None
        or current.record.refresh_token is None
        or current.record.device_token is None
    ):
        raise SessionStop


def live_client() -> Client:
    """Build a ``Client`` at the default session location and log it in with ``log_in``.

    Returns:
        The logged-in client; the caller closes it.

    Raises:
        SessionStop: As ``log_in`` raises it; the client is closed first, as for any failure.
    """
    client = Client()
    try:
        log_in(client)
    except BaseException:
        client.close()
        raise
    return client
