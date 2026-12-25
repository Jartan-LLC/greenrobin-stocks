"""Read a class docstring's ``Attributes:`` section."""

import inspect
import itertools
import re


def attribute_entries(cls: type) -> list[tuple[str, str]]:
    """Each ``Attributes:`` entry of ``cls``'s docstring, in order, its continuation lines joined.

    The section ends at the first line that isn't indented. A list rather than a dict, so a
    name entered twice shows twice.
    """
    section = (inspect.getdoc(cls) or "").partition("\nAttributes:\n")[2]
    lines = itertools.takewhile(lambda line: not line or line.startswith(" "), section.split("\n"))
    found = re.findall(r"^    (\w+): (.*(?:\n {8}.*)*)", "\n".join(lines), re.MULTILINE)
    return [(name, " ".join(text.split())) for name, text in found]
