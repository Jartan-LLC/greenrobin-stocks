"""The migration guide agrees with the package: its name lists, its snippets and its rule names.

``docs/migrating.md`` lists every renamed and removed function and argument in the forms its
authoring comment defines. These tests read those lists and check each name against both
``Client`` and ``AsyncClient``, parse every ``python`` block, check every keyword a
``Client(...)`` or ``AsyncClient(...)`` call passes in a block or a code span and every name a
block imports from the package, and check that every rule ``trial.md``'s rule map names is a
guide rule heading or an entry kind. They check that each listed entry holds, not that the lists
are complete: the repository records no 3.4.0 signature to compare with, so a 3.4.0 function or
argument a list leaves out is for review to catch. A method whose ``**`` keywords are typed
``Unpack[...]`` lists that TypedDict's keys, or names it in its ``**`` entry, in which case the
TypedDict's ``Attributes:`` lists its keys in order. Each removed ``info`` argument's entry is
checked against the model it names: an entry that lists keys as only in ``.raw`` lists exactly
the keys the model's docstring keeps there, an entry that lists none is for a model whose
docstring keeps none, or points to the docstring, and every entry for one model reads the same.
The condition the blocks use to tell a refused order from one that may have been placed is run
against each status that decides it. The sdist ships no ``docs/migrating.md``, so the module is
skipped there.
"""

import ast
import inspect
import itertools
import re
import typing
from pathlib import Path

import pytest

import greenrobin_stocks
from greenrobin_stocks import (
    AsyncClient,
    Client,
    EarningsCall,
    OptionOrderExecution,
    OptionQuote,
    RequestRefusedError,
    RequestTimeoutError,
)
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

# The link to a Public names row an entry may end with, as the authoring comment gives it.
ROW_LINK = r"(?: \[Reason\]\(api-convention\.md#name-[a-z0-9-]+\)\.)?"
FUNCTION = re.compile(rf"`(?P<old>\w+)`: (?:renamed to `(?P<new>\w+)`\.{ROW_LINK}|removed; .+)")
ARGUMENT = re.compile(
    r"`(?P<function>\w+)`, argument `(?P<old>\w+)`: (?:"
    r"renamed to `(?P<new>\w+)`(?P<keyword_only>, keyword-only)?(?: and (?P<now_required>now"
    rf" required): .+|\.{ROW_LINK})"
    r"|removed; .+"
    r"|(?P<required>now required); .+)"
)
# A 4.0.0 call in an entry or a Write block, and a client built in a code span.
CALL = re.compile(r"\brh\.(\w+)\(")
CONSTRUCTOR_SPAN = re.compile(r"`(greenrobin_stocks\.(?:Async)?Client\([^`]*\))`")
DOC_KEYWORD = re.compile(r"^\s*- ``(\w+)``:", re.MULTILINE)
# A removed info argument, in one of the authoring comment's three forms: the model whose
# attributes replace it, then nothing, or the keys only in .raw (the model's own, or those of
# the nested model a holder such as "a quote's" names), or a pointer to the model's docstring.
INFO = re.compile(
    r"`(?P<function>\w+)`, argument `info`: removed; read the field as an attribute of the"
    r" `(?P<model>\w+)`(?: models)? it returns(?:"
    r", except (?:an? (?P<holder>\w+)'s )?(?P<keys>.+?), which (?:is|are) only in .+?"
    r"|(?P<pointer>; the keys `(?P=model)`'s docstring names as not modelled"
    r"(?:, (?P<among>.+?) among them,)? are only in (?:their|its) `\.raw`)"
    r")?\."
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


def typed_keywords(param: inspect.Parameter) -> type | None:
    """The ``TypedDict`` a ``**`` parameter is typed ``Unpack[...]`` with, else ``None``."""
    if param.kind is not inspect.Parameter.VAR_KEYWORD or (
        typing.get_origin(param.annotation) is not typing.Unpack
    ):
        return None
    return typing.get_args(param.annotation)[0]


def parameters(cls: type, name: str) -> dict[str, inspect.Parameter]:
    """The method's parameters, and the keywords it takes through ``**``, each optional.

    A ``**`` typed ``Unpack[...]`` takes its ``TypedDict``'s keys; any other takes the keywords
    its docstring lists as "- ``name``:".
    """
    method = getattr(cls, name)
    params = dict(inspect.signature(method).parameters)
    for param in list(params.values()):
        if param.kind is not inspect.Parameter.VAR_KEYWORD:
            continue
        if (typed := typed_keywords(param)) is not None:
            keywords = list(typed.__annotations__)
        else:
            keywords = DOC_KEYWORD.findall(inspect.getdoc(method) or "")
        for keyword in keywords:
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


def args_entry(doc: str, name: str) -> str:
    """The text of ``doc``'s Args entry for ``name``, its continuation lines included."""
    match = re.search(rf"^    {re.escape(name)}: .*(?:\n {{8}}.*)*", doc, re.MULTILINE)
    return match[0] if match else ""


def attribute_keys(cls: type) -> list[str]:
    """The names in ``cls``'s ``Attributes:`` section, in order."""
    _, _, section = (inspect.getdoc(cls) or "").partition("\nAttributes:\n")
    entries = itertools.takewhile(
        lambda line: not line or line.startswith(" "), section.split("\n")
    )
    return [match[1] for line in entries if (match := re.match(r"    (\w+):", line))]


@pytest.mark.parametrize("cls", CLIENTS)
def test_a_typed_keywords_docstring_lists_its_keys_or_names_a_typed_dict_that_does(cls: type):
    # An Unpack[...] TypedDict is what pyright holds a caller to: a docstring lists exactly its
    # keys, or its ** entry points to the TypedDict, whose Attributes: lists them.
    problems: dict[str, object] = {}
    checked: list[str] = []
    for name, method in inspect.getmembers(cls, callable):
        if name.startswith("_"):
            continue
        for param in inspect.signature(method).parameters.values():
            keywords = typed_keywords(param)
            if keywords is None:
                continue
            doc = inspect.getdoc(method) or ""
            listed = sorted(DOC_KEYWORD.findall(doc))
            checked.append(name)
            keys = list(keywords.__annotations__)
            if listed:
                if listed != sorted(keys):
                    problems[name] = (listed, sorted(keys))
            elif f"``{keywords.__name__}``" not in args_entry(doc, f"**{param.name}"):
                problems[name] = f"**{param.name} neither names {keywords.__name__} nor lists keys"
            elif attribute_keys(keywords) != keys:
                problems[name] = (keywords.__name__, attribute_keys(keywords), keys)

    assert checked, "no method takes **keywords: Unpack[...]"
    assert problems == {}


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


def info_matches() -> list[re.Match[str]]:
    matches = [INFO.fullmatch(entry) for entry in info_entries()]
    return [match for match in matches if match is not None]


def docstring(model: type) -> str:
    """The class docstring, joined onto one line."""
    return " ".join((model.__doc__ or "").split())


def kept_in_raw(model: type) -> set[str]:
    """The keys the docstring names in a sentence about ``.raw`` that the model doesn't model.

    Any phrasing counts ("came back ``null``", "aren't attributes", "stay reachable through
    ``.raw``, among them", "are in ``raw`` only"), so the list is every key a reader of the
    docstring learns is only in ``.raw``. The values ``null`` and ``None``, and a name the class
    has as an attribute, such as a property, are no keys.
    """
    sentences = re.split(r"(?<=\.) (?=[A-Z`])", docstring(model))
    named = {name for s in sentences if "raw``" in s for name in re.findall(r"``(\w+)``", s)}
    return {
        name
        for name in named - {"null", "None"}
        if name not in declared_fields(model) and not hasattr(model, name)
    }


def test_every_info_entry_is_in_a_form_the_key_checks_read():
    unread = [entry for entry in info_entries() if INFO.fullmatch(entry) is None]

    assert info_entries() != []
    assert unread == []


def test_an_info_entry_that_lists_keys_in_raw_lists_exactly_those_its_model_keeps_there():
    problems: list[str] = []
    for match in info_matches():
        if match["keys"] is None:
            continue
        holder = match["holder"]
        model = HOLDERS[holder] if holder else getattr(greenrobin_stocks, match["model"])
        listed = set(re.findall(r"`(\w+)`", match["keys"]))
        if listed != kept_in_raw(model):
            problems.append(f"{match['function']}: {sorted(listed ^ kept_in_raw(model))}")

    assert problems == []


def test_an_info_entry_that_lists_no_key_is_for_a_model_that_keeps_none_in_raw():
    problems = [
        f"{match['function']}: {sorted(kept_in_raw(model))}"
        for match in info_matches()
        if match["keys"] is None
        and match["pointer"] is None
        and kept_in_raw(model := getattr(greenrobin_stocks, match["model"]))
    ]

    assert problems == []


def test_an_info_entry_that_points_to_the_docstring_names_only_keys_it_names_unmodelled():
    problems: list[str] = []
    for match in info_matches():
        if match["pointer"] is None:
            continue
        model = getattr(greenrobin_stocks, match["model"])
        if not kept_in_raw(model):
            problems.append(f"{match['function']}: the docstring keeps no key in .raw")
        problems.extend(
            f"{match['function']}: {key}"
            for key in re.findall(r"`(\w+)`", match["among"] or "")
            if key in declared_fields(model) or f"``{key}``" not in docstring(model)
        )

    assert problems == []


def test_the_info_entries_for_one_model_read_the_same():
    forms: dict[str, set[str]] = {}
    for match in info_matches():
        form = match.group(0).split(" it returns", 1)[1]
        forms.setdefault(match["model"], set()).add(form.replace(" its ", " their "))

    assert {model: tails for model, tails in forms.items() if len(tails) > 1} == {}


def refusal_conditions() -> list[ast.expr]:
    """Each block's condition that takes a ``RequestRefusedError`` as "not placed"."""
    return [
        node.test
        for block in PYTHON_BLOCK.findall(guide())
        for node in ast.walk(ast.parse(block))
        if isinstance(node, ast.If) and "RequestRefusedError" in ast.unparse(node.test)
    ]


def taken_as_refused(error: Exception) -> set[object]:
    """What each such condition gives for ``error``."""
    names = {"error": error, "isinstance": isinstance, "RequestRefusedError": RequestRefusedError}
    return {
        eval(compile(ast.Expression(test), "migrating.md", "eval"), names)  # noqa: S307 -- the guide's own condition
        for test in refusal_conditions()
    }


def test_the_blocks_that_sort_a_failure_share_one_condition():
    conditions = {ast.unparse(test) for test in refusal_conditions()}

    assert len(conditions) == 1, conditions


# A 408 or 409 may answer a POST Robinhood took, so the guide must not take it as refused.
@pytest.mark.parametrize(
    ("status", "refused"),
    [
        (None, True),
        (400, True),
        (401, True),
        (429, True),
        (499, True),
        (408, False),
        (409, False),
        (302, False),
        (500, False),
        (503, False),
    ],
)
def test_the_guide_takes_as_refused_only_a_4xx_other_than_408_or_409(
    status: int | None, refused: bool
):
    error = RequestRefusedError(
        method="POST", url="https://api.robinhood.com/orders/", status=status
    )

    assert taken_as_refused(error) == {refused}


def test_the_guide_takes_a_timeout_as_maybe_placed():
    error = RequestTimeoutError(method="POST", url="https://api.robinhood.com/orders/")

    assert taken_as_refused(error) == {False}
