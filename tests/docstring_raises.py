"""Read a docstring's ``Raises:`` section: each entry's text, or the exceptions it names.

``raised`` serves the names-only structural checks; ``entries`` serves the exact pins of a
safety sentence an entry states, such as "nothing is sent", and reads ``Args`` too;
``text_at`` serves a pin whose sentence stands in the docstring or in one entry. The
``PLACEMENT_`` entries are the account entries every order placement's ``Raises:`` states,
pinned by each placement family's docstring tests.
"""

import builtins
import inspect
import re
from collections.abc import Callable

import greenrobin_stocks

# An entry of a Google-style section: its name at the section's first indent, then its text.
# The stars let an ``Args`` entry name ``*args`` or ``**kwargs``.
ENTRY = re.compile(r"^    (\*{0,2}\w+):(.*)$")

# The sentence each placement's ValueError entry ends with, and its other two entries whole.
PLACEMENT_UNLISTED_NUMBER = (
    "``account_number`` isn't one of the listed accounts, or matches two of them only when "
    "letter case is ignored; no order is sent."
)
PLACEMENT_UNEXPECTED_RESPONSE = (
    "A read before the order's POST answered with something other than what was asked for, "
    "such as a page of the account listing that isn't a page of results or links off "
    "Robinhood's hosts; no order is sent. After the POST, a reply that can't be read as an "
    "order, or holds no order id, raises it too, and the order may have been placed: see "
    "``RequestFailedError``."
)
PLACEMENT_UNREADABLE_FIELD = (
    "A read before the order's POST answered with a value a field can't read, such as an "
    "account listing entry that isn't a JSON object, an ``is_default`` that can't be read "
    "(without ``account_number``), an ``account_number`` that isn't a string (given "
    "``account_number``), or an account with no URL, no number, or a number that isn't ASCII "
    "letters and digits; no order is sent."
)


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
