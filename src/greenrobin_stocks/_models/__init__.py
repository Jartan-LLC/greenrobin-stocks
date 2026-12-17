"""The models package: the model base, field conversion and the shared money model.

It adds to ``Client``, ``AsyncClient`` and the package exports from this package only. It fills
the slot names ``SyncMethods``, ``AsyncMethods``, ``__all__``, ``construct`` and ``CLIENT_DOC``
by the contract ``greenrobin_stocks._core.seam`` states.
"""

from greenrobin_stocks._core import AsyncCore, ClientState, SyncCore
from greenrobin_stocks._models.errors import UnreadableFieldError
from greenrobin_stocks._models.money import Money

# Ordered, not sorted: Money comes last, so no export listed before it moves.
__all__: list[str] = ["UnreadableFieldError", "Money"]  # noqa: RUF022

CLIENT_DOC = ""


class SyncMethods(SyncCore):
    """The models' methods on ``Client``."""


class AsyncMethods(AsyncCore):
    """The models' methods on ``AsyncClient``, as coroutines."""


def construct(state: ClientState) -> None:
    """Set up this slot's part of a new client; its constructor calls this once.

    Args:
        state: The new client's state.
    """
