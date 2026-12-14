"""How an area adds to the clients and the package, and the checks the result passes at import.

Each area owns one slot package, ``greenrobin_stocks._<slot>``, and writes only that package
and its ``tests/<slot>/`` tree. A slot fills the same names, which the composition
(``_clients.py``) and the package root read the same way in every slot:

- ``SyncMethods``: a mixin deriving from ``SyncCore``. ``Client`` derives from every slot's,
  in slot order. A method for both clients is written once as a routine; ``SyncMethods``
  runs it with ``self._run(...)``.
- ``AsyncMethods``: a mixin deriving from ``AsyncCore``, which ``AsyncClient`` derives from
  likewise. It holds each method's coroutine twin, with the same name and parameters,
  awaiting ``self._run(...)`` on the same routine. A method that needs a logged-in client
  carries ``requires_login`` on both twins.
- ``__all__``: the ``list[str]`` of classes the slot exports, each bound in the slot
  package: its models, its exceptions (deriving from ``GreenrobinStocksError``) and any
  other class a caller names. The root star-imports each slot and merges its ``__all__``,
  in slot order, after the root's own names.
- ``construct``: the construction hook, called once per new client with its
  ``ClientState`` (``_request``'s also with ``timeout`` and ``max_retries``, ``_sessions``'
  also with the session settings ``_sessions.SessionConstructArgs`` lists, each by keyword,
  every other slot's with the state alone), every slot's in slot order. A hook validates the
  settings it owns, raising ``TypeError`` or ``ValueError`` naming the parameter, and
  registers its slot's state class with its defaults (``state.register``). It touches only
  its own slot's state and sends nothing. A slot with nothing to set leaves the body empty.
- ``CLIENT_DOC``: a section added to both clients' docstrings, the slots' sections in slot
  order, or ``""``. ``_request`` also fills ``TIMEOUT_DOC`` and ``MAX_RETRIES_DOC``,
  the details of the constructors' ``timeout`` and ``max_retries`` entries.

A slot imports ``_core``, its own submodules and other slots' private routines; never
``_clients`` or the package root.

A package binds the names it takes from its own modules in one of two forms, which type
checkers and ruff's F401 read as an explicit re-export. A single name is re-imported with a
redundant alias, ``from module import name as name``. A package composed from parts, a slot
from its sub-packages or the package root from the slots, takes each part's exports through a
star import (``# noqa: F403``) and merges the part's ``__all__`` into its own
(``__all__ += part.__all__``), so each ``__all__`` bounds what its star import binds. A module
using either form points here rather than restating it.

At import, ``check_members`` refuses a name two mixins of one client define, or a mixin and
the core base or the client itself, and ``check_exports`` refuses a name exported twice, a
name in ``REMOVED_NAMES``, a listed name the slot doesn't bind, and a function: the package
exports classes only, and its API lives on ``Client`` and ``AsyncClient``. Each refusal
raises ``TypeError`` naming the name; ``RemovedNameError`` is what the package root raises
when a caller asks for a name in ``REMOVED_NAMES``.
"""

import inspect
from collections.abc import Iterable, Mapping, Sequence

from greenrobin_stocks._core.removed import REMOVED_NAMES


class _Plain:
    probe: int


class _Slotted:
    __slots__ = ()
    probe: int


# What Python puts in a class's namespace on its own, on every supported version.
_STANDARD = (
    frozenset(vars(_Plain))
    | frozenset(vars(_Slotted))
    | {
        "__module__",
        "__qualname__",
        "__doc__",
        "__dict__",
        "__weakref__",
        "__slots__",
        "__annotations__",
        "__annotate__",
        "__annotate_func__",
        "__annotations_cache__",
        "__orig_bases__",
        "__parameters__",
        "__type_params__",
        "__firstlineno__",
        "__static_attributes__",
    }
)


def _members(cls: type) -> set[str]:
    return set(vars(cls)) - _STANDARD


def _owner(cls: type) -> str:
    return f"{cls.__module__}.{cls.__qualname__}"


def check_members(client: type, base: type, mixins: Sequence[type]) -> None:
    """Check that no name, public or private, is defined twice across a client's parts.

    Args:
        client: The composed client class; its own namespace counts as one owner.
        base: The core base the client derives from; each class of its MRO but ``object``
            counts as one owner.
        mixins: The slots' mixins the client derives from.

    Raises:
        TypeError: Naming the client, the first name defined in two mixins, or in a mixin
            and the base or the client, and both owners.
    """
    others = [cls for cls in base.__mro__ if cls is not object] + [client]
    for index, mixin in enumerate(mixins):
        members = _members(mixin)
        for other in [*mixins[index + 1 :], *others]:
            clashes = members & _members(other)
            if clashes:
                name = min(clashes)
                msg = (
                    f"{_owner(client)}: {name!r} is defined by both {_owner(mixin)} "
                    f"and {_owner(other)}"
                )
                raise TypeError(msg)


def check_exports(groups: Iterable[tuple[str, Mapping[str, object], Sequence[str]]]) -> None:
    """Check exported names, each group's against the others'.

    Args:
        groups: ``(owner, namespace, names)`` per exporter: who exports (named in errors),
            the namespace the names are bound in, and the names it exports.

    Raises:
        TypeError: Naming the first name that is exported twice (with both owners), is in
            ``REMOVED_NAMES``, isn't bound in its namespace, or is bound to a function.
    """
    owners: dict[str, str] = {}
    for owner, namespace, names in groups:
        for name in names:
            if name in owners:
                msg = f"{name!r} is exported twice, by {owners[name]} and by {owner}"
                raise TypeError(msg)
            if name in REMOVED_NAMES:
                msg = f"{owner} exports {name!r}, a 3.4.16 name that 4.0.0 removed"
                raise TypeError(msg)
            if name not in namespace:
                msg = f"{owner} exports {name!r}, which it does not bind"
                raise TypeError(msg)
            if inspect.isroutine(namespace[name]):
                msg = f"{owner} exports {name!r}, a function; the package exports no functions"
                raise TypeError(msg)
            owners[name] = owner
