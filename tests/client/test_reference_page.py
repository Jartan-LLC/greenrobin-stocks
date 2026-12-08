"""The reference page: built from the directive block of ``docs/reference.md``, it documents
the package's exports and the clients' public methods, and nothing else.

Sphinx is in the ``docs`` dependency group only, so these tests run it as a subprocess,
importing nothing from it, and skip where it isn't installed. Each build is a temporary
project with ``docs/conf.py``'s extension settings and the page's directive block, so the
proof can't drift from the page. The sdist ships no ``docs/``, so the module is skipped there,
and so is every test that builds the page through ``build_page``.
"""

import ast
import importlib.util
import inspect
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

import greenrobin_stocks
from greenrobin_stocks import GreenrobinStocksError

ROOT = Path(__file__).parents[2]
DOCS = ROOT / "docs"
PAGE = DOCS / "reference.md"
# Keyed to the site's conf.py, which the sdist leaves out, so a checkout that has lost the page
# fails its tests instead of skipping them.
WITHOUT_DOCS = not (DOCS / "conf.py").is_file()
NO_DOCS = "the sdist ships no docs/"

pytestmark = [
    pytest.mark.unit,
    pytest.mark.skipif(
        importlib.util.find_spec("sphinx") is None,
        reason="Sphinx is in the docs dependency group (uv sync --group docs)",
    ),
    pytest.mark.skipif(WITHOUT_DOCS, reason=NO_DOCS),
]

DIRECTIVE_BLOCK = re.compile(r"```\{eval-rst\}\n(.*?)```\n", re.DOTALL)
SETTINGS = ("extensions", "napoleon_google_docstring", "napoleon_numpy_docstring")
OBJECT = re.compile(r"^(?:class|exception) (\S+?)[(\n]", re.MULTILINE)


def conf_settings() -> dict[str, object]:
    """The extension settings of ``docs/conf.py``, read from its text."""
    settings: dict[str, object] = {}
    for node in ast.parse(DOCS.joinpath("conf.py").read_text(encoding="utf-8")).body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1:
            target = node.targets[0]
            if isinstance(target, ast.Name) and (
                target.id in SETTINGS or target.id.startswith("myst_")
            ):
                settings[target.id] = ast.literal_eval(node.value)
    return settings


def build_page(tmp_path: Path, module: str) -> str:
    """Build the page's directive block for ``module`` and return the text output.

    Skips the calling test where ``docs/`` is absent, as in the sdist, so a test in another
    module that builds the page needs no mark of its own.
    """
    if WITHOUT_DOCS:
        pytest.skip(NO_DOCS)
    [block] = DIRECTIVE_BLOCK.findall(PAGE.read_text(encoding="utf-8"))
    block = block.replace("automodule:: greenrobin_stocks\n", f"automodule:: {module}\n")
    source, out = tmp_path / "source", tmp_path / "out"
    source.mkdir()
    source.joinpath("conf.py").write_text(
        "".join(f"{name} = {value!r}\n" for name, value in conf_settings().items()),
        encoding="utf-8",
    )
    source.joinpath("index.md").write_text(
        f"# Reference\n\n```{{eval-rst}}\n{block}```\n", encoding="utf-8"
    )
    result = subprocess.run(  # noqa: S603 -- runs this interpreter's Sphinx on a temporary project
        [sys.executable, "-m", "sphinx", "-W", "-q", "-b", "text", str(source), str(out)],
        capture_output=True,
        text=True,
        check=False,
        # The repository root, so a build over the test-side sample package imports it.
        env={
            **os.environ,
            "PYTHONPATH": os.pathsep.join([str(ROOT), os.environ.get("PYTHONPATH", "")]),
        },
    )
    assert result.returncode == 0, result.stderr
    return out.joinpath("index.txt").read_text(encoding="utf-8")


def sections(text: str) -> dict[str, str]:
    """Each documented top-level object's name, mapped to its section of the page."""
    starts = list(OBJECT.finditer(text))
    ends = [match.start() for match in starts[1:]] + [len(text)]
    return {
        match.group(1): text[match.start() : end] for match, end in zip(starts, ends, strict=True)
    }


def documented_methods(section: str) -> list[str]:
    return re.findall(r"^   (?:async )?(\w+)\(", section, re.MULTILINE)


def public_methods(cls: type) -> list[str]:
    return [name for name in dir(cls) if not name.startswith("_") and callable(getattr(cls, name))]


def words(text: str) -> str:
    return " ".join(text.replace('"', "").replace("``", "").split())


# The shipped page documents exactly the exports and the clients' methods


@pytest.fixture(scope="module")
def shipped(tmp_path_factory: pytest.TempPathFactory) -> dict[str, str]:
    return sections(build_page(tmp_path_factory.mktemp("reference"), "greenrobin_stocks"))


def test_the_page_documents_exactly_the_exports(shipped: dict[str, str]):
    assert sorted(shipped) == sorted(
        f"greenrobin_stocks.{name}" for name in greenrobin_stocks.__all__
    )


@pytest.mark.parametrize("name", ["Client", "AsyncClient"])
def test_the_page_documents_each_client_with_its_public_methods_only(
    shipped: dict[str, str], name: str
):
    cls = getattr(greenrobin_stocks, name)

    assert documented_methods(shipped[f"greenrobin_stocks.{name}"]) == public_methods(cls)


def test_the_page_documents_no_method_inherited_from_outside_the_package(shipped: dict[str, str]):
    page = "".join(shipped.values())

    for inherited in ("add_note", "with_traceback", "__init_subclass__"):
        assert inherited not in page


def test_the_page_shows_the_base_docstring(shipped: dict[str, str]):
    section = shipped["greenrobin_stocks.GreenrobinStocksError"]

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
