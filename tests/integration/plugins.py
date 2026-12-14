"""Plugin discovery: a package's modules, each declaring a tuple of one kind.

The live suite's case registry and the final-gate tool's product steps both collect their
declarations this way: :func:`package_modules` imports every module of a package in name
order, and :func:`declared` reads one module's tuple, refusing it with the caller's error.
"""

import importlib
import pkgutil
from types import ModuleType
from typing import TypeVar, cast

_T = TypeVar("_T")


def package_modules(package: ModuleType) -> list[ModuleType]:
    """Import every module of ``package``, in module name order.

    Args:
        package: The package whose modules to import.

    Returns:
        The imported modules, sorted by name.
    """
    names = sorted(info.name for info in pkgutil.iter_modules(package.__path__))
    return [importlib.import_module(f"{package.__name__}.{name}") for name in names]


def declared(
    module: ModuleType, name: str, kind: type[_T], error: type[Exception]
) -> tuple[_T, ...]:
    """Return ``module``'s ``name`` tuple, whose every item must be a ``kind``.

    Args:
        module: The module that declares the tuple.
        name: The module attribute holding it.
        kind: The type each item must be.
        error: The exception class raised when the declaration is wrong.

    Returns:
        The declared tuple.

    Raises:
        Exception: An ``error``, naming the module, ``name`` and ``kind``, when the module
            declares no ``name``, declares something other than a tuple, or a tuple holding
            an item that isn't a ``kind``.
    """
    value: object = getattr(module, name, None)
    items = cast("tuple[object, ...]", value) if isinstance(value, tuple) else None
    if items is None or not all(isinstance(item, kind) for item in items):
        raise error(f"{module.__name__} declares no {name} tuple of {kind.__name__}")
    return cast("tuple[_T, ...]", items)
