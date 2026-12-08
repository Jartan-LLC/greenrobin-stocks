"""Read a docstring's ``Raises:`` section: each entry's text, or the exceptions it names.

``raised`` serves the names-only structural checks; ``entries`` serves the exact pins of a
safety sentence an entry states, such as "nothing is sent", and reads ``Args`` too;
``text_at`` serves a pin whose sentence stands in the docstring or in one entry.
"""

import builtins
import inspect
import re
from collections.abc import Callable

import greenrobin_stocks

# An entry of a Google-style section: its name at the section's first indent, then its text.
# The stars let an ``Args`` entry name ``*args`` or ``**kwargs``.
ENTRY = re.compile(r"^    (\*{0,2}\w+):(.*)$")


def entries(function: Callable[..., object], section: str = "Raises") -> dict[str, str]:
    """Each entry of ``function``'s ``section``, by name, its text on one line.

    Fails naming the function when its docstring has no such section.
    """
    lines = (inspect.getdoc(function) or "").splitlines()
    assert f"{section}:" in lines, f"{function.__qualname__} has no {section} section"
    found: dict[str, list[str]] = {}
    name = ""
    for line in lines[lines.index(f"{section}:") + 1 :]:
        if line and not line.startswith(" "):
            break
        entry = ENTRY.match(line)
        if entry is not None:
            name = entry.group(1)
            found[name] = [entry.group(2)]
        elif name:
            found[name].append(line)
    return {name: " ".join(" ".join(parts).split()) for name, parts in found.items()}


def text_at(function: Callable[..., object], where: str) -> str:
    """``function``'s whole docstring if ``where`` is ``"docstring"``, else its entry ``where``.

    Either comes on one line, as ``entries`` gives an entry.
    """
    if where == "docstring":
        return " ".join((inspect.getdoc(function) or "").split())
    return entries(function)[where]


def raised(function: Callable[..., object]) -> set[type[BaseException]]:
    """The exceptions ``function``'s ``Raises:`` section names, from the package or builtins."""
    return {
        getattr(greenrobin_stocks, name, None) or getattr(builtins, name)
        for name in entries(function)
    }
