"""Tests that the constructor rule holds in the documents and in the docstring examples.

The constructors of exported classes are private, except those of the types callers build
for test doubles. ``CALLER_BUILT`` in ``tests/signature_check/records.py`` is the one list of
those types; N-7, the signature-check bullet of ``CONTRIBUTING.md``'s Conventions and the
opening of ``docs/support.md`` each name, in backticks, exactly its names among the exported
classes other than the two clients.

No ``>>>`` example under ``src/`` builds an exported class other than the clients and those
types. An exception's or stream's docstring shows what a caller reads from it by catching it
from a call on ``rh``, the client the root ``conftest.py`` scripts per class from
``tests/doctest_clients.py``.
"""

import ast
import doctest
import re
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from pathlib import Path

import pytest

import greenrobin_stocks
from tests.docs_build import WITHOUT_DOCS
from tests.doctest_clients import SCRIPTS
from tests.signature_check.records import CALLER_BUILT

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[1]
_BACKTICKED = re.compile(r"`([A-Za-z_][A-Za-z0-9_]*)`")
_CLIENTS = {"Client", "AsyncClient"}
_UNSHIPPED = pytest.mark.skipif(
    WITHOUT_DOCS, reason="the sdist ships no docs/support.md or CONTRIBUTING.md"
)


def n7_passage() -> str:
    """N-7 in the API convention, from its heading to the next heading."""
    lines = (ROOT / "docs" / "api-convention.md").read_text(encoding="utf-8").splitlines()
    start = next(i for i, line in enumerate(lines) if line.startswith("### N-7 "))
    end = next(i for i in range(start + 1, len(lines)) if lines[i].startswith("#"))
    return "\n".join(lines[start:end])


def signature_check_bullet() -> str:
    """The bullet of ``CONTRIBUTING.md``'s Conventions that speaks of the signature check."""
    text = (ROOT / "CONTRIBUTING.md").read_text(encoding="utf-8")
    section = text.split("\n## Conventions\n", 1)[1].split("\n## ", 1)[0]
    bullets = re.split(r"\n(?=- )", section)
    (bullet,) = [b for b in bullets if "signature check" in b]
    return bullet


def support_opening() -> str:
    """``docs/support.md`` before its first section."""
    text = (ROOT / "docs" / "support.md").read_text(encoding="utf-8")
    return text.split("\n## ", 1)[0]


@pytest.mark.parametrize(
    "passage",
    [
        pytest.param(n7_passage, id="n7_passage"),
        pytest.param(signature_check_bullet, id="signature_check_bullet", marks=_UNSHIPPED),
        pytest.param(support_opening, id="support_opening", marks=_UNSHIPPED),
    ],
)
def test_the_passage_names_exactly_the_caller_built_types(passage: Callable[[], str]) -> None:
    text = passage()
    exported = set(greenrobin_stocks.__all__) - _CLIENTS

    named = {name for name in _BACKTICKED.findall(text) if name in exported}

    assert named == set(CALLER_BUILT)


# Docstring examples

_SOURCE = ROOT / "src" / "greenrobin_stocks"
_EXPORTED = set(greenrobin_stocks.__all__)
_BUILT_BY_CALLERS = _CLIENTS | set(CALLER_BUILT)
# The classes whose docstring example catches one from a call on ``rh`` and reads its
# attributes.
CAUGHT_ON_RH = (
    "DefaultAccountError",
    "MultipleProductAccountsError",
    "NoContractAccountError",
    "UnknownWatchlistError",
    "AmbiguousWatchlistError",
    "WatchlistKindError",
    "UnknownSymbolsError",
    "SymbolsNotInWatchlistError",
    "UnknownContractError",
    "UnknownSymbolError",
    "UnknownMarketError",
    "IncompleteResponseError",
    "UnknownQuoteSymbolsError",
    "QuoteStreamEndedError",
    "QuoteStreamTimeoutError",
)
_DOCUMENTED = (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)


@dataclass(frozen=True)
class Example:
    """One ``>>>`` example of a docstring under ``src/``, parsed."""

    where: str
    """The file and the line of the example's docstring."""
    owner: str
    """The name of the class, function or module whose docstring holds it."""
    tree: ast.Module


def _examples() -> Iterator[Example]:
    parser = doctest.DocTestParser()
    for path in sorted(_SOURCE.rglob("*.py")):
        module = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(module):
            if not isinstance(node, _DOCUMENTED):
                continue
            docstring = ast.get_docstring(node, clean=False)
            if docstring is None:
                continue
            owner = path.stem if isinstance(node, ast.Module) else node.name
            line = node.body[0].lineno
            where = f"{path.relative_to(ROOT)}:{line}"
            for example in parser.get_examples(docstring):
                yield Example(where, owner, ast.parse(example.source))


EXAMPLES = list(_examples())


def _called_name(call: ast.Call) -> str | None:
    if isinstance(call.func, ast.Name):
        return call.func.id
    if isinstance(call.func, ast.Attribute):
        return call.func.attr
    return None


def _is_name(node: ast.AST, name: str) -> bool:
    return isinstance(node, ast.Name) and node.id == name


def _calls_rh(statements: list[ast.stmt]) -> bool:
    return any(
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and _is_name(node.func.value, "rh")
        for statement in statements
        for node in ast.walk(statement)
    )


def _reads_an_attribute(statements: list[ast.stmt], name: str) -> bool:
    return any(
        isinstance(node, ast.Attribute) and _is_name(node.value, name)
        for statement in statements
        for node in ast.walk(statement)
    )


def _catches_from_rh(tree: ast.Module, cls: str) -> bool:
    """Whether a ``try`` calls a method on ``rh`` and its ``except cls as e`` reads ``e.x``."""
    return any(
        _calls_rh(node.body)
        and handler.name is not None
        and handler.type is not None
        and _is_name(handler.type, cls)
        and _reads_an_attribute(handler.body, handler.name)
        for node in ast.walk(tree)
        if isinstance(node, ast.Try)
        for handler in node.handlers
    )


def test_no_example_builds_an_exported_class_but_the_clients_and_the_caller_built_types():
    built = [
        f"{example.where}: {example.owner}'s example builds {name}"
        for example in EXAMPLES
        for node in ast.walk(example.tree)
        if isinstance(node, ast.Call)
        and (name := _called_name(node)) in _EXPORTED - _BUILT_BY_CALLERS
    ]

    assert built == []


@pytest.mark.parametrize("cls", CAUGHT_ON_RH)
def test_the_docstring_catches_the_class_from_a_call_on_rh_and_reads_its_attributes(cls: str):
    examples = [example.tree for example in EXAMPLES if example.owner == cls]

    assert any(_catches_from_rh(tree, cls) for tree in examples)


def test_each_script_belongs_to_an_exported_class_whose_docstring_calls_rh():
    calling_rh = {
        example.owner
        for example in EXAMPLES
        if any(_is_name(node, "rh") for node in ast.walk(example.tree))
    }

    assert set(SCRIPTS) <= _EXPORTED
    assert set(SCRIPTS) == calling_rh
