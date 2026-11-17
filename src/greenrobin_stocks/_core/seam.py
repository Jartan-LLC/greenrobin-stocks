"""How an area adds to the package's exports, and the check the exports pass at import.

An area exports a class by binding it in its slot package and listing its name in that
slot's ``__all__``; the package root merges every slot's ``__all__`` after its own names.
At import, ``check_exports`` refuses a name exported twice, a name 3.4.16 exported (each now
raises ``RemovedNameError``), a listed name the slot doesn't bind, and a function: the
package exports classes only, and its API lives on ``Client`` and ``AsyncClient``.
"""

import inspect
from collections.abc import Iterable, Mapping, Sequence

from greenrobin_stocks._core.removed import REMOVED_NAMES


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
