"""Checks of the error-handling page against the package.

Each check takes the page's ``Walk`` and reads only its lines outside fences, so a test can
give it a planted page. A check returns its breaches; an empty result means the page holds.

The claims the code can falsify are checked, and no phrase is pinned: every exported
exception has an entry naming a direct base; every level-3 heading names an exported
exception or a built-in or unexported one the page lists; every ``project:#greenrobin_stocks``
target names an exported name and, for a member, a member of it; and every attribute an entry
says its exception carries or holds is one of that class.

An attribute claim, inside one level-3 entry, is either the backticked lower-case names of an
"It carries ..." clause, up to its ``;`` or ``.``, or a run of backticked lower-case names
joined by ``, `` or `` and `` and followed by "hold" or "holds".
"""

import dataclasses
import inspect
import re
from collections.abc import Iterator, Mapping

import greenrobin_stocks
from tests.examples.runner import Walk

PAGE_PATH = "tests/examples/pages/error-handling.md"

NOT_EXPORTED: Mapping[str, type[BaseException]] = {
    "TypeError": TypeError,
    "ValueError": ValueError,
    "OSError": OSError,
    "FileNotFoundError": FileNotFoundError,
    "PermissionError": PermissionError,
    "IsADirectoryError": IsADirectoryError,
    "EOFError": EOFError,
    "RuntimeError": RuntimeError,
    "UnicodeEncodeError": UnicodeEncodeError,
    "AttributeError": AttributeError,
    "StopIteration": StopIteration,
    "StopAsyncIteration": StopAsyncIteration,
}
"""The exceptions the page has an entry for that the package doesn't export."""

# An entry opens with its linked class name, then the base it derives from.
_STATED_BASE = re.compile(
    r"\[`(?P<name>\w+)`\]\(project:#greenrobin_stocks\.(?P=name)\)\s+derives\s+from\s+`(?P<base>\w+)`"
)
_TARGET = re.compile(r"project:#greenrobin_stocks\.([\w.]*\w)")
_LOWER_NAME = re.compile(r"`([a-z_][a-z0-9_]*)`")
_CARRIES = re.compile(r"\bIt carries (?!no\b)((?:`[^`]*`|[^`;.])*)")
_HOLD = re.compile(r"(`[a-z_][a-z0-9_]*`(?:(?:, and |, | and )`[a-z_][a-z0-9_]*`)*) holds?\b")
_ATTRIBUTE_LINE = re.compile(r"^ {4}(\w+)(?: \([^)]*\))?:")


def text(page: Walk) -> str:
    """The page's lines outside fences, joined."""
    return "\n".join(page.outside)


def headings(page: Walk) -> set[str]:
    """The text of every level-2 and level-3 heading."""
    found: set[str] = set()
    for line in page.outside:
        level, _, title = line.partition(" ")
        if level in {"##", "###"}:
            found.add(title.strip())
    return found


def exported_exceptions() -> set[str]:
    """The name of every exception class the package exports."""
    return {
        name
        for name in greenrobin_stocks.__all__
        if inspect.isclass(exported := getattr(greenrobin_stocks, name))
        and issubclass(exported, BaseException)
    }


def section(page: Walk, title: str) -> str:
    """The lines outside fences under the level-2 heading ``title``, up to the next one, joined."""
    lines: list[str] = []
    inside = False
    for line in page.outside:
        if line.startswith("## "):
            inside = line[3:].strip() == title
        elif inside:
            lines.append(line)
    return "\n".join(lines)


def stated_bases(page: Walk) -> dict[str, str]:
    """The base each entry says its class derives from, by class name."""
    return {match["name"]: match["base"] for match in _STATED_BASE.finditer(text(page))}


def entries(page: Walk) -> dict[str, str]:
    """Each level-3 entry's text, its heading excluded, by heading."""
    found: dict[str, list[str]] = {}
    current: list[str] | None = None
    for line in page.outside:
        level, _, title = line.partition(" ")
        if level == "###":
            current = found.setdefault(title.strip(), [])
        elif level == "##":
            current = None
        elif current is not None:
            current.append(line)
    return {heading: "\n".join(lines) for heading, lines in found.items()}


def unknown_headings(page: Walk) -> list[str]:
    """Each level-3 heading that names neither an exported exception nor one of NOT_EXPORTED."""
    known = exported_exceptions() | NOT_EXPORTED.keys()
    return [heading for heading in entries(page) if heading not in known]


def _documented_attributes(cls: type) -> Iterator[str]:
    # Instance attributes, such as RetryLaterError.retry_after, are documented in the
    # docstring's Attributes section, which the reference page renders.
    doc = inspect.cleandoc(cls.__doc__ or "")
    lines = iter(doc.splitlines())
    for line in lines:
        if line == "Attributes:":
            break
    for line in lines:
        if line and not line.startswith(" "):
            return
        if attribute := _ATTRIBUTE_LINE.match(line):
            yield attribute[1]


def is_member(cls: type, name: str) -> bool:
    """Whether ``name`` is a member, an annotation or a documented attribute of ``cls``."""
    return name in dir(cls) or any(
        name in inspect.get_annotations(base) or name in _documented_attributes(base)
        for base in cls.__mro__
    )


def unresolved_targets(page: Walk) -> list[str]:
    """Each ``project:#greenrobin_stocks`` target that names no exported name or member."""
    unresolved: list[str] = []
    for match in _TARGET.finditer(text(page)):
        name, *members = match[1].split(".")
        exported = getattr(greenrobin_stocks, name) if name in greenrobin_stocks.__all__ else None
        resolves = exported is not None and (
            not members
            or (len(members) == 1 and inspect.isclass(exported) and is_member(exported, *members))
        )
        if not resolves:
            unresolved.append(match[1])
    return unresolved


def _claimed(entry: str) -> list[str]:
    flat = " ".join(entry.split())
    clauses = [*(m[1] for m in _CARRIES.finditer(flat)), *(m[1] for m in _HOLD.finditer(flat))]
    return [name for clause in clauses for name in _LOWER_NAME.findall(clause)]


def unheld_attributes(page: Walk) -> list[str]:
    """Each attribute an entry claims for its exception that the class lacks, as ``Class.name``."""
    unheld: list[str] = []
    for heading, entry in entries(page).items():
        cls = NOT_EXPORTED.get(heading) or getattr(greenrobin_stocks, heading, None)
        if not inspect.isclass(cls):
            continue
        unheld += [f"{heading}.{name}" for name in _claimed(entry) if not is_member(cls, name)]
    return unheld


def planted(page: Walk, after: str, line: str) -> Walk:
    """``page`` with ``line`` added after its line ``after``, to show a check reports it."""
    index = page.outside.index(after) + 1
    return dataclasses.replace(page, outside=(*page.outside[:index], line, *page.outside[index:]))
