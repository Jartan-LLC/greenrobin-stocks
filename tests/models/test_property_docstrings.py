"""No public property's docstring opens with the shape Napoleon renders as a type.

Napoleon reads a property docstring's first line as ``type: description``: it splits the line
at the first single colon outside inline code, and when text follows that colon, the part
before it is printed as the property's type. A first line written as a sentence with a colon
in it would show its opening words labelled as a type in the API reference.
"""

import functools
import importlib.util
import inspect
import re

import pytest

import greenrobin_stocks

pytestmark = pytest.mark.unit

SPHINX = pytest.mark.skipif(
    importlib.util.find_spec("sphinx") is None,
    reason="Sphinx is in the docs dependency group (uv sync --group docs)",
)

# Inline code Napoleon keeps whole: ``literal``, `default role` and :role:`target`.
INLINE_CODE = re.compile(r"``.+?``|(?::[\w.+-]+)*:?`[^`]+`")
# Napoleon's own pattern for the colon it splits at: one that isn't part of ``::``.
SINGLE_COLON = re.compile(r"(?<!:):(?!:)")

OLD_RAW_LINE = "The payload this model was read from, as received: the same object, unchanged."


def reads_as_a_type(first_line: str) -> bool:
    """Whether Napoleon would print the start of this first line as the property's type."""
    line = INLINE_CODE.sub("code", first_line)
    colon = SINGLE_COLON.search(line)
    return colon is not None and line[colon.end() :].strip() != ""


def public_properties() -> dict[str, str]:
    """Each public property of an exported class or its package's bases, by qualified name."""
    found: dict[str, str] = {}
    exported = (getattr(greenrobin_stocks, name) for name in greenrobin_stocks.__all__)
    for cls in (obj for obj in exported if inspect.isclass(obj)):
        for owner in cls.__mro__:
            if not owner.__module__.startswith("greenrobin_stocks"):
                continue
            for name, member in vars(owner).items():
                if not name.startswith("_") and is_property(member):
                    found[f"{owner.__name__}.{name}"] = inspect.getdoc(member) or ""
    return found


def is_property(member: object) -> bool:
    return isinstance(member, property | functools.cached_property)


def test_the_scan_finds_the_inherited_and_the_own_properties():
    assert {"Model.raw", "Account.is_ira", "Fundamentals.symbol"} <= public_properties().keys()


def test_no_public_property_docstring_opens_with_a_type_shape():
    offenders = [
        f"{name}: {doc.splitlines()[0]}"
        for name, doc in public_properties().items()
        if doc and reads_as_a_type(doc.splitlines()[0])
    ]

    assert offenders == []


@pytest.mark.parametrize("line", [OLD_RAW_LINE, "Value: the amount."])
def test_a_colon_followed_by_text_reads_as_a_type(line: str):
    assert reads_as_a_type(line)


@pytest.mark.parametrize(
    "line",
    [
        "The data this model was read from.",
        "The ``key: value`` pairs, in order.",
        "The `a:b` pair, as written.",
        "The :class:`Model` it belongs to.",
        "The C++ name a::b, kept.",
        "The values, in the order Robinhood gives them:",
    ],
)
def test_a_colon_in_code_in_a_double_colon_or_at_the_end_does_not(line: str):
    assert not reads_as_a_type(line)


@SPHINX
def test_napoleon_prints_no_type_for_any_public_property():
    # Sphinx is only in the docs group, which 3.11 lacks.
    from sphinx.ext.napoleon import Config  # noqa: PLC0415
    from sphinx.ext.napoleon.docstring import GoogleDocstring  # noqa: PLC0415

    def type_lines(doc: str, name: str) -> list[str]:
        lines = GoogleDocstring(doc, Config(), what="property", name=name).lines()
        return [line for line in lines if line.startswith(":type:")]

    # Napoleon reads an inline type only for a named property; the old line shows it does.
    assert type_lines(OLD_RAW_LINE, "greenrobin_stocks.Model.raw") != []
    typed = {
        name: type_lines(doc, f"greenrobin_stocks.{name}")
        for name, doc in public_properties().items()
    }

    assert {name: lines for name, lines in typed.items() if lines} == {}
