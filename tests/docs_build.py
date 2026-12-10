"""Building the documentation for the tests that check it: the reference page's directive
block, as text, and the whole site, as HTML.

Sphinx is in the ``docs`` dependency group only, so each build runs it as a subprocess,
importing nothing from it, and each test that builds carries its own mark to skip where it
isn't installed. A page build is a temporary project with ``docs/conf.py``'s extension
settings and the page's directive block, so the proof can't drift from the page. The sdist
ships no ``docs/``, so every build skips the calling test there.
"""

import ast
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[1]
DOCS = ROOT / "docs"
PAGE = DOCS / "reference.md"
# Keyed to the site's conf.py, which the sdist leaves out, so a checkout that has lost the page
# fails its tests instead of skipping them.
WITHOUT_DOCS = not (DOCS / "conf.py").is_file()
NO_DOCS = "the sdist ships no docs/"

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

    Skips the calling test where ``docs/`` is absent, as in the sdist, so a test that builds
    the page needs no mark for that.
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


def build_site(out: Path) -> Path:
    """Build the docs site into ``out`` as HTML, with warnings as errors, and return ``out``.

    Skips the calling test where ``docs/`` is absent, as ``build_page`` does.
    """
    if WITHOUT_DOCS:
        pytest.skip(NO_DOCS)
    result = subprocess.run(  # noqa: S603 -- runs this interpreter's Sphinx on docs/
        [sys.executable, "-m", "sphinx", "-W", "-q", "-b", "html", str(DOCS), str(out)],
        capture_output=True,
        text=True,
        check=False,
        timeout=300,
    )
    assert result.returncode == 0, result.stderr
    return out
