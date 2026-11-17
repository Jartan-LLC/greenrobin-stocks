"""The request path's slot: its per-client settings, construction hook and doc fragments.

For now the hook only records ``timeout`` as given; the request path (CAP-003) replaces its
body and the fragments with the default, validation and limits it applies.
"""

from dataclasses import dataclass

from greenrobin_stocks._core import ClientState

# Completes the ``timeout`` entry of both constructors' docstrings.
TIMEOUT_DOC = ""
# Completes both client classes' docstrings, as their last paragraph.
CLIENT_DOC = ""


@dataclass
class RequestSettings:
    """One client's request settings.

    Attributes:
        timeout: The ``timeout`` the client was built with, or ``OMITTED`` if left out.
    """

    timeout: float


def construct(state: ClientState, timeout: float) -> None:
    """Register a new client's request settings; the constructor calls it once.

    Args:
        state: The new client's state.
        timeout: The constructor's ``timeout``, as given, ``OMITTED`` included.
    """
    state.register(RequestSettings(timeout))
