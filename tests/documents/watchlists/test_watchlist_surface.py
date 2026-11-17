"""The watchlist methods' public surface (AC-001-5, AC-002-6), Scope 3's names and the imports.

The whole-surface test (``tests/client/test_surface.py``) also checks the methods and the
exported classes against the convention, and the two clients' parity, with no edit.
"""

import ast
import inspect
import sys
from collections.abc import Iterable
from pathlib import Path

import pytest

import greenrobin_stocks
from greenrobin_stocks import (
    AmbiguousWatchlistError,
    AsyncClient,
    Client,
    GreenrobinStocksError,
    UnknownSymbolsError,
    UnknownWatchlistError,
    Watchlist,
    WatchlistEdit,
    WatchlistItem,
    _documents,
)
from greenrobin_stocks._documents import _watchlists
from greenrobin_stocks._models.base import build

pytestmark = pytest.mark.unit

CLIENTS = [pytest.param(Client, id="Client"), pytest.param(AsyncClient, id="AsyncClient")]
POSITIONAL = inspect.Parameter.POSITIONAL_OR_KEYWORD
KEYWORD = inspect.Parameter.KEYWORD_ONLY

# Each method's parameters after self: (name, kind, default, annotation), and its return.
Parameter = tuple[str, object, object, object]
EDIT_PARAMETERS: list[Parameter] = [
    ("input_symbols", POSITIONAL, inspect.Parameter.empty, str | Iterable[str]),
    ("name", KEYWORD, "My First List", str),
]
SIGNATURES: dict[str, tuple[list[Parameter], object]] = {
    "get_all_watchlists": ([], list[Watchlist]),
    "get_watchlist_by_name": (
        [("name", POSITIONAL, inspect.Parameter.empty, str)],
        list[WatchlistItem],
    ),
    "post_symbols_to_watchlist": (EDIT_PARAMETERS, list[WatchlistEdit | None]),
    "delete_symbols_from_watchlist": (EDIT_PARAMETERS, list[WatchlistEdit | None]),
}

EDIT_DOCSTRING_WORDS = [
    "one POST per symbol",
    "UnknownWatchlistError",
    "AmbiguousWatchlistError",
    "UnknownSymbolsError",
    "TypeError",
    "ValueError",
    "LoginRequiredError",
    "RequestFailedError",
    "stay",
    "None",
    "[]",
]

# PD-9: what each method's docstring must say.
DOCSTRING_WORDS = {
    "get_all_watchlists": [
        "LoginRequiredError",
        "RequestFailedError",
        "UnreadableFieldError",
        "[]",
    ],
    "get_watchlist_by_name": [
        "exactly",
        "UnknownWatchlistError",
        "AmbiguousWatchlistError",
        "TypeError",
        "ValueError",
        "LoginRequiredError",
        "RequestFailedError",
        "[]",
    ],
    "post_symbols_to_watchlist": EDIT_DOCSTRING_WORDS,
    "delete_symbols_from_watchlist": EDIT_DOCSTRING_WORDS,
}

# The scope's exports, in their order in the sub-package's __all__ (SD-1).
EXPORTS = [
    "Watchlist",
    "WatchlistItem",
    "WatchlistEdit",
    "UnknownWatchlistError",
    "AmbiguousWatchlistError",
    "UnknownSymbolsError",
]

# The package-private names Scope 3 imports from the sub-package root.
SCOPE_3_NAMES = [
    "LISTS_URL",
    "ITEMS_URL",
    "check_name",
    "read_watchlists",
    "resolve_watchlist",
    "list_id_of",
]

PACKAGE = Path(_watchlists.__file__).parent
ALLOWED_PACKAGES = (
    "greenrobin_stocks._core",
    "greenrobin_stocks._request",
    "greenrobin_stocks._models.base",
    "greenrobin_stocks._documents._watchlists",
)
# The slot root only: its sub-packages are reached through it.
ALLOWED_MODULES = ("greenrobin_stocks._market_data",)


# AC-001-5: the signatures, the same on both clients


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


@pytest.mark.parametrize("name", list(SIGNATURES))
def test_the_methods_belong_to_the_watchlists_mixins(name: str):
    assert name in vars(_watchlists.SyncMethods)
    assert name in vars(_watchlists.AsyncMethods)


# Exports: each class from the package root, in the sub-package's order (R-37: a subset)


def test_the_exports_keep_their_order_in_the_sub_package():
    positions = [_watchlists.__all__.index(name) for name in EXPORTS]

    assert positions == sorted(positions)


@pytest.mark.parametrize("name", EXPORTS)
def test_each_class_is_exported_from_the_package(name: str):
    cls = getattr(_watchlists, name)

    assert getattr(greenrobin_stocks, name) is cls
    assert name in greenrobin_stocks.__all__
    assert cls.__module__.startswith("greenrobin_stocks._documents._watchlists.")


# ERROR-SHAPES: the two name errors


@pytest.mark.parametrize(
    ("cls", "message"),
    [
        pytest.param(UnknownWatchlistError, "no watchlist is named 'Tech'", id="unknown"),
        pytest.param(AmbiguousWatchlistError, "several watchlists are named 'Tech'", id="shared"),
    ],
)
def test_each_name_error_carries_the_name(
    cls: type[UnknownWatchlistError | AmbiguousWatchlistError], message: str
):
    error = cls("Tech")

    assert error.name == "Tech"
    assert str(error) == message
    assert error.args == (message,)
    assert isinstance(error, GreenrobinStocksError)
    assert not issubclass(UnknownWatchlistError, AmbiguousWatchlistError)
    assert not issubclass(AmbiguousWatchlistError, UnknownWatchlistError)


@pytest.mark.parametrize(
    ("symbols", "expected", "message"),
    [
        pytest.param(
            ["ZZZZ", "YYYY"],
            ("ZZZZ", "YYYY"),
            "Robinhood doesn't know the symbols 'ZZZZ', 'YYYY'; the watchlist was not changed",
            id="two",
        ),
        pytest.param(
            iter(["ZZZZ"]),
            ("ZZZZ",),
            "Robinhood doesn't know the symbols 'ZZZZ'; the watchlist was not changed",
            id="one-from-an-iterator",
        ),
    ],
)
def test_the_unknown_symbols_error_carries_every_symbol(
    symbols: Iterable[str], expected: tuple[str, ...], message: str
):
    error = UnknownSymbolsError(symbols)

    assert error.symbols == expected
    assert str(error) == message
    assert error.args == (message,)
    assert isinstance(error, GreenrobinStocksError)
    assert not issubclass(UnknownSymbolsError, greenrobin_stocks.UnknownSymbolError)


def test_the_edit_reply_declares_no_field_and_keeps_the_reply():
    reply = {"id": "synthetic", "anything": [1, 2]}

    edit = build(WatchlistEdit, reply)

    assert edit.raw == reply
    assert not hasattr(edit, "anything")


# SCOPE-3-NAMES: bound at the sub-package root, in no __all__


@pytest.mark.parametrize("name", SCOPE_3_NAMES)
def test_scope_3s_names_are_bound_and_not_exported(name: str):
    assert hasattr(_watchlists, name)
    assert name not in _watchlists.__all__
    assert name not in _documents.__all__
    assert name not in greenrobin_stocks.__all__
    assert not hasattr(greenrobin_stocks, name)


def test_the_two_urls_are_robinhoods_watchlist_endpoints():
    assert _watchlists.LISTS_URL == "https://api.robinhood.com/midlands/lists/default/"
    assert _watchlists.ITEMS_URL == "https://api.robinhood.com/midlands/lists/items/"


@pytest.mark.parametrize("value", ["Tech", " My List ", "x"])
def test_the_name_check_passes_a_name_through_unchanged(value: str):
    assert _watchlists.check_name(value) is value


@pytest.mark.parametrize(
    "value", [None, 1, b"Tech", ["Tech"]], ids=["none", "int", "bytes", "list"]
)
def test_the_name_check_refuses_a_non_string(value: object):
    with pytest.raises(TypeError, match=rf"^new_name must be a str, not {type(value).__name__}$"):
        _watchlists.check_name(value, argument="new_name")


def test_the_name_check_refuses_an_empty_name():
    with pytest.raises(ValueError, match=r"^name is empty$"):
        _watchlists.check_name("")


# IMPORT-RULE: the stdlib, the core, the request path, the model base, the market data slot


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
    if module in ALLOWED_MODULES:
        return True
    return any(
        module == allowed or module.startswith(f"{allowed}.") for allowed in ALLOWED_PACKAGES
    )


def test_the_sub_package_imports_only_what_it_may():
    sources = sorted(PACKAGE.rglob("*.py"))
    assert {source.name for source in sources} >= {
        "__init__.py",
        "models.py",
        "errors.py",
        "lists.py",
        "items.py",
        "edits.py",
    }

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
        "greenrobin_stocks._documents",
        "greenrobin_stocks._documents._account_documents",
        "greenrobin_stocks._market_data._lookups",
        "greenrobin_stocks._models",
        "httpx2",
    ],
)
def test_the_import_check_refuses_other_modules(module: str):
    assert not is_allowed(module)
