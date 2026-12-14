"""No test catches with ``pytest.raises`` given ``Exception`` itself, and every ``noqa: PT011``
states its reason.

A ``raises`` given ``Exception`` passes for whatever the call raises, so it states nothing about
which failure the test expects; a bare ``noqa: PT011`` hides why the broad class is enough.
"""

import ast
import io
import re
import tokenize
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

TESTS = Path(__file__).parent

BROAD = "raises given Exception"
BARE = "noqa: PT011 with no reason"

# A noqa's rule list, then whatever follows it in the same comment.
NOQA = re.compile(r"noqa:\s*(?P<rules>[A-Z]+[0-9]+(?:\s*,\s*[A-Z]+[0-9]+)*)(?P<rest>.*)")


def _is_raises(call: ast.Call) -> bool:
    match call.func:
        case ast.Attribute(attr="raises", value=ast.Name(id="pytest")) | ast.Name(id="raises"):
            return True
        case _:
            return False


def _is_exception(node: ast.expr) -> bool:
    return isinstance(node, ast.Name) and node.id == "Exception"


def _broad_raises(source: str) -> list[int]:
    lines: list[int] = []
    for node in ast.walk(ast.parse(source)):
        if not isinstance(node, ast.Call) or not _is_raises(node):
            continue
        given = node.args[:1] + [k.value for k in node.keywords if k.arg == "expected_exception"]
        if any(_is_exception(argument) for argument in given):
            lines.append(node.lineno)
    return lines


def _bare_pt011(source: str) -> list[int]:
    lines: list[int] = []
    for token in tokenize.generate_tokens(io.StringIO(source).readline):
        if token.type != tokenize.COMMENT:
            continue
        found = NOQA.search(token.string)
        if found is None:
            continue
        rules = {rule.strip() for rule in found["rules"].split(",")}
        if "PT011" in rules and not found["rest"].strip():
            lines.append(token.start[0])
    return lines


def breadth_findings(source: str) -> list[tuple[int, str]]:
    """Return each broad ``raises`` and each bare ``noqa: PT011`` in a module's source, by line."""
    found = [(line, BROAD) for line in _broad_raises(source)]
    found += [(line, BARE) for line in _bare_pt011(source)]
    return sorted(found)


def test_no_test_module_holds_a_broad_raises_or_a_bare_pt011_noqa():
    findings = [
        f"{path.relative_to(TESTS.parent)}:{line}: {kind}"
        for path in sorted(TESTS.rglob("*.py"))
        for line, kind in breadth_findings(path.read_text(encoding="utf-8"))
    ]

    assert findings == []


# Built by concatenation so this module's own text holds neither site.
EXCEPTION = "Exc" + "eption"
PT011 = "noqa: " + "PT011"
PLANTED = f"""\
import pytest


def test_planted(error, run):
    with pytest.raises({EXCEPTION}) as raised:
        run()
    with pytest.raises(error) as raised:  # {PT011}
        run()
    with pytest.raises(ValueError):  # {PT011} -- the message is compared whole
        run()
    with pytest.raises(expected_exception={EXCEPTION}):
        run()
    with pytest.raises(error):
        run()
    note = "# {PT011}"
    text = "pytest.raises({EXCEPTION})"
    assert type(raised.value) is error  # noqa: E721, PT011
"""


def test_the_check_finds_each_planted_broad_raises_and_bare_pt011_noqa():
    assert breadth_findings(PLANTED) == [(5, BROAD), (7, BARE), (11, BROAD), (17, BARE)]
