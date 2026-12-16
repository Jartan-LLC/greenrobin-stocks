"""Sphinx configuration. https://www.sphinx-doc.org/en/master/usage/configuration.html."""

import sys
from pathlib import Path

# Make the src-layout package importable for autodoc (works without an install too).
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from sphinx.application import Sphinx
from sphinx.util.docstrings import prepare_docstring
from sphinx.util.inspect import getdoc

import greenrobin_stocks
from greenrobin_stocks._core.seam import defined_in

project = "greenrobin-stocks"
author = "Jartan LLC"
project_copyright = "2018 Joshua M. Fernandes, 2025-2026 Jartan LLC"
version = release = greenrobin_stocks.__version__

extensions = [
    "sphinx.ext.autodoc",
    "sphinx.ext.napoleon",  # parse google-style docstrings
    "sphinx.ext.viewcode",
    "myst_parser",  # author docs in Markdown
]

napoleon_google_docstring = True
napoleon_numpy_docstring = False

autoclass_content = "both"  # the constructors' Args are in __init__'s docstring

# The exported classes whose constructors are public: the clients, and the types callers
# build for test doubles, which are the signature check's CALLER_BUILT (a test holds the two
# lists equal). The library builds every other exported class, so the page gives it neither a
# signature nor its constructor's docstring.
_PUBLIC_CONSTRUCTORS = {"Client", "AsyncClient", "UnknownSymbol", "NoPrice", "UnknownContract"}

myst_enable_extensions = ["colon_fence", "deflist", "tasklist"]
myst_heading_anchors = 3  # `#section` links, as GitHub resolves them

exclude_patterns = ["_build", "scaffold.md"]  # a maintainer page, read on GitHub

html_theme = "furo"


def _private_constructor(what: str, name: str) -> bool:
    module, _, export = name.rpartition(".")
    return (
        what in {"class", "exception"}
        and module == greenrobin_stocks.__name__
        and export in greenrobin_stocks.__all__
        and export not in _PUBLIC_CONSTRUCTORS
    )


# ``args`` is None where autodoc found no signature: Sphinx 9.2 fails on a result for those.
def _signature(
    _app: Sphinx, what: str, name: str, _obj: object, _options: object, args: str | None, *_: object
) -> tuple[str, str] | None:
    return ("", "") if args is not None and _private_constructor(what, name) else None


# With autoclass_content "both", autodoc sends the class's docstring and then its constructor's
# through this event, each with the class as ``obj``; only the class's own is kept.
def _class_docstring_only(
    _app: Sphinx, what: str, name: str, obj: object, _options: object, lines: list[str]
) -> None:
    if _private_constructor(what, name) and lines != prepare_docstring(getdoc(obj) or ""):
        lines.clear()


# viewcode finds an entry's source through ``__module__``, which names the package root for
# every exported class, so the [source] links follow the module that defines the class.
def _source_module(_app: Sphinx, modname: str | None, fullname: str) -> str | None:
    export = fullname.partition(".")[0]
    if modname != greenrobin_stocks.__name__ or export not in greenrobin_stocks.__all__:
        return None
    return defined_in(getattr(greenrobin_stocks, export))


def setup(app: Sphinx) -> None:
    """Connect the signature and docstring hooks and the hook that finds a class's source."""
    app.connect("autodoc-process-signature", _signature)
    # Before napoleon's handler (priority 500) rewrites the lines the comparison reads.
    app.connect("autodoc-process-docstring", _class_docstring_only, priority=400)
    app.connect("viewcode-follow-imported", _source_module)
