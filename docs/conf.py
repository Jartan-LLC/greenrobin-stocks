"""Sphinx configuration. https://www.sphinx-doc.org/en/master/usage/configuration.html."""

import sys
from pathlib import Path

# Make the src-layout package importable for autodoc (works without an install too).
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from sphinx.application import Sphinx

import greenrobin_stocks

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

# Only ``stream_quotes`` builds these, from the client's private state: their constructors
# aren't part of the API, so the page gives them no signature.
_BUILT_BY_THE_LIBRARY = {"greenrobin_stocks.QuoteStream", "greenrobin_stocks.AsyncQuoteStream"}

myst_enable_extensions = ["colon_fence", "deflist", "tasklist"]
myst_heading_anchors = 3  # `#section` links, as GitHub resolves them

exclude_patterns = ["_build", "scaffold.md"]  # a maintainer page, read on GitHub

html_theme = "furo"


def _signature(_app: Sphinx, what: str, name: str, *_: object) -> tuple[str, str] | None:
    return ("", "") if what == "class" and name in _BUILT_BY_THE_LIBRARY else None


def setup(app: Sphinx) -> None:
    """Connect the signature hook."""
    app.connect("autodoc-process-signature", _signature)
