"""The reference page: built from the directive block of ``docs/reference.md``, it documents
the package's exports and the clients' public methods, and nothing else.

The tests build the page through ``tests.docs_build`` and skip where Sphinx isn't installed.
The sdist ships no ``docs/``, so the module is skipped there.
"""

import importlib.util
import inspect
import re

import pytest

import greenrobin_stocks
from greenrobin_stocks import GreenrobinStocksError
from tests.docs_build import DIRECTIVE_BLOCK, NO_DOCS, PAGE, WITHOUT_DOCS, build_page, sections

pytestmark = [
    pytest.mark.unit,
    pytest.mark.skipif(
        importlib.util.find_spec("sphinx") is None,
        reason="Sphinx is in the docs dependency group (uv sync --group docs)",
    ),
    pytest.mark.skipif(WITHOUT_DOCS, reason=NO_DOCS),
]


def documented_methods(section: str) -> list[str]:
    return re.findall(r"^   (?:async )?(\w+)\(", section, re.MULTILINE)


def public_methods(cls: type) -> list[str]:
    return [name for name in dir(cls) if not name.startswith("_") and callable(getattr(cls, name))]


def words(text: str) -> str:
    return " ".join(text.replace('"', "").replace("``", "").split())


# The shipped page documents exactly the exports and the clients' methods


def test_the_page_documents_exactly_the_exports(reference_page: dict[str, str]):
    assert sorted(reference_page) == sorted(
        f"greenrobin_stocks.{name}" for name in greenrobin_stocks.__all__
    )


@pytest.mark.parametrize("name", ["Client", "AsyncClient"])
def test_the_page_documents_each_client_with_its_public_methods_only(
    reference_page: dict[str, str], name: str
):
    cls = getattr(greenrobin_stocks, name)

    assert documented_methods(reference_page[f"greenrobin_stocks.{name}"]) == public_methods(cls)


def test_the_page_documents_no_method_inherited_from_outside_the_package(
    reference_page: dict[str, str],
):
    page = "".join(reference_page.values())

    for inherited in ("add_note", "with_traceback", "__init_subclass__"):
        assert inherited not in page


def test_the_page_shows_the_base_docstring(reference_page: dict[str, str]):
    section = reference_page["greenrobin_stocks.GreenrobinStocksError"]

    assert words(inspect.getdoc(GreenrobinStocksError) or "") in words(section)


# The page's own text describes the exports and the clients only


def test_the_page_text_describes_the_exports_and_the_clients():
    text = DIRECTIVE_BLOCK.sub("", PAGE.read_text(encoding="utf-8"))

    for name in ("`__all__`", "`Client`", "`AsyncClient`", "`GreenrobinStocksError`"):
        assert name in text
    assert not re.search(r"greenrobin_stocks\.[a-z_<]", text), "claims a package-level name"
    assert "function" not in text


# The same directive block over the sample package documents its contributions


SAMPLE = "tests.client.sample_package"


@pytest.fixture(scope="module")
def sample(tmp_path_factory: pytest.TempPathFactory) -> dict[str, str]:
    return sections(build_page(tmp_path_factory.mktemp("sample-reference"), SAMPLE))


@pytest.mark.parametrize("name", ["Client", "AsyncClient"])
def test_the_sample_page_lists_the_sample_methods_under_each_client(
    sample: dict[str, str], name: str
):
    section = sample[f"{SAMPLE}.{name}"]
    prefix = "async " if name == "AsyncClient" else ""

    for method in ("get_sample_quote", "get_sample_account"):
        assert re.search(rf"^   {prefix}{method}\(", section, re.MULTILINE), method
    assert "get_sample_quote(symbol: str) -> " in section


def test_the_sample_page_lists_the_sample_model_exception_and_export(sample: dict[str, str]):
    for name in ("SampleQuote", "SampleNotFoundError", "SampleKind"):
        assert f"{SAMPLE}.{name}" in sample
