"""The records' JSON form across the child, and which problems make a surface unreadable."""

import json
from collections.abc import Callable
from typing import Any

import pytest

from tests.signature_check.conftest import method, param, sig, surface
from tests.signature_check.records import blocking_problems, surface_from_json, surface_to_json

pytestmark = pytest.mark.unit

SAMPLE = surface(
    version="4.1.0",
    exports={"Client": "client", "AsyncClient": "client", "Quote": "model", "Oops": "exception"},
    methods=(
        method(
            "Client",
            "get",
            param("symbol", "positional-only", annotation="str"),
            param("args", "var-positional"),
            param("info", "keyword-only", "None", "str | None"),
            param("extra", "var-keyword"),
            returns="list[Quote]",
        ),
        method("AsyncClient", "get", coroutine=True),
    ),
    constructors=(sig("Oops", "__init__", param("message", annotation="str"), returns="None"),),
    problems=("Oops.__init__: parameter state: annotation has no stable text: class x",),
)

Edit = Callable[[dict[str, object]], None]


def drop(*path: str | int) -> Edit:
    def edit(data: dict[str, object]) -> None:
        # The JSON as loaded: nested dicts and lists, indexed by the path's keys.
        target: Any = data
        for step in path[:-1]:
            target = target[step]
        del target[path[-1]]

    return edit


def put(path: tuple[str | int, ...], value: object) -> Edit:
    def edit(data: dict[str, object]) -> None:
        # The JSON as loaded: nested dicts and lists, indexed by the path's keys.
        target: Any = data
        for step in path[:-1]:
            target = target[step]
        target[path[-1]] = value

    return edit


def test_a_surface_reads_back_as_written() -> None:
    assert surface_from_json(surface_to_json(SAMPLE)) == SAMPLE


def test_the_json_carries_each_method_s_coroutine_flag_and_no_constructor_s() -> None:
    data: dict[str, Any] = json.loads(surface_to_json(SAMPLE))

    assert [item["coroutine"] for item in data["methods"]] == [False, True]
    assert [list(item) for item in data["constructors"]] == [
        ["owner", "name", "parameters", "returns"]
    ]


@pytest.mark.parametrize(
    ("edit", "named"),
    [
        (drop("version"), "version: missing"),
        (put(("version",), 4), "version: expected a string, got int"),
        (drop("exports"), "exports: missing"),
        (put(("exports",), {}), "exports: expected a list, got dict"),
        (put(("exports", 0), "Client"), "exports[0]: expected an object, got str"),
        (put(("exports", 2, "kind"), "class"), "exports[2].kind: expected one of client, model"),
        (put(("methods", 0, "owner"), None), "methods[0].owner: expected a string, got NoneType"),
        (put(("methods", 0, "parameters"), None), "methods[0].parameters: expected a list"),
        (
            put(("methods", 0, "parameters", 1, "kind"), "variadic"),
            "methods[0].parameters[1].kind: expected one of positional-only",
        ),
        (
            put(("methods", 0, "parameters", 0, "default"), 0),
            "methods[0].parameters[0].default: expected a string, got int",
        ),
        (put(("methods", 0, "returns"), []), "methods[0].returns: expected a string, got list"),
        (drop("methods", 1, "coroutine"), "methods[1].coroutine: missing"),
        (put(("methods", 0, "coroutine"), 1), "methods[0].coroutine: expected a boolean, got int"),
        (drop("constructors"), "constructors: missing"),
        (put(("constructors", 0, "name"), 1), "constructors[0].name: expected a string"),
        (put(("problems",), [3]), "problems[0]: expected a string, got int"),
    ],
)
def test_a_malformed_field_is_refused_naming_it(edit: Edit, named: str) -> None:
    data: dict[str, object] = json.loads(surface_to_json(SAMPLE))
    edit(data)

    with pytest.raises(ValueError, match="^" + named.replace("[", r"\[").replace("]", r"\]")):
        surface_from_json(json.dumps(data))


@pytest.mark.parametrize(
    ("text", "named"), [("[]", "surface: expected an object"), ("{", "not JSON")]
)
def test_text_that_is_not_a_surface_object_is_refused(text: str, named: str) -> None:
    with pytest.raises(ValueError, match=f"^{named}"):
        surface_from_json(text)


@pytest.mark.parametrize(
    "problem",
    [
        "Oops.__init__: parameter state: annotation has no stable text: class "
        "greenrobin_stocks._streaming.streams._Feed is not exported",
        "Client.get_quote: return: annotation has no stable text: form typing.Annotated is not "
        "listed",
    ],
)
def test_a_problem_about_an_annotation_alone_does_not_block(problem: str) -> None:
    assert blocking_problems([problem]) == ()


@pytest.mark.parametrize(
    "problem",
    [
        "Client.get: parameter span: default has no stable text: value of type object is not "
        "listed",
        "Client.get: annotations do not resolve: NameError: name 'Quote' is not defined",
        "Client.get: the rendered line holds a backtick",
        "Client.get: parameter span: annotation is odd",
        "Client.get: parameter span: annotation has no stable text:",
        "Client get: parameter span: annotation has no stable text: class x is not exported",
        "Client.get: parameter span: annotation has no stable text: x\nmore",
        "something new from the reader",
    ],
)
def test_every_other_problem_blocks(problem: str) -> None:
    assert blocking_problems([problem]) == (problem,)
