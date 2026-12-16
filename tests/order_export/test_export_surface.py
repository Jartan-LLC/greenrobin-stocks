"""The export's public surface, its imports and its module-level names.

The whole-surface test (``tests/client/test_surface.py``) also checks the three methods
against the convention, and the two clients' parity, with no edit.
"""

import ast
import inspect
import os
import sys
from collections.abc import Sequence
from pathlib import Path

import pytest

from greenrobin_stocks import AsyncClient, Client, _order_export
from greenrobin_stocks._core import REMOVED_NAMES
from tests.client.imports_support import is_slot_import_forbidden
from tests.convention import assert_follows_convention
from tests.docstring_raises import raised

pytestmark = pytest.mark.unit

KEYWORD = inspect.Parameter.KEYWORD_ONLY
POSITIONAL = inspect.Parameter.POSITIONAL_OR_KEYWORD
PATH = str | os.PathLike[str]
DIR_PATH = ("dir_path", POSITIONAL, inspect.Parameter.empty, PATH)
FILE_NAME = ("file_name", KEYWORD, None, PATH | None)
ACCOUNT_NUMBER = ("account_number", KEYWORD, None, str | Sequence[str] | None)

# Each method's parameters after self: (name, kind, default, annotation).
SIGNATURES = {
    "export_completed_stock_orders": [DIR_PATH, FILE_NAME, ACCOUNT_NUMBER],
    "export_completed_option_orders": [DIR_PATH, FILE_NAME, ACCOUNT_NUMBER],
    "export_completed_crypto_orders": [DIR_PATH, FILE_NAME],
}
RAISES = {
    "export_completed_stock_orders": {
        "DefaultAccountError",
        "FileNotFoundError",
        "IncompleteResponseError",
        "LoginRequiredError",
        "OSError",
        "RequestFailedError",
        "TypeError",
        "UnexpectedResponseError",
        "UnicodeEncodeError",
        "UnreadableFieldError",
        "ValueError",
    },
    "export_completed_option_orders": {
        "DefaultAccountError",
        "FileNotFoundError",
        "LoginRequiredError",
        "OSError",
        "RequestFailedError",
        "TypeError",
        "UnexpectedResponseError",
        "UnicodeEncodeError",
        "UnreadableFieldError",
        "ValueError",
    },
    "export_completed_crypto_orders": {
        "FileNotFoundError",
        "IncompleteResponseError",
        "LoginRequiredError",
        "MultipleProductAccountsError",
        "OSError",
        "RequestFailedError",
        "TypeError",
        "UnexpectedResponseError",
        "UnicodeEncodeError",
        "UnknownCryptoPairError",
        "UnreadableFieldError",
        "ValueError",
    },
}

CLIENTS = [pytest.param(Client, id="Client"), pytest.param(AsyncClient, id="AsyncClient")]
MIXINS = [
    pytest.param(_order_export.SyncMethods, id="sync"),
    pytest.param(_order_export.AsyncMethods, id="async"),
]

PACKAGE = Path(_order_export.__file__).parent
# The slot roots, and one module below a root (noted in place). The crypto slot has no read
# that returns its order or currency-pair pages unbuilt, so the export reads those pages itself
# through paginate, by the URLs its root binds, and builds only what it writes.
PROVIDERS = {
    "greenrobin_stocks._accounts",
    "greenrobin_stocks._stock_orders",
    "greenrobin_stocks._option_orders",
    "greenrobin_stocks._crypto",
    "greenrobin_stocks._market_data",
    # The instrument-URL check symbol_by_url applies, bound only here, not by the slot root.
    "greenrobin_stocks._market_data._lookups",
}
SHARED = {
    "greenrobin_stocks._core",
    "greenrobin_stocks._core.files",
    "greenrobin_stocks._request",
    "greenrobin_stocks._models.base",
    "greenrobin_stocks._models.model",
    "greenrobin_stocks._inputs.path_input",
}


# The signatures, the same on both clients


@pytest.mark.parametrize("cls", CLIENTS)
@pytest.mark.parametrize("name", list(SIGNATURES))
def test_each_method_has_its_signature(cls: type, name: str):
    method = getattr(cls, name)
    signature = inspect.signature(method)

    parameters = list(signature.parameters.values())[1:]

    assert [(p.name, p.kind, p.default, p.annotation) for p in parameters] == SIGNATURES[name]
    assert signature.return_annotation is Path
    assert inspect.iscoroutinefunction(method) is (cls is AsyncClient)


@pytest.mark.parametrize("name", list(SIGNATURES))
def test_the_twins_have_equal_signatures(name: str):
    assert inspect.signature(getattr(Client, name)) == inspect.signature(getattr(AsyncClient, name))


@pytest.mark.parametrize("mixin", MIXINS)
@pytest.mark.parametrize("name", list(SIGNATURES))
def test_each_method_follows_the_convention(mixin: type, name: str):
    assert_follows_convention(getattr(mixin, name))


@pytest.mark.parametrize("cls", CLIENTS)
@pytest.mark.parametrize("name", list(RAISES))
def test_each_docstring_names_the_exceptions_it_raises(cls: type, name: str):
    names = {exception.__name__ for exception in raised(getattr(cls, name))}

    assert names == RAISES[name]


# The export adds methods and no export


def test_the_export_exports_nothing():
    assert _order_export.__all__ == []


@pytest.mark.parametrize("mixin", MIXINS)
def test_the_mixins_hold_the_three_methods(mixin: type):
    assert set(SIGNATURES) <= set(vars(mixin))


def test_the_clients_compose_the_mixins():
    assert _order_export.SyncMethods in Client.__mro__
    assert _order_export.AsyncMethods in AsyncClient.__mro__


# Imports: the stdlib, the shared modules, the slot's helpers and the providers' private names


def sources() -> list[Path]:
    found = sorted(PACKAGE.rglob("*.py"))
    assert {path.name for path in found} >= {"__init__.py", "files.py", "rows.py", "routines.py"}
    return found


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
    if module == "logging":
        return False
    if module.split(".", maxsplit=1)[0] in sys.stdlib_module_names:
        return True
    own = _order_export.__name__
    return module in PROVIDERS or module in SHARED or module == own or module.startswith(f"{own}.")


def test_the_export_imports_only_what_it_may():
    refused = [
        f"{source.name}: {module}"
        for source in sources()
        for module in imported_modules(source)
        if not is_allowed(module) or is_slot_import_forbidden(module)
    ]

    assert refused == []


@pytest.mark.parametrize(
    "module",
    [
        "logging",
        "greenrobin_stocks.globals",
        "greenrobin_stocks.export",
        "greenrobin_stocks._request.entries",
        "greenrobin_stocks._documents._account_documents",
        "greenrobin_stocks._stock_orders._history",
        "greenrobin_stocks._stock_orders._history.vocabulary",
        "greenrobin_stocks._option_orders._history.vocabulary",
        "greenrobin_stocks._crypto.history",
        "greenrobin_stocks._crypto.placement",
        "greenrobin_stocks._crypto.reads",
        "greenrobin_stocks",
    ],
)
def test_the_import_check_refuses_other_modules(module: str):
    assert not is_allowed(module)


# No module-level name is a 3.4.16 inventory name


def defined_names(source: Path) -> set[str]:
    tree = ast.parse(source.read_text(), filename=str(source))
    names: set[str] = set()
    for node in tree.body:
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef):
            names.add(node.name)
        elif isinstance(node, ast.Assign):
            names.update(t.id for t in node.targets if isinstance(t, ast.Name))
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            names.add(node.target.id)
    return {name for name in names if not name.startswith("_")}


def test_no_module_level_name_is_an_inventory_name():
    defined = {name for source in sources() for name in defined_names(source)}

    assert {"stock_export", "csv_saver", "SyncMethods"} <= defined
    assert defined & set(REMOVED_NAMES) == set()
