"""The decode scope: for one client call, each answer's float leaves paired with exact twins.

A JSON number with a fraction or an exponent decodes as a ``float``, which keeps about 15
significant digits. Inside a scope, the answer decode reads the same body a second time with
each such number as an exact ``Decimal`` and pairs each ``float`` leaf with its twin here, so a
model's number field can read every digit while the value the routines, ``.raw`` and the raw
requests see keeps plain ``float`` leaves.

Each driver opens a scope around one client call, so the pairs live for that call only. The
scope is a context variable: each thread, and each asyncio task, has its own, so concurrent
calls never share one, and a call made inside another uses the outer one. The pairs hold
answer numbers in memory for the call; they are never logged and no returned object refers to
them.
"""

import contextlib
import contextvars
from collections.abc import Generator
from decimal import Decimal

# id(leaf) -> (leaf, twin). The leaf is held so its id can't be reused while the scope is open.
_Registry = dict[int, tuple[float, Decimal]]

_open_registry: contextvars.ContextVar[_Registry | None] = contextvars.ContextVar(
    "greenrobin_stocks_decode_scope", default=None
)


@contextlib.contextmanager
def decode_scope() -> Generator[None, None, None]:
    """Open a scope for one client call, or keep the one already open.

    The scope this opens is closed however the block ends; a scope that was already open stays
    open after it, with its pairs.
    """
    if _open_registry.get() is not None:
        yield
        return
    token = _open_registry.set({})
    try:
        yield
    finally:
        _open_registry.reset(token)


def is_open() -> bool:
    """Return whether a scope is open in the current context."""
    return _open_registry.get() is not None


def pair(leaf: float, twin: Decimal) -> None:
    """Pair ``leaf`` with its exact ``twin`` in the open scope; do nothing when none is open."""
    registry = _open_registry.get()
    if registry is not None:
        registry[id(leaf)] = (leaf, twin)


def twin_of(leaf: float) -> Decimal | None:
    """Return the twin paired with this very ``leaf`` object, or ``None`` when it has none."""
    registry = _open_registry.get()
    if registry is None:
        return None
    entry = registry.get(id(leaf))
    if entry is None or entry[0] is not leaf:
        return None
    return entry[1]
