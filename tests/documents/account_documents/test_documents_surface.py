"""The documents' public surface (AC-001-8, AC-002-8), the slot composition and its imports.

The whole-surface test (``tests/client/test_surface.py``) also checks the three methods and
``Document`` against the convention, and the two clients' parity, with no edit.
"""

import ast
import inspect
import os
import sys
from pathlib import Path
from types import ModuleType

import pytest

import greenrobin_stocks
from greenrobin_stocks import AsyncClient, Client, Document, _documents
from greenrobin_stocks._core import AsyncCore, SyncCore
from greenrobin_stocks._documents import _account_documents, _export, _watchlists

pytestmark = pytest.mark.unit

CLIENTS = [pytest.param(Client, id="Client"), pytest.param(AsyncClient, id="AsyncClient")]
KEYWORD = inspect.Parameter.KEYWORD_ONLY
POSITIONAL = inspect.Parameter.POSITIONAL_OR_KEYWORD
DIRPATH = str | os.PathLike[str] | None

# Each method's parameters after self: (name, kind, default, annotation).
SIGNATURES = {
    "get_documents": ([("account_number", KEYWORD, None, str | None)], list[Document]),
    "download_document": (
        [
            ("url", POSITIONAL, inspect.Parameter.empty, str),
            ("name", KEYWORD, None, str | None),
            ("dirpath", KEYWORD, None, DIRPATH),
        ],
        Path,
    ),
    "download_all_documents": (
        [
            ("doctype", KEYWORD, None, str | None),
            ("dirpath", KEYWORD, None, DIRPATH),
            ("account_number", KEYWORD, None, str | None),
        ],
        list[Path],
    ),
}

# PD-8: what each method's docstring must say.
DOCSTRING_WORDS = {
    "get_documents": ["account_number", "[]", "LoginRequiredError", "RequestFailedError"],
    "download_document": [
        "robin_documents",
        ".pdf",
        "replaced",
        "absolute",
        "ValueError",
        "LoginRequiredError",
        "RequestFailedError",
    ],
    "download_all_documents": [
        "robin_documents",
        ".pdf",
        "replaced",
        "absolute",
        "ValueError",
        "LoginRequiredError",
        "RequestFailedError",
        "stay",
        "[]",
    ],
}

PACKAGE = Path(_documents.__file__).parent
ALLOWED_PACKAGES = (
    "greenrobin_stocks._core",
    "greenrobin_stocks._request",
    "greenrobin_stocks._models.base",
    "greenrobin_stocks._documents",
)


# AC-001-8, AC-002-8: the signatures, the same on both clients


@pytest.mark.parametrize("cls", CLIENTS)
@pytest.mark.parametrize("name", list(SIGNATURES))
def test_each_method_has_its_signature(cls: type, name: str):
    method = getattr(cls, name)
    signature = inspect.signature(method)
    expected_parameters, expected_return = SIGNATURES[name]

    parameters = list(signature.parameters.values())[1:]

    assert [(p.name, p.kind, p.default, p.annotation) for p in parameters] == expected_parameters
    assert signature.return_annotation == expected_return
    assert "info" not in signature.parameters
    assert inspect.iscoroutinefunction(method) is (cls is AsyncClient)


@pytest.mark.parametrize("cls", CLIENTS)
@pytest.mark.parametrize("name", list(DOCSTRING_WORDS))
def test_each_docstring_says_what_the_caller_needs(cls: type, name: str):
    docstring = inspect.getdoc(getattr(cls, name)) or ""

    missing = [word for word in DOCSTRING_WORDS[name] if word not in docstring]

    assert missing == []


@pytest.mark.parametrize("name", list(SIGNATURES))
def test_the_twins_share_a_docstring(name: str):
    assert inspect.getdoc(getattr(Client, name)) == inspect.getdoc(getattr(AsyncClient, name))


def test_document_is_exported_from_the_package():
    assert greenrobin_stocks.Document is Document
    assert "Document" in greenrobin_stocks.__all__
    assert Document.__module__.startswith("greenrobin_stocks._documents._account_documents")


# SLOT-COMPOSITION: one composition over the three sub-packages


def test_the_mixins_derive_from_the_three_sub_packages_in_order():
    assert _documents.SyncMethods.__mro__[1:4] == (
        _account_documents.SyncMethods,
        _watchlists.SyncMethods,
        _export.SyncMethods,
    )
    assert _documents.AsyncMethods.__mro__[1:4] == (
        _account_documents.AsyncMethods,
        _watchlists.AsyncMethods,
        _export.AsyncMethods,
    )


def own_members(cls: type) -> set[str]:
    return {name for name in vars(cls) if name not in {"__module__", "__doc__", "__qualname__"}}


@pytest.mark.parametrize(
    "cls", [_documents.SyncMethods, _documents.AsyncMethods], ids=["sync", "async"]
)
def test_the_composite_mixins_define_no_member(cls: type):
    assert own_members(cls) <= {"__firstlineno__", "__static_attributes__"}


def test_the_exports_merge_in_sub_package_order():
    merged = _account_documents.__all__ + _watchlists.__all__ + _export.__all__

    assert _documents.__all__ == merged
    assert "Document" in _account_documents.__all__
    assert _documents.Document is Document


def test_the_hook_and_section_are_empty():
    assert _documents.CLIENT_DOC == ""
    with Client() as client:
        assert _documents.construct(client._state) is None


def test_the_account_documents_mixins_hold_the_three_methods():
    methods = set(SIGNATURES)

    assert own_members(_account_documents.SyncMethods) & methods == methods
    assert own_members(_account_documents.AsyncMethods) & methods == methods
    assert issubclass(_account_documents.SyncMethods, SyncCore)
    assert issubclass(_account_documents.AsyncMethods, AsyncCore)


# EMPTY-SUBPACKAGES: the watchlists and the export are created as core-based mixins holding
# none of this scope's names; their own scopes fill them and prove what they add (R-37)


@pytest.mark.parametrize("package", [_watchlists, _export], ids=["watchlists", "export"])
def test_the_other_sub_packages_hold_none_of_this_scopes_names(package: ModuleType):
    sync, asynchronous = package.SyncMethods, package.AsyncMethods

    assert issubclass(sync, SyncCore)
    assert issubclass(asynchronous, AsyncCore)
    assert "Document" not in package.__all__
    assert not hasattr(package, "Document")
    assert own_members(sync).isdisjoint(SIGNATURES)
    assert own_members(asynchronous).isdisjoint(SIGNATURES)
    assert "CAP-013 Scope" in (package.__doc__ or "")


# NO-INTERIM-IMPORT: the slot imports the stdlib, the core, the request path and the
# model base only


def imported_modules(source: Path) -> list[str]:
    tree = ast.parse(source.read_text(), filename=str(source))
    names: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.extend(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            assert node.level == 0, f"{source}: relative import"
            names.append(node.module or "")
    return names


def is_allowed(module: str) -> bool:
    if module.split(".", maxsplit=1)[0] in sys.stdlib_module_names:
        return True
    return any(
        module == allowed or module.startswith(f"{allowed}.") for allowed in ALLOWED_PACKAGES
    )


def test_the_slot_imports_no_interim_module():
    # This scope's files only: the watchlists and the export prove their own imports.
    sources = [PACKAGE / "__init__.py", *sorted((PACKAGE / "_account_documents").rglob("*.py"))]
    assert len(sources) == len(set(sources)) > 4

    refused = [
        f"{source.relative_to(PACKAGE)}: {module}"
        for source in sources
        for module in imported_modules(source)
        if not is_allowed(module)
    ]

    assert refused == []


@pytest.mark.parametrize(
    "module",
    [
        "greenrobin_stocks.globals",
        "greenrobin_stocks.documents",
        "greenrobin_stocks._clients",
        "greenrobin_stocks",
        "httpx2",
    ],
)
def test_the_import_check_refuses_other_modules(module: str):
    assert not is_allowed(module)
