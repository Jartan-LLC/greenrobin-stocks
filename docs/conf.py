"""Sphinx configuration. https://www.sphinx-doc.org/en/master/usage/configuration.html."""

import sys
from pathlib import Path

# Make the src-layout package importable for autodoc (works without an install too).
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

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

myst_enable_extensions = ["colon_fence", "deflist", "tasklist"]
myst_heading_anchors = 3  # `#section` links, as GitHub resolves them

exclude_patterns = ["_build", "scaffold.md"]  # a maintainer page, read on GitHub

html_theme = "furo"
