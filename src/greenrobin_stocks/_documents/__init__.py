"""The documents package: documents, watchlists and CSV export.

This slot adds to ``Client``, ``AsyncClient`` and the package exports from this package
only. It fills the five names every slot has, which the composition
(``_clients.py``) and the package root read the same way in each slot:

- ``SyncMethods``: ``Client``'s methods from this slot.
- ``AsyncMethods``: ``AsyncClient``'s methods, each a coroutine with the name and the
  parameters of its ``SyncMethods`` twin.
- ``__all__``: the classes this slot exports from ``greenrobin_stocks`` (models,
  exceptions deriving from ``GreenrobinStocksError``, any other class), each bound here.
- ``construct``: called once with each new client's state, to set up this slot's part.
- ``CLIENT_DOC``: a section added to both clients' docstrings, or ``""``.

``greenrobin_stocks._core.seam`` states the rules each name follows.

The slot is composed from three sub-packages, each with its own mixins and ``__all__``:
``_account_documents`` (the document list and downloads), ``_watchlists`` (watchlist reads
and edits) and ``_export`` (the CSV export). This module is their only composition: the
mixins derive from the three sub-packages' mixins in that order, and ``__all__`` merges their
lists in the same order. Importing fails, naming the member or class, when two sub-packages
define the same member, a sub-package defines a member the core base has, or two
sub-packages export the same class.
``_paths`` holds the input checks the sub-packages share: a non-empty text, and the directory
and file names the downloads and the export save under;
``_keys`` reads the fields the filtered reads, the watchlist name match and the export
decide on, so each builds only the records it keeps.
"""

from greenrobin_stocks._core import (
    AsyncCore,
    ClientState,
    SyncCore,
    check_exports,
    check_members,
)
from greenrobin_stocks._documents import _account_documents, _export, _watchlists

# Each sub-package's exports, through these star imports (F403) and the merges below:
# static forms a type checker reads.
from greenrobin_stocks._documents._account_documents import *  # noqa: F403
from greenrobin_stocks._documents._export import *  # noqa: F403
from greenrobin_stocks._documents._watchlists import *  # noqa: F403

__all__: list[str] = []
__all__ += _account_documents.__all__
__all__ += _watchlists.__all__
__all__ += _export.__all__

# Added to both clients' docstrings, in slot order.
CLIENT_DOC = ""


class SyncMethods(_account_documents.SyncMethods, _watchlists.SyncMethods, _export.SyncMethods):
    """The documents methods on ``Client``."""


class AsyncMethods(_account_documents.AsyncMethods, _watchlists.AsyncMethods, _export.AsyncMethods):
    """The documents methods on ``AsyncClient``, as coroutines."""


def construct(state: ClientState) -> None:
    """Set up this slot's part of a new client; its constructor calls this once.

    Args:
        state: The new client's state.
    """


check_members(
    SyncMethods,
    SyncCore,
    [_account_documents.SyncMethods, _watchlists.SyncMethods, _export.SyncMethods],
)
check_members(
    AsyncMethods,
    AsyncCore,
    [_account_documents.AsyncMethods, _watchlists.AsyncMethods, _export.AsyncMethods],
)
check_exports(
    (sub.__name__, vars(sub), sub.__all__) for sub in (_account_documents, _watchlists, _export)
)
