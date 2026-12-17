"""The account documents' and watchlists' layout: named values, one check each, one pass.

A listed document travels with its list position as one named value, never as a tuple; the
optional name has one check; the symbol edits read their refs once; the items reads pass on the
name ``check_text`` returns.
"""

import ast
from pathlib import Path

import pytest

from greenrobin_stocks._documents._account_documents import routines
from greenrobin_stocks._documents._watchlists import edits, items

pytestmark = pytest.mark.unit


def tree_of(module: object) -> ast.Module:
    source = Path(getattr(module, "__file__", "")).read_text()
    return ast.parse(source)


def function(tree: ast.Module, name: str) -> ast.FunctionDef:
    return next(
        node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == name
    )


def names_in(node: ast.AST) -> set[str]:
    return {child.id for child in ast.walk(node) if isinstance(child, ast.Name)}


# A listed document is one named value


def test_no_tuple_annotation_in_the_routines_holds_a_record():
    records = [
        ast.unparse(node)
        for node in ast.walk(tree_of(routines))
        if isinstance(node, ast.Subscript)
        and isinstance(node.value, ast.Name)
        and node.value.id == "tuple"
        and names_in(node.slice) & {"JSONValue", "Document"}
    ]

    assert records == []


@pytest.mark.parametrize("name", ["_account_items", "_downloads_to_save"])
def test_the_listed_documents_travel_as_the_named_value(name: str):
    signature = function(tree_of(routines), name)
    annotations = [arg.annotation for arg in signature.args.args if arg.annotation is not None]

    assert any("_Listed" in names_in(node) for node in [*annotations, signature.returns] if node)


# One check for the optional name


def test_the_optional_name_and_doctype_have_the_one_check_and_no_other():
    tree = tree_of(routines)
    checked = {
        ast.literal_eval(node.args[0])
        for node in ast.walk(tree)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id == "check_optional_text"
    }
    # Every type check is in ``_inputs.text_input``: a second optional-name check here would raise TypeError.
    type_errors = [
        ast.unparse(node)
        for node in ast.walk(tree)
        if isinstance(node, ast.Raise)
        and node.exc is not None
        and "TypeError" in names_in(node.exc)
    ]

    assert checked == {"file_name", "doctype"}
    assert type_errors == []


# The symbol edits read their refs once


def test_the_symbol_edits_iterate_over_the_refs_once():
    body = function(tree_of(edits), "_instruments_to_add")
    iterables = [
        node.iter for node in ast.walk(body) if isinstance(node, ast.For | ast.comprehension)
    ]

    assert ["refs" in names_in(node) for node in iterables].count(True) == 1


# The items reads pass on the checked name


@pytest.mark.parametrize("name", ["watchlist_items", "option_watchlist_items"])
def test_the_items_reads_pass_on_the_checked_name(name: str):
    body = function(tree_of(items), name)
    checked = {
        target.id
        for node in ast.walk(body)
        if isinstance(node, ast.Assign)
        and isinstance(node.value, ast.Call)
        and ast.unparse(node.value.func) == "check_text"
        for target in node.targets
        if isinstance(target, ast.Name)
    }
    resolved = next(
        node
        for node in ast.walk(body)
        if isinstance(node, ast.Call) and ast.unparse(node.func) == "resolve_list_id_of_kind"
    )

    assert not any(
        isinstance(node, ast.Expr)
        and isinstance(node.value, ast.Call)
        and ast.unparse(node.value.func) == "check_text"
        for node in ast.walk(body)
    )
    assert ast.unparse(resolved.args[1]) in checked
