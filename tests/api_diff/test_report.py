"""The API diff report's check: ``report.md`` against the package.

``test_report_matches_the_package`` compares the whole report with the package as it is
when the suite runs, so a later writer that adds, renames, removes or changes a public name
sees every report line to add, remove or correct in one failure. Every other test calls the
same comparison, or the surface reader, on inputs it builds itself, and asserts only those.

Each discrepancy is one line, starting ``add``, ``remove`` or ``correct``, naming the entry
and showing the listed and the package value where both exist. Reasons and issue cells are
never compared: a maintainer reviews them.
"""

import builtins
import collections.abc
import decimal
import enum
import inspect
import io
import os
import pathlib
import re
import types
import typing
from collections.abc import Callable, Iterable
from collections.abc import Set as AbstractSet
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path
from typing import Annotated, Literal, NoReturn, TypedDict, TypeVar, Unpack

import pytest

from greenrobin_stocks import AsyncClient, Client
from greenrobin_stocks._core import REMOVED_NAMES
from tests.api_diff import surface
from tests.api_diff.surface import (
    Export,
    Method,
    Parameter,
    Surface,
    export_kind,
    read_methods,
    read_surface,
    render,
)

pytestmark = pytest.mark.unit

REPORT = Path(__file__).with_name("report.md")

TITLE = "# API changes from 3.4.16 to 4.0.0"
NAMES = "## 3.4.16 names"
EXPORTS = "## 4.0.0 exports"
CLIENTS = ("Client", "AsyncClient")
HEADINGS = (NAMES, EXPORTS, *(f"## {client}" for client in CLIENTS))
TABLE_HEADER = "| 3.4.16 name | Fate | 4.0.0 method | Reason | Issue or decision |"
TABLE_SEPARATOR = "| --- | --- | --- | --- | --- |"
FAILURE_HEADER = "tests/api_diff/report.md differs from the package:"

_HEADING = re.compile(r"^#{1,2}\s")
_CODE_SPAN = re.compile(r"`[^`]*`")
_REFERENCE_DEFINITION = re.compile(r"^\s*\[[^\]]+\]:")
_LINK_MARKS = ("](", "<http", "http://", "https://")
_ROW_NAME = re.compile(r"^`([A-Za-z_]\w*)`$")
_ROW_METHODS = re.compile(r"^`\w+`(, `\w+`)*$")
_EXPORT = re.compile(r"^- `([A-Za-z_]\w*)`: (client|model|exception|type)$")
_METHOD = re.compile(r"^- `(async )?(Client|AsyncClient)\.(\w+)\([^`]*`$")


def read_report(path: Path) -> str:
    """The report's text; a missing file fails, it never skips."""
    if not path.is_file():
        msg = f"add, file {path}: missing"
        raise AssertionError(msg)
    return path.read_text(encoding="utf-8")


@dataclass(frozen=True)
class _Row:
    name: str
    fate: str
    methods: tuple[str, ...]
    line: int


@dataclass(frozen=True)
class _Listed:
    """An export or method entry: its key, its value (kind or whole line) and line."""

    key: str
    value: str
    line: int


@dataclass
class _Parsed:
    line_findings: list[tuple[int, str]]
    heading_lines: dict[str, int]
    table_lines: int
    rows: list[_Row]
    exports: list[_Listed]
    methods: dict[str, list[_Listed]]


def _parse_row(line: str) -> tuple[str, str, tuple[str, ...]] | None:
    stripped = line.strip()
    closed = stripped.endswith("|") and len(stripped) >= 2
    cells = [cell.strip() for cell in stripped[1:-1].split("|")] if closed else []
    if len(cells) != 5:
        return None
    name_cell, fate, methods, reason, issue = cells
    name = _ROW_NAME.match(name_cell)
    well_formed = {
        "kept": not methods,
        "renamed": bool(_ROW_METHODS.match(methods) and reason and issue),
        "removed": not methods and bool(reason and issue),
    }
    if name is None or not well_formed.get(fate, False):
        return None
    renamed_to = tuple(method.strip("`") for method in methods.split(", ")) if methods else ()
    return name.group(1), fate, renamed_to


def _parse(text: str) -> _Parsed:
    parsed = _Parsed([], {}, 0, [], [], {client: [] for client in CLIENTS})
    findings = parsed.line_findings
    section: str | None = None
    for number, line in enumerate(text.splitlines(), start=1):
        if _REFERENCE_DEFINITION.match(line) or any(
            mark in _CODE_SPAN.sub("", line) for mark in _LINK_MARKS
        ):
            findings.append((number, f"remove, line {number}: the report holds no link"))
        if number == 1:
            continue
        if _HEADING.match(line):
            if line in HEADINGS:
                if line in parsed.heading_lines:
                    first = parsed.heading_lines[line]
                    findings.append(
                        (
                            number,
                            f'remove, line {number}: heading "{line}" repeated (first at line {first})',
                        )
                    )
                else:
                    parsed.heading_lines[line] = number
                section = line
            else:
                findings.append(
                    (number, f'remove, line {number}: heading "{line}" is not a report section')
                )
            continue
        if section == NAMES and line.startswith("|"):
            _parse_table_line(parsed, number, line)
        elif section == EXPORTS and line.startswith("- "):
            _parse_export(parsed, number, line)
        elif section is not None and section != NAMES and line.startswith("- "):
            _parse_method(parsed, number, line, section.removeprefix("## "))
    return parsed


def _malformed(number: int, line: str, grammar: str) -> tuple[int, str]:
    return number, f'correct, line {number}: "{line}" does not match the {grammar} grammar'


def _duplicate(number: int, entry: str, first: int) -> tuple[int, str]:
    return number, f"remove, line {number}: duplicate {entry} (first at line {first})"


def _parse_table_line(parsed: _Parsed, number: int, line: str) -> None:
    parsed.table_lines += 1
    if parsed.table_lines <= 2:
        expected, grammar = (
            (TABLE_HEADER, "table header")
            if parsed.table_lines == 1
            else (TABLE_SEPARATOR, "table separator")
        )
        if line != expected:
            parsed.line_findings.append(_malformed(number, line, grammar))
        return
    row = _parse_row(line)
    if row is None:
        parsed.line_findings.append(_malformed(number, line, "3.4.16 name row"))
        return
    first = next((r.line for r in parsed.rows if r.name == row[0]), None)
    if first is not None:
        parsed.line_findings.append(_duplicate(number, f"row for `{row[0]}`", first))
        return
    parsed.rows.append(_Row(*row, line=number))


def _parse_export(parsed: _Parsed, number: int, line: str) -> None:
    match = _EXPORT.match(line)
    if match is None:
        parsed.line_findings.append(_malformed(number, line, "export"))
        return
    name, kind = match.groups()
    first = next((e.line for e in parsed.exports if e.key == name), None)
    if first is not None:
        parsed.line_findings.append(_duplicate(number, f"export `{name}`", first))
        return
    parsed.exports.append(_Listed(name, kind, number))


def _parse_method(parsed: _Parsed, number: int, line: str, client: str) -> None:
    match = _METHOD.match(line)
    if match is None or match.group(2) != client:
        parsed.line_findings.append(_malformed(number, line, f"{client} method"))
        return
    name = match.group(3)
    listed = parsed.methods[client]
    first = next((m.line for m in listed if m.key == name), None)
    if first is not None:
        parsed.line_findings.append(_duplicate(number, f"{client}.{name}", first))
        return
    listed.append(_Listed(name, line, number))


def _structure(text: str, parsed: _Parsed) -> list[str]:
    lines = text.splitlines()
    found: list[str] = []
    if not lines or lines[0] != TITLE:
        found.append(f'correct, line 1: the title must be "{TITLE}"')
    if len(lines) < 2 or lines[1].strip():
        found.append("correct, line 2: must be blank")
    for heading in HEADINGS:
        if heading not in parsed.heading_lines:
            found.append(f'add, heading "{heading}": missing')
        elif heading == NAMES and parsed.table_lines < 2:
            found.append(f'add, heading "{NAMES}": the table header and separator rows')
    highest = 0
    for heading in HEADINGS:
        number = parsed.heading_lines.get(heading)
        if number is None:
            continue
        if number < highest:
            parsed.line_findings.append(
                (number, f'correct, line {number}: heading "{heading}" out of order')
            )
        highest = max(highest, number)
    return found


def _clients_text(clients: Iterable[str]) -> str:
    return " and ".join(clients)


def _fates(parsed: _Parsed, surface: Surface, removed: AbstractSet[str]) -> list[str]:
    methods = {
        client: {m.name for m in surface.methods if m.client == client} for client in CLIENTS
    }

    def lacking(name: str) -> list[str]:
        return [client for client in CLIENTS if name not in methods[client]]

    named = {row.name for row in parsed.rows}
    found = [f"add, 3.4.16 name `{name}`: no row" for name in sorted(removed - named)]
    found += [
        f"remove, 3.4.16 name `{row.name}`: not a 3.4.16 name"
        for row in parsed.rows
        if row.name not in removed
    ]
    for row in parsed.rows:
        prefix = f"correct, 3.4.16 name `{row.name}`"
        if row.fate == "kept" and (missing := lacking(row.name)):
            found.append(
                f"{prefix}: kept, but `{row.name}` is not a public method of {_clients_text(missing)}"
            )
        for method in row.methods:
            if missing := lacking(method):
                found.append(
                    f"{prefix}: renamed to `{method}`, but `{method}` is not a public method"
                    f" of {_clients_text(missing)}"
                )
        if row.fate == "removed":
            having = [client for client in CLIENTS if row.name in methods[client]]
            if having:
                found.append(
                    f"{prefix}: removed, but `{row.name}` is a public method of {_clients_text(having)}"
                )
    return found


def _exports(parsed: _Parsed, surface: Surface) -> list[str]:
    listed = {entry.key: entry.value for entry in parsed.exports}
    package = {export.name for export in surface.exports}
    found = [
        f"add, export `{export.name}`: {render(export)}"
        for export in surface.exports
        if export.name not in listed
    ]
    found += [
        f"remove, export `{entry.key}`: not in greenrobin_stocks.__all__"
        for entry in parsed.exports
        if entry.key not in package
    ]
    found += [
        f"correct, export `{export.name}`: listed {listed[export.name]}, package {export.kind}"
        for export in surface.exports
        if export.name in listed and listed[export.name] != export.kind
    ]
    return found


def _methods(parsed: _Parsed, surface: Surface) -> list[str]:
    found: list[str] = []
    for client in CLIENTS:
        listed = {entry.key: entry.value for entry in parsed.methods[client]}
        package = [m for m in surface.methods if m.client == client]
        names = {m.name for m in package}
        found += [f"add, {client}.{m.name}: {render(m)}" for m in package if m.name not in listed]
        found += [
            f"remove, {client}.{entry.key}: not a public method of {client}"
            for entry in parsed.methods[client]
            if entry.key not in names
        ]
        found += [
            f"correct, {client}.{m.name}: listed {listed[m.name]}, package {render(m)}"
            for m in package
            if m.name in listed and listed[m.name] != render(m)
        ]
    return found


def compare_report(text: str, surface: Surface, removed: AbstractSet[str]) -> list[str]:
    """Every discrepancy between the report's text and the package, in a fixed order.

    Args:
        text: The report's text.
        surface: The package's surface, as ``read_surface`` reads it.
        removed: The 3.4.16 names, as ``REMOVED_NAMES`` holds them.

    Returns:
        One line per discrepancy, each starting ``add``, ``remove`` or ``correct``; empty
        when the report matches.
    """
    parsed = _parse(text)
    found = _structure(text, parsed)
    found += [finding for _, finding in sorted(parsed.line_findings, key=lambda f: f[0])]
    found += _fates(parsed, surface, removed)
    found += _exports(parsed, surface)
    found += _methods(parsed, surface)
    found += [f"correct, {problem}" for problem in surface.problems]
    return found


def check_report(text: str, surface: Surface, removed: AbstractSet[str]) -> None:
    """Fail once, listing every discrepancy ``compare_report`` finds.

    Raises:
        AssertionError: Headed ``tests/api_diff/report.md differs from the package:``,
            then one discrepancy per line.
    """
    found = compare_report(text, surface, removed)
    if found:
        raise AssertionError("\n".join([FAILURE_HEADER, *found]))


# The live check


def test_report_matches_the_package():
    check_report(read_report(REPORT), read_surface(), REMOVED_NAMES)


# Comparison cases, on a sample surface and a report that matches it

SAMPLE_PARAMETER = Parameter("symbol", "positional-or-keyword", None, "str")
SAMPLE_SURFACE = Surface(
    exports=(Export("SampleQuote", "model"), Export("SampleSide", "type")),
    methods=(
        Method("Client", "__init__", (), None, coroutine=False),
        Method("Client", "get_sample", (SAMPLE_PARAMETER,), "SampleQuote", coroutine=False),
        Method("AsyncClient", "__init__", (), None, coroutine=False),
        Method("AsyncClient", "get_sample", (SAMPLE_PARAMETER,), "SampleQuote", coroutine=True),
    ),
    problems=(),
)
SAMPLE_REMOVED = frozenset({"get_sample", "gone_sample", "old_sample"})

PREAMBLE = f"{TITLE}\n\nA sample report.\n\n"
NAMES_SECTION = f"""{NAMES}

{TABLE_HEADER}
{TABLE_SEPARATOR}
| `get_sample` | kept |  |  |  |
| `gone_sample` | removed |  | now private | #60 |
| `old_sample` | renamed | `get_sample` | misspelled | #60 |
"""
EXPORTS_SECTION = f"""{EXPORTS}

- `SampleQuote`: model
- `SampleSide`: type
"""
CLIENT_SECTION = """## Client

- `Client.__init__()`
- `Client.get_sample(symbol: str) -> SampleQuote`
"""
ASYNC_SECTION = """## AsyncClient

- `AsyncClient.__init__()`
- `async AsyncClient.get_sample(symbol: str) -> SampleQuote`
"""
BASE_REPORT: str = "\n".join(
    [PREAMBLE + NAMES_SECTION, EXPORTS_SECTION, CLIENT_SECTION, ASYNC_SECTION]
)

CLIENT_LINE = "- `Client.get_sample(symbol: str) -> SampleQuote`"
ASYNC_LINE = "- `async AsyncClient.get_sample(symbol: str) -> SampleQuote`"
LAST_LINE = len(BASE_REPORT.splitlines())


def replaced(old: str, new: str, text: str = BASE_REPORT) -> str:
    assert text.count(old) == 1, old
    return text.replace(old, new)


def line_of(entry: str) -> int:
    return BASE_REPORT.splitlines().index(entry) + 1


def compare(text: str) -> list[str]:
    return compare_report(text, SAMPLE_SURFACE, SAMPLE_REMOVED)


def test_clean_report_has_no_discrepancy():
    assert compare(BASE_REPORT) == []


def test_export_missing():
    text = replaced("- `SampleSide`: type\n", "")

    assert compare(text) == ["add, export `SampleSide`: - `SampleSide`: type"]


def test_export_not_exported():
    text = replaced("- `SampleSide`: type\n", "- `SampleSide`: type\n- `SampleExtra`: model\n")

    assert compare(text) == ["remove, export `SampleExtra`: not in greenrobin_stocks.__all__"]


@pytest.mark.parametrize(
    ("old", "new", "expected"),
    [
        pytest.param(
            "- `SampleQuote`: model",
            "- `SampleQuote`: type",
            "correct, export `SampleQuote`: listed type, package model",
            id="model-listed-as-type",
        ),
        pytest.param(
            "- `SampleSide`: type",
            "- `SampleSide`: model",
            "correct, export `SampleSide`: listed model, package type",
            id="type-listed-as-model",
        ),
    ],
)
def test_export_wrong_kind(old: str, new: str, expected: str):
    assert compare(replaced(old, new)) == [expected]


@pytest.mark.parametrize(
    ("line", "expected"),
    [
        pytest.param(CLIENT_LINE, f"add, Client.get_sample: {CLIENT_LINE}", id="Client"),
        pytest.param(ASYNC_LINE, f"add, AsyncClient.get_sample: {ASYNC_LINE}", id="AsyncClient"),
    ],
)
def test_method_missing(line: str, expected: str):
    assert compare(replaced(line + "\n", "")) == [expected]


def test_method_not_public():
    text = replaced(CLIENT_LINE, CLIENT_LINE + "\n- `Client.get_extra()`")

    assert compare(text) == ["remove, Client.get_extra: not a public method of Client"]


@pytest.mark.parametrize(
    ("package", "listed"),
    [
        pytest.param(CLIENT_LINE, "- `Client.get_sample(ticker: str) -> SampleQuote`", id="name"),
        pytest.param(
            CLIENT_LINE, "- `Client.get_sample(*, symbol: str) -> SampleQuote`", id="kind"
        ),
        pytest.param(
            CLIENT_LINE, "- `Client.get_sample(symbol: str = 'x') -> SampleQuote`", id="default"
        ),
        pytest.param(
            CLIENT_LINE, "- `Client.get_sample(symbol: int) -> SampleQuote`", id="annotation"
        ),
        pytest.param(
            CLIENT_LINE,
            "- `Client.get_sample(symbol: str, limit: int) -> SampleQuote`",
            id="parameter-added",
        ),
        pytest.param(CLIENT_LINE, "- `Client.get_sample() -> SampleQuote`", id="parameter-dropped"),
        pytest.param(CLIENT_LINE, "- `Client.get_sample(symbol: str) -> SampleSide`", id="return"),
        pytest.param(
            ASYNC_LINE, "- `AsyncClient.get_sample(symbol: str) -> SampleQuote`", id="async-mark"
        ),
    ],
)
def test_method_signature_differs(package: str, listed: str):
    client = "AsyncClient" if "AsyncClient" in package else "Client"

    found = compare(replaced(package, listed))

    assert found == [f"correct, {client}.get_sample: listed {listed}, package {package}"]


def test_removed_name_without_row():
    text = replaced("| `gone_sample` | removed |  | now private | #60 |\n", "")

    assert compare(text) == ["add, 3.4.16 name `gone_sample`: no row"]


def test_row_outside_removed_names():
    row = "| `old_sample` | renamed | `get_sample` | misspelled | #60 |"
    text = replaced(row, row + "\n| `new_sample` | removed |  | sample | #1 |")

    assert compare(text) == ["remove, 3.4.16 name `new_sample`: not a 3.4.16 name"]


def _only_on_client() -> tuple[str, Surface, frozenset[str], str]:
    method = Method("Client", "get_only_sync", (), None, coroutine=False)
    surface = Surface(SAMPLE_SURFACE.exports, (*SAMPLE_SURFACE.methods, method), ())
    text = replaced(CLIENT_LINE, CLIENT_LINE + "\n- `Client.get_only_sync()`")
    text = replaced(
        "| `old_sample` |", "| `get_only_sync` | kept |  |  |  |\n| `old_sample` |", text
    )
    expected = (
        "correct, 3.4.16 name `get_only_sync`: kept, but `get_only_sync` is not a public"
        " method of AsyncClient"
    )
    return text, surface, SAMPLE_REMOVED | {"get_only_sync"}, expected


@pytest.mark.parametrize(
    ("text", "surface", "removed", "expected"),
    [
        pytest.param(*_only_on_client(), id="kept-missing-on-one-client"),
        pytest.param(
            replaced("| renamed | `get_sample` |", "| renamed | `get_nothing` |"),
            SAMPLE_SURFACE,
            SAMPLE_REMOVED,
            "correct, 3.4.16 name `old_sample`: renamed to `get_nothing`, but `get_nothing` is"
            " not a public method of Client and AsyncClient",
            id="renamed-to-a-method-neither-has",
        ),
        pytest.param(
            replaced(
                "| `get_sample` | kept |  |  |  |", "| `get_sample` | removed |  | sample | #1 |"
            ),
            SAMPLE_SURFACE,
            SAMPLE_REMOVED,
            "correct, 3.4.16 name `get_sample`: removed, but `get_sample` is a public method of"
            " Client and AsyncClient",
            id="removed-while-both-have-it",
        ),
    ],
)
def test_fate_against_the_clients(
    text: str, surface: Surface, removed: frozenset[str], expected: str
):
    assert compare_report(text, surface, removed) == [expected]


# The report's grammar


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        pytest.param(
            replaced(TITLE, "# API changes"),
            [f'correct, line 1: the title must be "{TITLE}"'],
            id="S1-title",
        ),
        pytest.param(
            replaced(f"{TITLE}\n\n", f"{TITLE}\nNot blank.\n"),
            ["correct, line 2: must be blank"],
            id="S2-blank",
        ),
        pytest.param(
            replaced(f"{EXPORTS}\n\n", ""),
            [
                f'add, heading "{EXPORTS}": missing',
                "add, export `SampleQuote`: - `SampleQuote`: model",
                "add, export `SampleSide`: - `SampleSide`: type",
            ],
            id="S3-missing",
        ),
        pytest.param(
            BASE_REPORT + "\n## Client\n",
            [
                f'remove, line {LAST_LINE + 2}: heading "## Client" repeated'
                f" (first at line {line_of('## Client')})"
            ],
            id="S4-repeated",
        ),
        pytest.param(
            "\n".join([PREAMBLE + NAMES_SECTION, EXPORTS_SECTION, ASYNC_SECTION, CLIENT_SECTION]),
            [f'correct, line {line_of("## Client")}: heading "## AsyncClient" out of order'],
            id="S5-out-of-order",
        ),
        pytest.param(
            BASE_REPORT + "\n## Notes\n",
            [f'remove, line {LAST_LINE + 2}: heading "## Notes" is not a report section'],
            id="S6-other-heading",
        ),
        pytest.param(
            replaced(f"{TABLE_HEADER}\n{TABLE_SEPARATOR}\n", "")
            .replace("| `get_sample` | kept |  |  |  |\n", "")
            .replace("| `gone_sample` | removed |  | now private | #60 |\n", "")
            .replace("| `old_sample` | renamed | `get_sample` | misspelled | #60 |\n", ""),
            [
                f'add, heading "{NAMES}": the table header and separator rows',
                "add, 3.4.16 name `get_sample`: no row",
                "add, 3.4.16 name `gone_sample`: no row",
                "add, 3.4.16 name `old_sample`: no row",
            ],
            id="S8-no-table",
        ),
    ],
)
def test_structure(text: str, expected: list[str]):
    assert compare(text) == expected


GONE_ROW = "| `gone_sample` | removed |  | now private | #60 |"
KEPT_ROW = "| `get_sample` | kept |  |  |  |"
RENAMED_ROW = "| `old_sample` | renamed | `get_sample` | misspelled | #60 |"


def _row_case(old: str, new: str, name: str, case_id: str) -> object:
    return pytest.param(
        old, new, "3.4.16 name row", f"add, 3.4.16 name `{name}`: no row", id=case_id
    )


@pytest.mark.parametrize(
    ("old", "new", "grammar", "consequence"),
    [
        _row_case(
            GONE_ROW, "| `gone_sample` | removed | now private | #60 |", "gone_sample", "four-cells"
        ),
        _row_case(
            GONE_ROW,
            "| `gone_sample` | dropped |  | now private | #60 |",
            "gone_sample",
            "unknown-fate",
        ),
        _row_case(
            KEPT_ROW,
            "| `get_sample` | kept | `get_sample` |  |  |",
            "get_sample",
            "kept-with-method",
        ),
        _row_case(
            RENAMED_ROW,
            "| `old_sample` | renamed |  | misspelled | #60 |",
            "old_sample",
            "renamed-no-method",
        ),
        _row_case(
            RENAMED_ROW,
            "| `old_sample` | renamed | `get_sample` |  | #60 |",
            "old_sample",
            "renamed-no-reason",
        ),
        _row_case(
            RENAMED_ROW,
            "| `old_sample` | renamed | `get_sample` | misspelled |  |",
            "old_sample",
            "renamed-no-issue",
        ),
        _row_case(
            GONE_ROW,
            "| `gone_sample` | removed | `get_sample` | now private | #60 |",
            "gone_sample",
            "removed-with-method",
        ),
        _row_case(
            GONE_ROW, "| `gone_sample` | removed |  |  | #60 |", "gone_sample", "removed-no-reason"
        ),
        _row_case(
            GONE_ROW,
            "| `gone_sample` | removed |  | now private |  |",
            "gone_sample",
            "removed-no-issue",
        ),
        _row_case(
            GONE_ROW,
            "| gone_sample | removed |  | now private | #60 |",
            "gone_sample",
            "name-not-in-code-span",
        ),
        _row_case(
            GONE_ROW,
            "| `gone_sample` | removed |  | now private | #60",
            "gone_sample",
            "no-closing-pipe",
        ),
        pytest.param(
            TABLE_HEADER,
            "| Name | Fate | Method | Reason | Issue |",
            "table header",
            None,
            id="table-header",
        ),
        pytest.param(
            TABLE_SEPARATOR, "| --- | --- |", "table separator", None, id="table-separator"
        ),
        pytest.param(
            "- `SampleSide`: type",
            "- `SampleSide`: enum",
            "export",
            "add, export `SampleSide`: - `SampleSide`: type",
            id="unknown-kind",
        ),
        pytest.param(
            CLIENT_LINE,
            "- Client.get_sample(symbol: str) -> SampleQuote",
            "Client method",
            f"add, Client.get_sample: {CLIENT_LINE}",
            id="method-without-backticks",
        ),
        pytest.param(
            CLIENT_LINE,
            "- `AsyncClient.get_sample(symbol: str) -> SampleQuote`",
            "Client method",
            f"add, Client.get_sample: {CLIENT_LINE}",
            id="method-under-the-other-client",
        ),
    ],
)
def test_malformed_entries(old: str, new: str, grammar: str, consequence: str | None):
    number = line_of(old)

    found = compare(replaced(old, new))

    malformed = f'correct, line {number}: "{new}" does not match the {grammar} grammar'
    assert found == [malformed] if consequence is None else [malformed, consequence]


@pytest.mark.parametrize(
    ("entry", "described"),
    [
        pytest.param(RENAMED_ROW, "row for `old_sample`", id="row"),
        pytest.param("- `SampleSide`: type", "export `SampleSide`", id="export"),
        pytest.param(CLIENT_LINE, "Client.get_sample", id="method"),
    ],
)
def test_duplicates(entry: str, described: str):
    first = line_of(entry)

    found = compare(replaced(entry, f"{entry}\n{entry}"))

    assert found == [f"remove, line {first + 1}: duplicate {described} (first at line {first})"]


@pytest.mark.parametrize(
    "prose",
    [
        pytest.param("See [the guide](migrating.md).", id="inline-link"),
        pytest.param("See <https://example.com>.", id="autolink"),
        pytest.param("See https://example.com for more.", id="bare-url"),
        pytest.param("[guide]: migrating.md", id="reference-definition"),
    ],
)
def test_link_refused(prose: str):
    found = compare(f"{BASE_REPORT}\n{prose}\n")

    assert found == [f"remove, line {LAST_LINE + 2}: the report holds no link"]


def test_url_inside_a_code_span_is_not_a_link():
    assert compare(f"{BASE_REPORT}\nThe `https://example.com` span.\n") == []


def test_surface_problems():
    problem = "Client.get_sample: parameter symbol: default has no stable text: value of type list is not listed"
    surface = Surface(SAMPLE_SURFACE.exports, SAMPLE_SURFACE.methods, (problem,))

    assert compare_report(BASE_REPORT, surface, SAMPLE_REMOVED) == [f"correct, {problem}"]


# One failure, every discrepancy, in a fixed order

ORDER_REPORT = """\
# API changes
Not blank.

## 3.4.16 names

| 3.4.16 name | Fate | 4.0.0 method | Reason | Issue or decision |
| --- | --- | --- | --- | --- |
| `get_sample` | removed |  | sample | #1 |
| `gone_sample` | dropped |  | now private | #60 |
| `old_sample` | renamed | `get_sample` | misspelled | #60 |
| `new_sample` | removed |  | sample | #1 |

## 4.0.0 exports

- `SampleSide`: model
- `SampleSide`: model
- `SampleExtra`: type

## Client

- `Client.__init__()`
- `Client.get_sample(ticker: str) -> SampleQuote`
- `Client.get_extra()`

## AsyncClient

- `async AsyncClient.get_sample(symbol: str) -> SampleQuote`

## Notes

See <https://example.com>.
"""
ORDER_PROBLEM = "Client.get_sample: the rendered line holds a backtick"
ORDER_SURFACE = Surface(SAMPLE_SURFACE.exports, SAMPLE_SURFACE.methods, (ORDER_PROBLEM,))


def test_order_is_fixed():
    found = compare_report(ORDER_REPORT, ORDER_SURFACE, SAMPLE_REMOVED)

    assert found == [
        f'correct, line 1: the title must be "{TITLE}"',
        "correct, line 2: must be blank",
        'correct, line 9: "| `gone_sample` | dropped |  | now private | #60 |" does not match'
        " the 3.4.16 name row grammar",
        "remove, line 16: duplicate export `SampleSide` (first at line 15)",
        'remove, line 29: heading "## Notes" is not a report section',
        "remove, line 31: the report holds no link",
        "add, 3.4.16 name `gone_sample`: no row",
        "remove, 3.4.16 name `new_sample`: not a 3.4.16 name",
        "correct, 3.4.16 name `get_sample`: removed, but `get_sample` is a public method of"
        " Client and AsyncClient",
        "add, export `SampleQuote`: - `SampleQuote`: model",
        "remove, export `SampleExtra`: not in greenrobin_stocks.__all__",
        "correct, export `SampleSide`: listed model, package type",
        "remove, Client.get_extra: not a public method of Client",
        "correct, Client.get_sample: listed - `Client.get_sample(ticker: str) -> SampleQuote`,"
        f" package {CLIENT_LINE}",
        "add, AsyncClient.__init__: - `AsyncClient.__init__()`",
        f"correct, {ORDER_PROBLEM}",
    ]


def test_several_discrepancies_one_failure():
    found = compare_report(ORDER_REPORT, ORDER_SURFACE, SAMPLE_REMOVED)

    with pytest.raises(AssertionError) as raised:
        check_report(ORDER_REPORT, ORDER_SURFACE, SAMPLE_REMOVED)

    assert len(found) > 1
    assert str(raised.value) == "\n".join([FAILURE_HEADER, *found])


def test_clean_report_passes_the_check():
    check_report(BASE_REPORT, SAMPLE_SURFACE, SAMPLE_REMOVED)


def test_missing_report_fails(tmp_path: Path):
    path = tmp_path / "report.md"

    with pytest.raises(AssertionError) as raised:
        read_report(path)

    assert str(raised.value) == f"add, file {path}: missing"


# The surface reader's rules, on sample classes defined here


class SampleQuote:
    """A sample exported class."""


class SampleSide(enum.Enum):
    BUY = "buy"
    SELL = "sell"


class SampleKwargs(TypedDict, total=False):
    limit: int


class SampleMarker:
    """A sample owned class with its own ``repr``, as the package's default sentinel has."""

    def __repr__(self) -> str:
        return "<sample>"


class SampleHidden:
    """A sample owned class that is not exported."""


class SampleModelBase:
    """A sample model base."""


class SampleModel(SampleModelBase):
    """A sample model."""


class SampleError(Exception):
    """A sample exception."""


SampleT = TypeVar("SampleT")
# SampleGhost's module, less its private segment (`pathlib`), has no such class.
SampleGhost = type("SampleGhost", (), {"__module__": "pathlib._local"})

SAMPLE_EXPORTED: dict[type, str] = {
    SampleQuote: "SampleQuote",
    SampleSide: "SampleSide",
    SampleKwargs: "SampleKwargs",
    SampleMarker: "SampleMarker",
}
PLACEHOLDER = "<no stable text>"


def owned_here(cls: type) -> bool:
    return cls.__module__ == __name__


def read_sample(cls: type, client: str = "Client") -> tuple[list[str], tuple[str, ...]]:
    methods, problems = read_methods(cls, client=client, owned=owned_here, exported=SAMPLE_EXPORTED)
    return [render(method) for method in methods], problems


_NO_DEFAULT = inspect.Parameter.empty


def one_method(
    annotation: object = object, default: object = _NO_DEFAULT, returns: object = None
) -> type:
    """A sample client with one method, ``get_sample(self, value)``, as given."""

    def get_sample(self: object, value: object) -> None:
        del self, value

    get_sample.__annotations__ = {"value": annotation, "return": returns}
    if default is not _NO_DEFAULT:
        get_sample.__defaults__ = (default,)
    return type("SampleClient", (), {"__module__": __name__, "get_sample": get_sample})


class SampleLayouts:
    def positional_only(self, a: int, /, b: int) -> None: ...

    def bare_star(self, a: int, *, b: int = 1) -> None: ...

    def star_args(self, *args: int, b: int) -> None: ...

    def star_kwargs(self, **kwargs: int) -> None: ...

    def defaults(self, a: int = 1, b=2) -> None: ...  # pyright: ignore[reportMissingParameterType, reportUnknownParameterType]

    def no_return(self, a: int): ...

    def returns_none(self) -> None: ...


@pytest.mark.parametrize(
    "line",
    [
        "- `Client.bare_star(a: int, *, b: int = 1) -> None`",
        "- `Client.defaults(a: int = 1, b=2) -> None`",
        "- `Client.no_return(a: int)`",
        "- `Client.positional_only(a: int, /, b: int) -> None`",
        "- `Client.returns_none() -> None`",
        "- `Client.star_args(*args: int, b: int) -> None`",
        "- `Client.star_kwargs(**kwargs: int) -> None`",
    ],
)
def test_parameter_layout(line: str):
    lines, problems = read_sample(SampleLayouts)

    assert line in lines
    assert problems == ()


def test_parameter_records():
    methods, _ = read_methods(SampleLayouts, client="Client", owned=owned_here, exported={})
    by_name = {method.name: method for method in methods}

    assert by_name["bare_star"].parameters == (
        Parameter("a", "positional-or-keyword", None, "int"),
        Parameter("b", "keyword-only", "1", "int"),
    )
    assert by_name["defaults"].parameters[1] == Parameter("b", "positional-or-keyword", "2", None)
    assert by_name["positional_only"].parameters[0].kind == "positional-only"
    assert by_name["star_args"].parameters[0].kind == "var-positional"
    assert by_name["star_kwargs"].parameters[0].kind == "var-keyword"
    assert by_name["no_return"].returns is None
    assert by_name["returns_none"].returns == "None"


class SampleReceivers:
    def __init__(self, token: str) -> None:
        del token

    def instance(self, a: int) -> None: ...

    @classmethod
    def build(cls, a: int) -> None: ...

    @staticmethod
    def helper(a: int) -> None: ...

    def _private(self) -> None: ...


def test_receiver_and_order():
    lines, _ = read_sample(SampleReceivers)

    assert lines == [
        "- `Client.__init__(token: str) -> None`",
        "- `Client.build(a: int) -> None`",
        "- `Client.helper(a: int) -> None`",
        "- `Client.instance(a: int) -> None`",
    ]


class SampleAsync:
    async def get_sample(self, symbol: str) -> SampleQuote: ...

    def get_plain(self) -> None: ...


def test_coroutine_mark():
    methods, _ = read_methods(
        SampleAsync, client="AsyncClient", owned=owned_here, exported=SAMPLE_EXPORTED
    )

    assert [(m.name, m.coroutine, render(m)) for m in methods] == [
        ("get_plain", False, "- `AsyncClient.get_plain() -> None`"),
        ("get_sample", True, "- `async AsyncClient.get_sample(symbol: str) -> SampleQuote`"),
    ]


@pytest.mark.parametrize(
    ("annotation", "text"),
    [
        pytest.param(None, "None", id="None"),
        pytest.param(type(None), "None", id="NoneType"),
        pytest.param(int, "int", id="builtin"),
        pytest.param(SampleQuote, "SampleQuote", id="exported-class"),
        pytest.param(pathlib.Path, "pathlib.Path", id="pathlib.Path"),
        pytest.param(decimal.Decimal, "decimal.Decimal", id="decimal.Decimal"),
        pytest.param(SampleQuote | None, "SampleQuote | None", id="pipe-union"),
        pytest.param(typing.Union[int, str], "int | str", id="typing.Union"),  # noqa: UP007
        pytest.param(typing.Optional[int], "int | None", id="typing.Optional"),  # noqa: UP045
        pytest.param(Literal["a", "b"], "Literal['a', 'b']", id="Literal"),
        pytest.param(Unpack[SampleKwargs], "Unpack[SampleKwargs]", id="Unpack"),
        pytest.param(list[str], "list[str]", id="list"),
        pytest.param(dict[str, int], "dict[str, int]", id="dict"),
        pytest.param(
            collections.abc.Callable[[int, str], bool],
            "collections.abc.Callable[[int, str], bool]",
            id="Callable",
        ),
        pytest.param(tuple[int, ...], "tuple[int, ...]", id="tuple-ellipsis"),
        pytest.param(os.PathLike[str], "os.PathLike[str]", id="os.PathLike"),
        pytest.param(
            collections.abc.Iterable[SampleSide],
            "collections.abc.Iterable[SampleSide]",
            id="Iterable-of-exported",
        ),
    ],
)
def test_annotation_text(annotation: object, text: str):
    lines, problems = read_sample(one_method(annotation))

    assert lines == [f"- `Client.get_sample(value: {text}) -> None`"]
    assert problems == ()


@pytest.mark.parametrize(
    ("annotation", "why"),
    [
        pytest.param(
            SampleHidden,
            f"class {__name__}.SampleHidden is not exported",
            id="unexported-owned-class",
        ),
        pytest.param(
            SampleGhost,
            "no public path resolves to pathlib._local.SampleGhost",
            id="no-public-path",
        ),
        pytest.param(SampleT, "form TypeVar is not listed", id="TypeVar"),
        pytest.param(Annotated[int, "meta"], "form typing.Annotated is not listed", id="Annotated"),
        pytest.param(
            types.GenericAlias(list, ("SampleMissing",)),
            "string annotation 'SampleMissing' does not resolve",
            id="string",
        ),
    ],
)
def test_annotation_problems(annotation: object, why: str):
    lines, problems = read_sample(one_method(annotation))

    assert lines == [f"- `Client.get_sample(value: {PLACEHOLDER}) -> None`"]
    assert problems == (
        f"Client.get_sample: parameter value: annotation has no stable text: {why}",
    )


def test_return_annotation_problem():
    lines, problems = read_sample(one_method(returns=SampleHidden))

    assert lines == [f"- `Client.get_sample(value: object) -> {PLACEHOLDER}`"]
    assert problems == (
        f"Client.get_sample: return: annotation has no stable text: class {__name__}.SampleHidden"
        " is not exported",
    )


def test_unresolvable_annotations():
    lines, problems = read_sample(one_method("SampleMissing"))

    assert lines == ["- `Client.get_sample()`"]
    assert problems == (
        "Client.get_sample: annotations do not resolve: NameError: name 'SampleMissing' is not"
        " defined",
    )


@pytest.mark.parametrize(
    ("default", "text"),
    [
        pytest.param(SampleSide.BUY, "SampleSide.BUY", id="enum-member"),
        pytest.param(None, "None", id="None"),
        pytest.param(True, "True", id="bool"),
        pytest.param(1, "1", id="int"),
        pytest.param(1.5, "1.5", id="float"),
        pytest.param("x", "'x'", id="str"),
        pytest.param(decimal.Decimal("1.5"), "Decimal('1.5')", id="Decimal"),
        pytest.param((), "()", id="empty-tuple"),
        pytest.param(("x",), "('x',)", id="one-tuple"),
        pytest.param((1, "a"), "(1, 'a')", id="pair"),
        pytest.param((SampleSide.SELL,), "(SampleSide.SELL,)", id="tuple-of-enum"),
        pytest.param(SampleMarker(), "<sample>", id="owned-repr"),
    ],
)
def test_default_text(default: object, text: str):
    lines, problems = read_sample(one_method(default=default))

    assert lines == [f"- `Client.get_sample(value: object = {text}) -> None`"]
    assert problems == ()


def test_unannotated_default():
    def get_sample(self, value=1):  # pyright: ignore[reportMissingParameterType, reportUnknownParameterType]
        del self, value

    cls = type("SampleClient", (), {"__module__": __name__, "get_sample": get_sample})

    assert read_sample(cls) == (["- `Client.get_sample(value=1)`"], ())


@pytest.mark.parametrize(
    ("default", "why"),
    [
        pytest.param([], "value of type list is not listed", id="list"),
        pytest.param(object(), "value of type object is not listed", id="object"),
        pytest.param(Fraction(1, 2), "value of type Fraction is not listed", id="not-owned"),
        pytest.param(SampleHidden(), "value of type SampleHidden is not listed", id="no-own-repr"),
        pytest.param(((1,),), "value of type tuple is not listed", id="nested-tuple"),
    ],
)
def test_default_problems(default: object, why: str):
    lines, problems = read_sample(one_method(default=default))

    assert lines == [f"- `Client.get_sample(value: object = {PLACEHOLDER}) -> None`"]
    assert problems == (f"Client.get_sample: parameter value: default has no stable text: {why}",)


def test_backtick_problem():
    lines, problems = read_sample(one_method(default="a`b"))

    assert lines == ["- `Client.get_sample(value: object = 'a`b') -> None`"]
    assert problems == ("Client.get_sample: the rendered line holds a backtick",)


def test_unmarked_line_problem(monkeypatch: pytest.MonkeyPatch):
    def unmarked(entry: Export | Method) -> str:
        return render(entry).removeprefix("- `").removesuffix("`")

    monkeypatch.setattr(surface, "render", unmarked)

    _, problems = read_sample(one_method())

    assert problems == (
        "Client.get_sample: the rendered line does not read - `...`: "
        "Client.get_sample(value: object) -> None",
    )


@pytest.mark.parametrize(
    ("obj", "kind"),
    [
        pytest.param(Client, "client", id="Client"),
        pytest.param(AsyncClient, "client", id="AsyncClient"),
        pytest.param(SampleModel, "model", id="model"),
        pytest.param(SampleModelBase, "model", id="model-base"),
        pytest.param(SampleError, "exception", id="exception"),
        pytest.param(SampleSide, "type", id="enum"),
        pytest.param(SampleKwargs, "type", id="TypedDict"),
        pytest.param(SampleQuote, "type", id="plain-class"),
    ],
)
def test_export_kind(obj: object, kind: str):
    assert export_kind(obj, model_base=SampleModelBase) == kind


def test_export_kind_reads_the_model_base_it_is_given():
    assert export_kind(SampleModel) == "type"


def test_export_kind_reads_the_clients_it_is_given():
    assert export_kind(Client, clients=(SampleQuote,)) == "type"
    assert export_kind(SampleQuote, clients=(SampleQuote,)) == "client"


def test_models_property():
    surface = Surface(
        (Export("SampleA", "model"), Export("SampleB", "type"), Export("SampleC", "model")), (), ()
    )

    assert surface.models == ("SampleA", "SampleC")


def test_render_export():
    assert render(Export("SampleQuote", "model")) == "- `SampleQuote`: model"


def test_read_surface_is_deterministic():
    assert read_surface() == read_surface()


def test_read_surface_reads_no_file(monkeypatch: pytest.MonkeyPatch):
    unpatched = read_surface()

    def refuse(*args: object, **kwargs: object) -> NoReturn:
        msg = f"read_surface opened a file: {args}"
        raise AssertionError(msg)

    opener: Callable[..., object] = refuse
    monkeypatch.setattr(builtins, "open", opener)
    monkeypatch.setattr(io, "open", opener)
    monkeypatch.setattr(io, "open_code", opener)

    assert read_surface() == unpatched
