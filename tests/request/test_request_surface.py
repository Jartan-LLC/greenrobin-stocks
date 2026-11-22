"""What the request path adds to the public surface: its exported exceptions, nothing else."""

import ast
import importlib.util
import inspect
import tomllib
from pathlib import Path

import pytest

import greenrobin_stocks
from greenrobin_stocks import AsyncClient, Client, _request
from greenrobin_stocks._core import REMOVED_NAMES
from greenrobin_stocks._request import entries, errors, urls
from tests.client.test_reference_page import build_page, sections, words

pytestmark = pytest.mark.unit

ROOT = Path(__file__).parents[2]
EXCEPTIONS = (
    "RequestFailedError",
    "RequestRefusedError",
    "UnexpectedResponseError",
    "IncompleteResponseError",
    "RequestTimeoutError",
    "ConnectionFailedError",
    "RetryLaterError",
    "CancelAllError",
)
REQUEST_SOURCES = sorted((ROOT / "src" / "greenrobin_stocks" / "_request").rglob("*.py"))


# The exceptions are exported and documented on the reference page


def test_the_exceptions_are_exported_from_the_package():
    assert sorted(_request.__all__) == sorted(EXCEPTIONS)
    for name in EXCEPTIONS:
        assert name in greenrobin_stocks.__all__
        assert getattr(greenrobin_stocks, name) is getattr(errors, name)


def test_the_slots_exports_reach_the_package_together_retry_later_among_them():
    # ruff's RUF022 keeps the slot's __all__ sorted, so RetryLaterError sits among the others.
    exported = greenrobin_stocks.__all__
    start = exported.index(_request.__all__[0])

    assert exported[start : start + len(EXCEPTIONS)] == _request.__all__
    assert "RetryLaterError" in _request.__all__


@pytest.mark.skipif(
    importlib.util.find_spec("sphinx") is None,
    reason="Sphinx is in the docs dependency group (uv sync --group docs)",
)
def test_the_reference_page_documents_each_exception(tmp_path: Path):
    page = sections(build_page(tmp_path, "greenrobin_stocks"))

    for name in EXCEPTIONS:
        doc = inspect.getdoc(getattr(errors, name)) or ""
        first_line = doc.splitlines()[0]
        assert first_line in words(page[f"greenrobin_stocks.{name}"]), name


# No public method sends an arbitrary request; the package exports no function


def test_the_request_slot_adds_no_public_member_to_either_client():
    for mixin in (_request.SyncMethods, _request.AsyncMethods):
        assert [name for name in vars(mixin) if not name.startswith("_")] == []


@pytest.mark.parametrize("cls", [Client, AsyncClient])
def test_neither_client_has_a_public_request_method(cls: type[object]):
    for name in ("request", "read_document", "paginate", "send"):
        assert not hasattr(cls, name), name


# The user/ URL builder is the slot's, importable from it, exported nowhere


def test_the_user_profile_url_is_the_slots_and_exported_nowhere():
    assert _request.user_profile_url() == "https://api.robinhood.com/user/"
    assert _request.user_profile_url is urls.user_profile_url
    assert "user_profile_url" not in _request.__all__
    assert "user_profile_url" not in greenrobin_stocks.__all__
    assert not hasattr(greenrobin_stocks, "user_profile_url")


def test_the_document_entry_is_the_slots_and_exported_nowhere():
    assert _request.read_document is entries.read_document
    assert "read_document" not in _request.__all__
    assert "read_document" not in greenrobin_stocks.__all__
    assert not hasattr(greenrobin_stocks, "read_document")


# No request path module binds a 3.4.16 inventory name at its top level


def bound_names(path: Path) -> set[str]:
    """Every name a module binds at its top level by definition, assignment or import."""
    names: set[str] = set()
    for node in ast.parse(path.read_text(encoding="utf-8")).body:
        if isinstance(node, ast.ClassDef | ast.FunctionDef | ast.AsyncFunctionDef):
            names.add(node.name)
        elif isinstance(node, ast.Assign):
            names.update(t.id for t in node.targets if isinstance(t, ast.Name))
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            names.add(node.target.id)
        elif isinstance(node, ast.Import | ast.ImportFrom):
            names.update((alias.asname or alias.name).split(".")[0] for alias in node.names)
    return names


@pytest.mark.parametrize("path", REQUEST_SOURCES, ids=lambda p: p.name)
def test_no_request_path_module_binds_a_removed_name(path: Path):
    assert bound_names(path) & REMOVED_NAMES == set()


# The session hook adds no public parameter, method or export


HOOK_NAMES = ("SessionHook", "NO_SESSION_HOOK", "install_session_hook")


def test_the_hook_names_are_importable_from_the_slot_and_exported_nowhere():
    for name in HOOK_NAMES:
        assert hasattr(_request, name), name
        assert name not in _request.__all__
        assert name not in greenrobin_stocks.__all__
        assert not hasattr(greenrobin_stocks, name), name


@pytest.mark.parametrize(
    "cls", [Client, AsyncClient, _request.SyncMethods, _request.AsyncMethods], ids=str
)
def test_no_client_or_mixin_carries_a_hook_name(cls: type[object]):
    for name in (*HOOK_NAMES, "session_hook", "before_request", "after_unauthorized"):
        assert not hasattr(cls, name), name


@pytest.mark.parametrize("cls", [Client, AsyncClient])
def test_the_constructors_add_max_retries_as_their_only_retry_parameter(cls: type[object]):
    request_parameters = [
        name
        for name in inspect.signature(cls).parameters
        if "hook" in name or "retr" in name or "agent" in name
    ]

    assert request_parameters == ["max_retries"]
    assert "timeout" in inspect.signature(cls).parameters


def test_the_package_exports_classes_only():
    assert [
        name
        for name in greenrobin_stocks.__all__
        if not isinstance(getattr(greenrobin_stocks, name), type)
    ] == []


# No return, branch or statement limit is suppressed in the request path


@pytest.mark.parametrize("path", REQUEST_SOURCES, ids=lambda p: p.name)
def test_no_request_path_source_suppresses_a_size_limit(path: Path):
    text = path.read_text(encoding="utf-8")

    for rule in ("PLR0911", "PLR0912", "PLR0915"):
        assert rule not in text


def test_no_per_file_ignore_covers_the_request_path():
    config = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    ignores = config["tool"]["ruff"]["lint"]["per-file-ignores"]

    assert [pattern for pattern in ignores if "_request" in pattern] == []
