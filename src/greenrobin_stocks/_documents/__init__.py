"""The documents slot: the account documents and the watchlists.

It composes its sub-packages ``_account_documents`` and ``_watchlists``, in that order, into
the slot names ``greenrobin_stocks._core.seam`` describes: ``SyncMethods``, ``AsyncMethods``,
``__all__``, ``construct`` and ``CLIENT_DOC``.
"""

from greenrobin_stocks._core import (
    AsyncCore,
    ClientState,
    SyncCore,
    check_exports,
    check_members,
)
from greenrobin_stocks._documents import _account_documents, _watchlists
from greenrobin_stocks._documents._account_documents import *  # noqa: F403
from greenrobin_stocks._documents._watchlists import *  # noqa: F403

__all__: list[str] = []
__all__ += _account_documents.__all__
__all__ += _watchlists.__all__

CLIENT_DOC = ""


class SyncMethods(_account_documents.SyncMethods, _watchlists.SyncMethods):
    """The documents methods on ``Client``."""


class AsyncMethods(_account_documents.AsyncMethods, _watchlists.AsyncMethods):
    """The documents methods on ``AsyncClient``, as coroutines."""


def construct(state: ClientState) -> None:
    """Set up this slot's part of a new client; its constructor calls this once.

    Args:
        state: The new client's state.
    """


check_members(
    SyncMethods,
    SyncCore,
    [_account_documents.SyncMethods, _watchlists.SyncMethods],
)
check_members(
    AsyncMethods,
    AsyncCore,
    [_account_documents.AsyncMethods, _watchlists.AsyncMethods],
)
check_exports((sub.__name__, vars(sub), sub.__all__) for sub in (_account_documents, _watchlists))
