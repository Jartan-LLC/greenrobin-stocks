"""Read the exceptions a docstring's ``Raises:`` section names, by entry name only."""

import builtins
import inspect
import re
from collections.abc import Callable

import greenrobin_stocks

# An entry of a Google-style section: its name at the section's first indent.
ENTRY = re.compile(r"^    (\w+):")


def raised(function: Callable[..., object]) -> set[type[BaseException]]:
    """The exceptions ``function``'s ``Raises:`` section names, from the package or builtins."""
    lines = (inspect.getdoc(function) or "").splitlines()
    assert "Raises:" in lines, f"{function.__qualname__} has no Raises section"
    names: list[str] = []
    for line in lines[lines.index("Raises:") + 1 :]:
        if line and not line.startswith(" "):
            break
        entry = ENTRY.match(line)
        if entry is not None:
            names.append(entry.group(1))
    return {getattr(greenrobin_stocks, name, None) or getattr(builtins, name) for name in names}
