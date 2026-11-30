"""Read a docstring section's entries with their text, for the order tests' exact pins.

``tests.docstring_raises.raised`` reads entry names only; the stock and option order tests also
pin the sentence an entry ends with, such as "nothing is sent", and check the ``Args`` names.
"""

import inspect
import re
from collections.abc import Callable

# An entry of a Google-style section: its name at the section's first indent, then its text.
ENTRY = re.compile(r"^    (\*{0,2}\w+):(.*)$")


def entries(function: Callable[..., object], section: str = "Raises") -> dict[str, str]:
    """Each entry of ``function``'s ``section``, by name, its text on one line."""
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
