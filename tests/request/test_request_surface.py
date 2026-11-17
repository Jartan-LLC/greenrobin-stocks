"""What the request path adds to the public surface: five exported exceptions, nothing else."""

import importlib.util
import inspect
import tomllib
from pathlib import Path

import pytest

import greenrobin_stocks
from greenrobin_stocks import AsyncClient, Client, _request
from greenrobin_stocks._request import errors
from tests.client.test_reference_page import build_page, sections, words

pytestmark = pytest.mark.unit

ROOT = Path(__file__).parents[2]
EXCEPTIONS = (
    "RequestFailedError",
    "RequestRefusedError",
    "UnexpectedResponseError",
    "RequestTimeoutError",
    "ConnectionFailedError",
)
REQUEST_SOURCES = sorted((ROOT / "src" / "greenrobin_stocks" / "_request").rglob("*.py"))


# AC-001-8b: the five classes are exported and documented on the reference page


def test_the_five_exceptions_are_exported_from_the_package():
    assert sorted(_request.__all__) == sorted(EXCEPTIONS)
    for name in EXCEPTIONS:
        assert name in greenrobin_stocks.__all__
        assert getattr(greenrobin_stocks, name) is getattr(errors, name)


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


# AC-001-10: no public method sends an arbitrary request; the package exports no function


def test_the_request_slot_adds_no_public_member_to_either_client():
    for mixin in (_request.SyncMethods, _request.AsyncMethods):
        assert [name for name in vars(mixin) if not name.startswith("_")] == []


@pytest.mark.parametrize("cls", [Client, AsyncClient])
def test_neither_client_has_a_public_request_method(cls: type[object]):
    for name in ("request", "request_document", "paginate", "send"):
        assert not hasattr(cls, name), name


def test_the_package_exports_classes_only():
    assert [
        name
        for name in greenrobin_stocks.__all__
        if not isinstance(getattr(greenrobin_stocks, name), type)
    ] == []


# AC-001-11: no return, branch or statement limit is suppressed in the request path


@pytest.mark.parametrize("path", REQUEST_SOURCES, ids=lambda p: p.name)
def test_no_request_path_source_suppresses_a_size_limit(path: Path):
    text = path.read_text(encoding="utf-8")

    for rule in ("PLR0911", "PLR0912", "PLR0915"):
        assert rule not in text


def test_no_per_file_ignore_covers_the_request_path():
    config = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    ignores = config["tool"]["ruff"]["lint"]["per-file-ignores"]

    assert [pattern for pattern in ignores if "_request" in pattern] == []
