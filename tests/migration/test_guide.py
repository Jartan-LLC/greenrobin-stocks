"""The migration guide agrees with the package: its name lists, its snippets and its rule names.

``docs/migrating.md`` lists every renamed and removed function and argument in the forms its
authoring comment defines. These tests read those lists and check each name against both
``Client`` and ``AsyncClient``, parse every ``python`` block, check every keyword a
``Client(...)`` or ``AsyncClient(...)`` call passes in a block or a code span and every name a
block imports from the package, and check that every rule ``trial.md``'s rule map names is a
guide rule heading or an entry kind. They check that each listed entry holds, not that the lists
are complete: the repository records no 3.4.0 signature to compare with, so a 3.4.0 function or
argument a list leaves out is for review to catch. A method's ``**`` keywords are read from its
docstring, so a test checks that list against the keys of the ``Unpack[...]`` TypedDict the
method types them with. Each ``info`` entry that names keys as only in ``.raw`` is checked
against the model it names: no key may be a declared field, each must be named in the model's
docstring, and every entry for one model must name the same keys. The sdist ships no
``docs/migrating.md``, so the module is skipped there.
"""

import ast
import inspect
import re
import typing
from pathlib import Path

import pytest

import greenrobin_stocks
from greenrobin_stocks import AsyncClient, Client, EarningsCall, OptionOrderExecution, OptionQuote
from greenrobin_stocks._models.base import declared_fields
from tests.docs_build import WITHOUT_DOCS
from tests.migration.record import RECORD, rule_map

DOCS = Path(__file__).parents[2] / "docs"
GUIDE = DOCS / "migrating.md"

pytestmark = [
    pytest.mark.unit,
    pytest.mark.skipif(WITHOUT_DOCS, reason="the sdist ships no docs/migrating.md"),
]

CLIENTS = [Client, AsyncClient]
ENTRY_KINDS = {"renamed function", "removed function", "renamed argument", "removed argument"}

FUNCTION = re.compile(r"`(?P<old>\w+)`: (?:renamed to `(?P<new>\w+)`\.|removed; .+)")
ARGUMENT = re.compile(
    r"`(?P<function>\w+)`, argument `(?P<old>\w+)`: (?:"
    r"renamed to `(?P<new>\w+)`(?P<keyword_only>, keyword-only)?(?: and (?P<now_required>now"
    r" required): .+|\.)"
    r"|removed; .+"
    r"|(?P<required>now required); .+)"
)
# A 4.0.0 call in an entry or a Write block, and a client built in a code span.
CALL = re.compile(r"\brh\.(\w+)\(")
CONSTRUCTOR_SPAN = re.compile(r"`(greenrobin_stocks\.(?:Async)?Client\([^`]*\))`")
DOC_KEYWORD = re.compile(r"^\s*- ``(\w+)``:", re.MULTILINE)
# A removed info argument: the model whose attributes replace it, and the keys only in .raw,
# the model's own or those of the nested model a holder ("a quote's") names.
INFO = re.compile(
    r"`(?P<function>\w+)`, argument `info`: removed; read the field as an attribute of the"
    r" `(?P<model>\w+)`(?: models)? it returns(?:, except (?:an? (?P<holder>\w+)'s )?"
    r"(?P<keys>.+?), which (?:is|are) only in .+?)?\."
)
HOLDERS: dict[str, type] = {
    "call": EarningsCall,
    "execution": OptionOrderExecution,
    "quote": OptionQuote,
}
PYTHON_BLOCK = re.compile(r"^```python\n(.*?)^```$", re.MULTILINE | re.DOTALL)


def guide() -> str:
    return GUIDE.read_text(encoding="utf-8")


def section(text: str, heading: str) -> str:
    """The body under ``heading`` up to the next heading of its level or above."""
    level = len(heading.split(" ", 1)[0])
    body = text.split(f"\n{heading}\n", 1)[1]
    return re.split(rf"^#{{1,{level}}} ", body, maxsplit=1, flags=re.MULTILINE)[0]


def entries(heading: str) -> list[str]:
    """The list items under ``heading``, each joined onto one line."""
    body = section(guide(), f"### {heading}").strip()
    strays = [line for line in body.splitlines() if not line.startswith(("- ", "  "))]
    assert strays == [], f"{heading}: lines that are not list items"
    return [" ".join(item.split()) for item in ("\n" + body).split("\n- ")[1:]]


def parsed(pattern: re.Pattern[str], heading: str) -> list[re.Match[str]]:
    matches: list[re.Match[str]] = []
    for entry in entries(heading):
        match = pattern.fullmatch(entry)
        assert match is not None, f"{heading}: not in a form the authoring comment defines: {entry}"
        matches.append(match)
    return matches


def function_renames() -> dict[str, str]:
    return {m["old"]: m["new"] for m in parsed(FUNCTION, "Functions") if m["new"] is not None}


def parameters(cls: type, name: str) -> dict[str, inspect.Parameter]:
    """The method's parameters, and the keywords its docstring lists when it takes ``**``."""
    method = getattr(cls, name)
    params = dict(inspect.signature(method).parameters)
    if any(param.kind is inspect.Parameter.VAR_KEYWORD for param in params.values()):
        # Such a method lists each keyword it takes as "- ``name``:", each optional.
        for keyword in DOC_KEYWORD.findall(inspect.getdoc(method) or ""):
            params[keyword] = inspect.Parameter(
                keyword, inspect.Parameter.KEYWORD_ONLY, default=None
            )
    return params


def write_blocks(text: str) -> list[str]:
    """The ``python`` blocks that follow a ``Write:`` line: 4.0.0 code."""
    return re.findall(r"^Write:\n\n```python\n(.*?)^```$", text, re.MULTILINE | re.DOTALL)


def _called_name(func: ast.expr) -> str:
    """The name ``f`` of a call to ``f(...)`` or ``x.f(...)``; empty for any other callee."""
    match func:
        case ast.Attribute(attr=name) | ast.Name(id=name):
            return name
        case _:
            return ""


def package_problems(source: str) -> list[str]:
    """The client keywords and imported names in ``source`` that the package lacks."""
    problems: list[str] = []
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.ImportFrom) and node.module == "greenrobin_stocks":
            problems += [
                f"imports {alias.name}, which the package doesn't export"
                for alias in node.names
                if alias.name not in greenrobin_stocks.__all__
            ]
        if not isinstance(node, ast.Call):
            continue
        built = _called_name(node.func)
        cls = {"Client": Client, "AsyncClient": AsyncClient}.get(built)
        if cls is None:
            continue
        init = parameters(cls, "__init__")
        problems += [
            f"{built}({keyword.arg}=...): {built} has no such parameter"
            for keyword in node.keywords
            if keyword.arg is not None and keyword.arg not in init
        ]
    return problems


@pytest.mark.parametrize("cls", CLIENTS)
def test_a_typed_keywords_docstring_list_is_its_typed_dicts_keys(cls: type):
    # parameters() reads ** keywords from the docstring; an Unpack[...] TypedDict is what
    # pyright holds a caller to, so the two lists must agree.
    lists: dict[str, tuple[list[str], list[str]]] = {}
    for name, method in inspect.getmembers(cls, callable):
        if name.startswith("_"):
            continue
        for param in inspect.signature(method).parameters.values():
            if param.kind is inspect.Parameter.VAR_KEYWORD and (
                typing.get_origin(param.annotation) is typing.Unpack
            ):
                (keywords,) = typing.get_args(param.annotation)
                listed = DOC_KEYWORD.findall(inspect.getdoc(method) or "")
                lists[name] = (sorted(listed), sorted(keywords.__annotations__))

    assert lists, "no method takes **keywords: Unpack[...]"
    assert {name: pair for name, pair in lists.items() if pair[0] != pair[1]} == {}


def test_both_lists_are_in_3_4_0_name_order():
    functions = [m["old"] for m in parsed(FUNCTION, "Functions")]
    arguments = [(m["function"], m["old"]) for m in parsed(ARGUMENT, "Arguments")]

    assert functions == sorted(functions)
    assert arguments == sorted(arguments)


@pytest.mark.parametrize("cls", CLIENTS)
def test_each_function_entry_matches_the_client(cls: type):
    problems: list[str] = []
    for match in parsed(FUNCTION, "Functions"):
        if hasattr(cls, match["old"]):
            problems.append(f"{match['old']}: listed as gone, but the client has it")
        if match["new"] is not None and not hasattr(cls, match["new"]):
            problems.append(f"{match['old']}: renamed to {match['new']}, which the client lacks")

    assert problems == []


@pytest.mark.parametrize("cls", CLIENTS)
def test_each_argument_entry_matches_the_method(cls: type):
    renames = function_renames()
    problems: list[str] = []
    for match in parsed(ARGUMENT, "Arguments"):
        name = renames.get(match["function"], match["function"])
        entry = f"{match['function']}, argument {match['old']}"
        if not hasattr(cls, name):
            problems.append(f"{entry}: the client has no {name}")
            continue
        params = parameters(cls, name)
        new = match["new"] or (match["old"] if match["required"] else None)
        if match["new"] is not None and match["old"] in params:
            problems.append(f"{entry}: the old name is still a parameter")
        if new is None:
            if match["old"] in params:
                problems.append(f"{entry}: listed as removed, but it is still a parameter")
            continue
        if new not in params:
            problems.append(f"{entry}: {name} has no parameter {new}")
            continue
        if match["keyword_only"] and params[new].kind is not inspect.Parameter.KEYWORD_ONLY:
            problems.append(f"{entry}: {new} is not keyword-only")
        required = match["now_required"] or match["required"]
        if required and params[new].default is not inspect.Parameter.empty:
            problems.append(f"{entry}: {new} has a default")

    assert problems == []


@pytest.mark.parametrize("cls", CLIENTS)
def test_every_4_0_0_name_the_guide_writes_exists(cls: type):
    text = guide()
    lists = section(text, "## Renamed and removed names")
    called = set(CALL.findall(lists)) | {
        name for block in write_blocks(text) for name in CALL.findall(block)
    }

    assert called, "no rh.<name>( call found"
    assert sorted(name for name in called if not hasattr(cls, name)) == []


def test_every_write_line_opens_a_python_block():
    text = guide()

    assert len(write_blocks(text)) == len(re.findall(r"^Write:", text, re.MULTILINE))


def test_every_python_block_parses():
    blocks = PYTHON_BLOCK.findall(guide())

    assert blocks, "no python block found"
    for block in blocks:
        ast.parse(block)


def test_every_client_keyword_and_import_the_guide_writes_exists():
    text = guide()
    sources = PYTHON_BLOCK.findall(text) + CONSTRUCTOR_SPAN.findall(text)

    assert CONSTRUCTOR_SPAN.findall(text), "no greenrobin_stocks.Client(...) code span found"
    assert [problem for source in sources for problem in package_problems(source)] == []


def test_the_package_check_sees_every_keyword_and_imported_name():
    source = (
        "from greenrobin_stocks import Client, get_quotes\n"
        "rh = greenrobin_stocks.AsyncClient(\n    timeout=5,\n    pickle_path='x',\n)\n"
        "Client(scope='internal', mfa=1)\n"
    )

    assert package_problems(source) == [
        "imports get_quotes, which the package doesn't export",
        "AsyncClient(pickle_path=...): AsyncClient has no such parameter",
        "Client(mfa=...): Client has no such parameter",
    ]


def test_every_rule_the_trial_maps_is_a_guide_rule_or_an_entry_kind():
    headings = {
        line.removeprefix("### ")
        for line in section(guide(), "## Rules").splitlines()
        if line.startswith("### ")
    }
    named = {
        rule
        for row in rule_map(RECORD.read_text("utf-8")).values()
        for rule in row.rules.split("; ")
    }

    assert sorted(named - headings - ENTRY_KINDS) == []


def info_entries() -> list[str]:
    return [entry for entry in entries("Arguments") if ", argument `info`: " in entry]


def test_every_info_entry_is_in_the_form_the_key_checks_read():
    unread = [entry for entry in info_entries() if INFO.fullmatch(entry) is None]

    assert info_entries() != []
    assert unread == []


def test_each_key_an_info_entry_puts_in_raw_is_no_field_and_is_named_in_its_models_docstring():
    problems: list[str] = []
    for match in map(INFO.fullmatch, info_entries()):
        assert match is not None
        if match["keys"] is None:
            continue
        holder = match["holder"]
        model = HOLDERS[holder] if holder else getattr(greenrobin_stocks, match["model"])
        for key in re.findall(r"`(\w+)`", match["keys"]):
            entry = f"{match['function']}: {model.__name__}.{key}"
            if key in declared_fields(model):
                problems.append(f"{entry} is a declared field")
            if f"``{key}``" not in (model.__doc__ or ""):
                problems.append(f"{entry} isn't named in the model's docstring")

    assert problems == []


def test_the_info_entries_for_one_model_put_the_same_keys_in_raw():
    excepted: dict[str, set[str | None]] = {}
    for match in map(INFO.fullmatch, info_entries()):
        assert match is not None
        excepted.setdefault(match["model"], set()).add(
            None if match["keys"] is None else f"{match['holder']}: {match['keys']}"
        )

    assert {model: keys for model, keys in excepted.items() if len(keys) > 1} == {}
