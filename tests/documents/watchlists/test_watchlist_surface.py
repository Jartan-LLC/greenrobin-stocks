"""The watchlist methods' public surface, the shared package-private names and the imports.

The whole-surface test (``tests/client/test_surface.py``) also checks the methods and the
exported classes against the convention, and the two clients' parity, with no edit.
"""

import ast
import copy
import inspect
import pickle
import sys
from collections.abc import Callable, Iterable
from pathlib import Path
from typing import TypeVar

import pytest

import greenrobin_stocks
from greenrobin_stocks import (
    AmbiguousWatchlistError,
    AsyncClient,
    Client,
    GreenrobinStocksError,
    OptionWatchlistItem,
    SymbolsNotInWatchlistError,
    UnknownSymbolsError,
    UnknownWatchlistError,
    Watchlist,
    WatchlistEdit,
    WatchlistItem,
    WatchlistKindError,
    _documents,
)
from greenrobin_stocks._core.seam import defined_in
from greenrobin_stocks._documents import _watchlists
from greenrobin_stocks._documents._watchlists import lists
from greenrobin_stocks._models.base import build
from tests.docstring_raises import entries, raised

pytestmark = pytest.mark.unit

CLIENTS = [pytest.param(Client, id="Client"), pytest.param(AsyncClient, id="AsyncClient")]
POSITIONAL = inspect.Parameter.POSITIONAL_OR_KEYWORD
KEYWORD = inspect.Parameter.KEYWORD_ONLY

# Each method's parameters after self: (name, kind, default, annotation), and its return.
Parameter = tuple[str, object, object, object]
EDIT_PARAMETERS: list[Parameter] = [
    ("input_symbols", POSITIONAL, inspect.Parameter.empty, str | Iterable[str]),
    ("name", KEYWORD, inspect.Parameter.empty, str),
]
SIGNATURES: dict[str, tuple[list[Parameter], object]] = {
    "get_all_watchlists": ([], list[Watchlist]),
    "get_watchlist_by_name": (
        [("name", POSITIONAL, inspect.Parameter.empty, str)],
        list[WatchlistItem],
    ),
    "get_option_watchlist_by_name": (
        [("name", POSITIONAL, inspect.Parameter.empty, str)],
        list[OptionWatchlistItem],
    ),
    "post_symbols_to_watchlist": (EDIT_PARAMETERS, list[WatchlistEdit | None]),
    "delete_symbols_from_watchlist": (EDIT_PARAMETERS, list[WatchlistEdit | None]),
}

RAISES = {
    "get_all_watchlists": {
        "LoginRequiredError",
        "RequestFailedError",
        "UnexpectedResponseError",
        "UnreadableFieldError",
    },
    **{
        name: {
            "AmbiguousWatchlistError",
            "IncompleteResponseError",
            "LoginRequiredError",
            "RequestFailedError",
            "TypeError",
            "UnexpectedResponseError",
            "UnknownWatchlistError",
            "UnreadableFieldError",
            "ValueError",
            "WatchlistKindError",
        }
        for name in ("get_watchlist_by_name", "get_option_watchlist_by_name")
    },
    "post_symbols_to_watchlist": {
        "AmbiguousWatchlistError",
        "IncompleteResponseError",
        "LoginRequiredError",
        "RequestFailedError",
        "TypeError",
        "UnexpectedResponseError",
        "UnknownSymbolsError",
        "UnknownWatchlistError",
        "UnreadableFieldError",
        "ValueError",
        "WatchlistKindError",
    },
    "delete_symbols_from_watchlist": {
        "AmbiguousWatchlistError",
        "IncompleteResponseError",
        "LoginRequiredError",
        "RequestFailedError",
        "SymbolsNotInWatchlistError",
        "TypeError",
        "UnexpectedResponseError",
        "UnknownWatchlistError",
        "UnreadableFieldError",
        "ValueError",
        "WatchlistKindError",
    },
}

# The Raises entries of a symbol edit for a refusal before any request, which sends nothing
# (R-6 in ``docs/api-convention.md``): each entry says so.
EDIT_SENTENCES: dict[str, list[str]] = {
    "TypeError": ["nothing is sent."],
    "ValueError": ["nothing is sent."],
    "LoginRequiredError": ["nothing is sent."],
}
SAFETY_SENTENCES: dict[str, dict[str, list[str]]] = {
    "post_symbols_to_watchlist": EDIT_SENTENCES,
    "delete_symbols_from_watchlist": EDIT_SENTENCES,
}


# The watchlists' exports, in their order in the sub-package's __all__.
EXPORTS = [
    "Watchlist",
    "WatchlistItem",
    "OptionWatchlistItem",
    "WatchlistEdit",
    "UnknownWatchlistError",
    "AmbiguousWatchlistError",
    "WatchlistKindError",
    "UnknownSymbolsError",
    "SymbolsNotInWatchlistError",
]

# The package-private names every watchlist module imports from lists.py.
SHARED_NAMES = [
    "LISTS_URL",
    "ITEMS_URL",
    "read_watchlists",
    "resolve_list",
    "resolve_list_id",
    "resolve_list_id_of_kind",
    "is_option_watchlist",
]

PACKAGE = Path(_watchlists.__file__).parent
ALLOWED_PACKAGES = (
    "greenrobin_stocks._core",
    "greenrobin_stocks._request",
    "greenrobin_stocks._models.base",
    "greenrobin_stocks._documents._keys",
    "greenrobin_stocks._inputs.text_input",
    "greenrobin_stocks._documents._watchlists",
)
# The slot root only: its sub-packages are reached through it.
ALLOWED_MODULES = ("greenrobin_stocks._market_data", "greenrobin_stocks._models.money")


# The signatures, the same on both clients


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
@pytest.mark.parametrize("name", list(RAISES))
def test_each_docstring_names_the_exceptions_it_raises(cls: type, name: str):
    names = {exception.__name__ for exception in raised(getattr(cls, name))}

    assert names == RAISES[name]


@pytest.mark.parametrize(
    ("name", "exception"),
    [(name, exception) for name, entries in SAFETY_SENTENCES.items() for exception in entries],
)
@pytest.mark.parametrize("cls", CLIENTS)
def test_each_raises_entry_of_an_edit_states_what_was_sent(cls: type, name: str, exception: str):
    entry = entries(getattr(cls, name))[exception]

    for sentence in SAFETY_SENTENCES[name][exception]:
        assert sentence in entry, sentence


@pytest.mark.parametrize("name", list(SIGNATURES))
def test_the_methods_belong_to_the_watchlists_mixins(name: str):
    assert name in vars(_watchlists.SyncMethods)
    assert name in vars(_watchlists.AsyncMethods)


# Exports: each class from the package root, in the sub-package's order (a subset)


def test_the_exports_keep_their_order_in_the_sub_package():
    positions = [_watchlists.__all__.index(name) for name in EXPORTS]

    assert positions == sorted(positions)


@pytest.mark.parametrize("name", EXPORTS)
def test_each_class_is_exported_from_the_package(name: str):
    cls = getattr(_watchlists, name)

    assert getattr(greenrobin_stocks, name) is cls
    assert name in greenrobin_stocks.__all__
    assert defined_in(cls).startswith("greenrobin_stocks._documents._watchlists.")
    assert cls.__module__ == greenrobin_stocks.__name__


# The name errors


@pytest.mark.parametrize(
    ("cls", "message"),
    [
        pytest.param(UnknownWatchlistError, "no watchlist is named 'Tech'", id="unknown"),
        pytest.param(
            AmbiguousWatchlistError,
            "several watchlists are named 'Tech': rename one of them in Robinhood",
            id="shared",
        ),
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


# The kind error: one message for each kind of list, whichever method raised it

KIND_MESSAGES = [
    pytest.param(
        {"options": True},
        "the watchlist 'L' is an options watchlist; read it with get_option_watchlist_by_name"
        " (the library doesn't edit its items)",
        id="options-watchlist",
    ),
    pytest.param(
        {"options": False},
        "the watchlist 'L' isn't an options watchlist; read it with get_watchlist_by_name",
        id="other-kind",
    ),
]


@pytest.mark.parametrize(("flags", "message"), KIND_MESSAGES)
def test_the_kind_error_carries_the_name_and_says_what_the_list_is(
    flags: dict[str, bool], message: str
):
    error = WatchlistKindError("L", **flags)

    assert vars(error) == {"name": "L", "options": flags["options"]}
    assert str(error) == message
    assert error.args == (message,)
    assert isinstance(error, GreenrobinStocksError)
    assert not issubclass(WatchlistKindError, (UnknownWatchlistError, AmbiguousWatchlistError))


def test_the_kind_error_takes_no_edit_flag():
    with pytest.raises(TypeError, match="unexpected keyword argument 'edit'"):
        WatchlistKindError("L", options=True, edit=True)  # pyright: ignore[reportCallIssue] -- the removed argument under test


_Error = TypeVar("_Error", bound=GreenrobinStocksError)


def pickled(error: _Error) -> _Error:
    return pickle.loads(pickle.dumps(error))  # noqa: S301 -- loads only what it dumped


@pytest.mark.parametrize(
    "round_trip", [pickled, copy.copy, copy.deepcopy], ids=["pickle", "copy", "deepcopy"]
)
@pytest.mark.parametrize(("flags", "message"), KIND_MESSAGES)
def test_the_kind_error_comes_back_whole(
    round_trip: Callable[[WatchlistKindError], WatchlistKindError],
    flags: dict[str, bool],
    message: str,
):
    error = WatchlistKindError("L", **flags)

    rebuilt = round_trip(error)

    assert type(rebuilt) is WatchlistKindError
    assert str(rebuilt) == message
    assert vars(rebuilt) == vars(error)


UNKNOWN_SYMBOLS_CASES = [
    pytest.param(
        ["ZZZZ", "YYYY"],
        ("ZZZZ", "YYYY"),
        "Robinhood doesn't know the symbols 'ZZZZ', 'YYYY'; the watchlist was not changed",
        id="two",
    ),
    pytest.param(
        iter(["ZZZZ"]),
        ("ZZZZ",),
        "Robinhood doesn't know the symbol 'ZZZZ'; the watchlist was not changed",
        id="one-from-an-iterator",
    ),
]


def test_the_unknown_symbols_error_is_an_unknown_symbol_error():
    assert issubclass(UnknownSymbolsError, greenrobin_stocks.UnknownSymbolError)


@pytest.mark.parametrize(("symbols", "expected", "message"), UNKNOWN_SYMBOLS_CASES)
def test_the_unknown_symbols_error_carries_every_symbol_and_the_first(
    symbols: Iterable[str], expected: tuple[str, ...], message: str
):
    error = UnknownSymbolsError(symbols)

    assert error.symbols == expected
    assert error.symbol == "ZZZZ"
    assert str(error) == message
    assert error.args == (message,)
    assert isinstance(error, GreenrobinStocksError)


@pytest.mark.parametrize(
    "round_trip", [pickled, copy.copy, copy.deepcopy], ids=["pickle", "copy", "deepcopy"]
)
@pytest.mark.parametrize(
    ("expected", "message"),
    [pytest.param(*case.values[1:], id=case.id) for case in UNKNOWN_SYMBOLS_CASES],
)
def test_the_unknown_symbols_error_comes_back_whole(
    round_trip: Callable[[UnknownSymbolsError], UnknownSymbolsError],
    expected: tuple[str, ...],
    message: str,
):
    error = UnknownSymbolsError(expected)

    rebuilt = round_trip(error)

    assert type(rebuilt) is UnknownSymbolsError
    assert str(rebuilt) == message
    assert vars(rebuilt) == vars(error) == {"symbols": expected, "symbol": "ZZZZ"}


def test_the_unknown_symbols_error_takes_no_removal_flag():
    with pytest.raises(TypeError, match="unexpected keyword argument 'removal'"):
        UnknownSymbolsError(["ZZZZ"], removal=True)  # pyright: ignore[reportCallIssue] -- the removed argument under test


# The removal's error: symbols the list doesn't hold, which Robinhood may know

NOT_HELD_CASES = [
    pytest.param(
        ["ZZZZ", "YYYY"],
        ("ZZZZ", "YYYY"),
        "the watchlist 'Tech' doesn't hold the symbols 'ZZZZ', 'YYYY'; it was not changed",
        id="two",
    ),
    pytest.param(
        iter(["ZZZZ"]),
        ("ZZZZ",),
        "the watchlist 'Tech' doesn't hold the symbol 'ZZZZ'; it was not changed",
        id="one-from-an-iterator",
    ),
]


def test_the_not_in_watchlist_error_is_no_unknown_symbol_error():
    assert SymbolsNotInWatchlistError.__bases__ == (GreenrobinStocksError,)
    assert not issubclass(SymbolsNotInWatchlistError, greenrobin_stocks.UnknownSymbolError)


@pytest.mark.parametrize(("symbols", "expected", "message"), NOT_HELD_CASES)
def test_the_not_in_watchlist_error_carries_the_name_and_every_symbol(
    symbols: Iterable[str], expected: tuple[str, ...], message: str
):
    error = SymbolsNotInWatchlistError("Tech", symbols)

    assert vars(error) == {"name": "Tech", "symbols": expected}
    assert str(error) == message
    assert error.args == (message,)


@pytest.mark.parametrize(
    "round_trip", [pickled, copy.copy, copy.deepcopy], ids=["pickle", "copy", "deepcopy"]
)
@pytest.mark.parametrize(
    ("expected", "message"),
    [pytest.param(*case.values[1:], id=case.id) for case in NOT_HELD_CASES],
)
def test_the_not_in_watchlist_error_comes_back_whole(
    round_trip: Callable[[SymbolsNotInWatchlistError], SymbolsNotInWatchlistError],
    expected: tuple[str, ...],
    message: str,
):
    error = SymbolsNotInWatchlistError("Tech", expected)

    rebuilt = round_trip(error)

    assert type(rebuilt) is SymbolsNotInWatchlistError
    assert str(rebuilt) == message
    assert vars(rebuilt) == vars(error) == {"name": "Tech", "symbols": expected}


def test_the_edit_reply_declares_no_field_and_keeps_the_reply():
    reply = {"id": "synthetic", "anything": [1, 2]}

    edit = build(WatchlistEdit, reply)

    assert edit.raw == reply
    assert not hasattr(edit, "anything")


# The shared names: defined in lists.py, in no __all__


@pytest.mark.parametrize("name", SHARED_NAMES)
def test_the_shared_names_are_defined_and_not_exported(name: str):
    assert hasattr(lists, name)
    assert name not in _watchlists.__all__
    assert name not in _documents.__all__
    assert name not in greenrobin_stocks.__all__
    assert not hasattr(greenrobin_stocks, name)


def test_the_two_urls_are_robinhoods_watchlist_endpoints():
    assert lists.LISTS_URL == "https://api.robinhood.com/midlands/lists/default/"
    assert lists.ITEMS_URL == "https://api.robinhood.com/midlands/lists/items/"


# Imports: the stdlib, the core, the request path, the model base, the slot's shared
# modules, the market data slot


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
