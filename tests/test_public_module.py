"""The package root's namespace: what it exports, and the public module its classes report.

The root relabels every exported class as ``greenrobin_stocks``'s at import
(``greenrobin_stocks._core.seam.set_public_module``), so tracebacks, pickles and the API
reference name the public path; ``defined_in`` still answers where each class is defined.
"""

import ast
import html as html_module
import importlib.util
import inspect
import io
import itertools
import pickle
import re
import sys
from collections.abc import Callable, Iterable
from pathlib import Path

import pytest

import greenrobin_stocks
from greenrobin_stocks import (
    GreenrobinStocksError,
    RemovedNameError,
    StockQuote,
    UnknownWatchlistError,
)
from greenrobin_stocks._core import errors as core_errors
from greenrobin_stocks._core.seam import defined_in, set_public_module
from greenrobin_stocks._models.model import build
from tests.docs_build import DOCS, WITHOUT_DOCS
from tests.signature_check.records import CALLER_BUILT

pytestmark = pytest.mark.unit

ROOT = "greenrobin_stocks"
EXPORTS = greenrobin_stocks.__all__
# The exported classes whose constructors are public: the clients, and the types callers
# build for test doubles.
PUBLIC_CONSTRUCTORS = {"Client", "AsyncClient", *CALLER_BUILT}


def exported_classes() -> list[type]:
    values = [getattr(greenrobin_stocks, name) for name in EXPORTS]
    assert all(isinstance(value, type) for value in values)
    return [value for value in values if isinstance(value, type)]


# What the root binds


def test_removed_name_error_is_exported_among_the_roots_own_names():
    assert EXPORTS[:5] == [
        "Client",
        "AsyncClient",
        "GreenrobinStocksError",
        "LoginRequiredError",
        "RemovedNameError",
    ]
    assert greenrobin_stocks.RemovedNameError is core_errors.RemovedNameError
    assert issubclass(RemovedNameError, GreenrobinStocksError)
    assert issubclass(RemovedNameError, ImportError)


def test_every_public_name_the_root_binds_is_exported():
    public = [
        name
        for name in vars(greenrobin_stocks)
        if not (name.startswith("__") and name.endswith("__")) and not name.startswith("_")
    ]

    assert sorted(set(public) - set(EXPORTS)) == []


def test_the_roots_getattr_stays_hidden_from_type_checkers():
    source = Path(greenrobin_stocks.__file__).read_text(encoding="utf-8")
    tree = ast.parse(source)
    guards = [
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.If)
        and isinstance(node.test, ast.UnaryOp)
        and isinstance(node.test.op, ast.Not)
        and isinstance(node.test.operand, ast.Name)
        and node.test.operand.id == "TYPE_CHECKING"
    ]
    guarded = [
        node
        for guard in guards
        for node in guard.body
        if isinstance(node, ast.FunctionDef) and node.name == "__getattr__"
    ]
    defined = [
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.FunctionDef) and node.name == "__getattr__"
    ]
    imported = [
        alias.name
        for node in tree.body
        if isinstance(node, ast.ImportFrom) and node.module == "typing"
        for alias in node.names
        if alias.asname is None
    ]

    assert len(guarded) == 1
    assert defined == guarded
    assert "TYPE_CHECKING" in imported


# Every exported class is the root's


def test_every_export_reports_the_root_as_its_module():
    mislabelled = [cls.__qualname__ for cls in exported_classes() if cls.__module__ != ROOT]

    assert mislabelled == []


def test_the_root_binds_each_exported_class_under_its_qualified_name():
    unbound = [
        name
        for name in EXPORTS
        if getattr(greenrobin_stocks, getattr(greenrobin_stocks, name).__qualname__, None)
        is not getattr(greenrobin_stocks, name)
    ]

    assert unbound == []


def test_defined_in_names_the_private_module_that_defines_each_export():
    wrong = [
        (cls.__qualname__, defined_in(cls))
        for cls in exported_classes()
        if not defined_in(cls).startswith(f"{ROOT}._")
        or vars(sys.modules[defined_in(cls)]).get(cls.__name__) is not cls
    ]

    assert wrong == []


def test_defined_in_reads_a_private_class_or_function_from_its_own_module():
    assert defined_in(core_errors._rebuilt) == core_errors.__name__  # pyright: ignore[reportPrivateUsage] -- a private function
    assert defined_in(Recorder) == __name__


# Pickles name the root


class Recorder(pickle.Unpickler):
    """Loads a pickle, recording each global it names with the object found."""

    def __init__(self, data: bytes) -> None:
        super().__init__(io.BytesIO(data))
        self.found: list[tuple[str, str, object]] = []

    def find_class(self, module: str, name: str, /) -> object:
        found = super().find_class(module, name)
        self.found.append((module, name, found))
        return found


def loaded(data: bytes) -> tuple[object, list[tuple[str, str]]]:
    """The object a pickle holds, and the module and name of each class it names."""
    recorder = Recorder(data)
    value = recorder.load()
    return value, [
        (module, name) for module, name, found in recorder.found if isinstance(found, type)
    ]


def test_every_exported_class_pickles_by_the_root_path():
    for cls in exported_classes():
        value, classes = loaded(pickle.dumps(cls))

        assert value is cls
        assert classes == [(ROOT, cls.__name__)]


def test_a_pickle_naming_the_defining_module_still_loads_the_class():
    for cls in exported_classes():
        # Protocol 0's GLOBAL opcode, as a pickle written before the relabel holds it.
        old = f"c{defined_in(cls)}\n{cls.__name__}\n.".encode()

        assert pickle.loads(old) is cls  # noqa: S301 -- loads only what the test wrote


def test_a_model_pickles_by_the_root_path_and_comes_back_whole():
    quote = build(StockQuote, {"symbol": "AAPL", "last_trade_price": "187.25"})

    rebuilt, classes = loaded(pickle.dumps(quote))

    assert type(rebuilt) is StockQuote
    assert rebuilt.raw == quote.raw
    assert (ROOT, "StockQuote") in classes
    assert [path for path in classes if path[0].startswith(f"{ROOT}.")] == []


def test_an_exception_pickles_by_the_root_path_and_comes_back_whole():
    error = UnknownWatchlistError("Tech")
    recorder = Recorder(pickle.dumps(error))

    rebuilt = recorder.load()

    assert type(rebuilt) is UnknownWatchlistError
    assert rebuilt.name == "Tech"
    assert str(rebuilt) == str(error)
    # Every global the pickle names, functions included: the class by the root path, and the
    # rebuild function by the private path the seam's docstring says it keeps.
    assert sorted((module, name) for module, name, _ in recorder.found) == [
        (ROOT, "UnknownWatchlistError"),
        ("greenrobin_stocks._core.errors", "_rebuilt"),
    ]


# The step on a namespace of its own


def sample_classes() -> tuple[type, type, type]:
    """Two classes to export and one to keep private, fresh for each test.

    The step keeps its record of them for the rest of the run; no other test reads it.
    """

    class First:
        pass

    class Second:
        pass

    class Hidden:
        pass

    for cls in (First, Second, Hidden):
        cls.__qualname__ = cls.__name__
    return First, Second, Hidden


def test_the_step_relabels_the_exports_and_records_where_each_is_defined():
    first, second, hidden = sample_classes()
    namespace = {"First": first, "Second": second, "_Hidden": hidden, "LIMIT": 3}

    set_public_module("tests.sample_root", namespace, ["First", "Second", "LIMIT"])

    assert first.__module__ == second.__module__ == "tests.sample_root"
    assert defined_in(first) == defined_in(second) == __name__
    assert hidden.__module__ == __name__
    assert defined_in(hidden) == __name__


def test_running_the_step_again_keeps_the_first_record():
    first, second, _ = sample_classes()
    namespace = {"First": first, "Second": second}
    set_public_module("tests.sample_root", namespace, ["First", "Second"])

    set_public_module("tests.other_root", namespace, ["First", "Second"])

    assert first.__module__ == "tests.other_root"
    assert defined_in(first) == __name__


def nested_class() -> type:
    class Outer:
        class Inner:
            pass

    Outer.Inner.__qualname__ = "Outer.Inner"
    return Outer.Inner


@pytest.mark.parametrize(
    ("bound", "export", "qualname"),
    [
        pytest.param(nested_class, "Inner", "Outer.Inner", id="nested-class"),
        pytest.param(lambda: sample_classes()[1], "Alias", "Second", id="alias"),
    ],
)
def test_an_export_the_namespace_does_not_bind_by_its_qualname_fails_before_any_relabel(
    bound: Callable[[], type], export: str, qualname: str
):
    first, _, _ = sample_classes()
    unpicklable = bound()
    namespace = {"First": first, export: unpicklable}

    with pytest.raises(TypeError) as raised:
        set_public_module("tests.sample_root", namespace, ["First", export])

    message = str(raised.value)
    assert f"tests.sample_root exports {export!r}" in message
    assert repr(qualname) in message
    assert first.__module__ == __name__
    assert unpicklable.__module__ == __name__


# Every example under src/ still runs: none sits on an exported class's method


def method_examples(classes: Iterable[type]) -> list[str]:
    """``<Class>.<method>`` for each routine in a class's own namespace with a ``>>>`` example.

    After the relabel pytest collects an exported class's docstring and its properties'
    examples under the root, but no module collects a method's.
    """
    found: list[str] = []
    for cls in classes:
        for name, member in vars(cls).items():
            routine = getattr(member, "__func__", member)
            if inspect.isroutine(routine) and ">>>" in (inspect.getdoc(routine) or ""):
                found.append(f"{cls.__qualname__}.{name}")
    return found


def test_no_exported_class_holds_an_example_in_a_method():
    found = method_examples(exported_classes())

    assert found == [], (
        f"pytest collects no example in a method of an exported class: {found}. "
        "Move each to the class docstring or a property's, which pytest still collects."
    )


class Documented:
    """A class with an example in each kind of method."""

    def plain(self) -> int:
        """Return one.

        >>> Documented().plain()
        1
        """
        return 1

    @staticmethod
    def static() -> int:
        """Return two.

        >>> Documented.static()
        2
        """
        return 2

    @classmethod
    def made(cls) -> "Documented":
        """Return an instance.

        >>> Documented.made()  # doctest: +ELLIPSIS
        <...>
        """
        return cls()

    @property
    def shown(self) -> int:
        """Three; a property's example is collected.

        >>> Documented().shown
        3
        """
        return 3


def test_the_method_example_guard_finds_each_kind_of_method():
    assert method_examples([Documented]) == [
        "Documented.plain",
        "Documented.static",
        "Documented.made",
    ]


# Every attribute the reference documents is in a class docstring


def attribute_docstrings(classes: Iterable[type]) -> list[str]:
    """``<Class>.<attribute>`` for each docstring that follows an assignment in a class body.

    autodoc finds such a docstring by analysing the source of the class's ``__module__``,
    which names the root for an exported class, so the reference would drop it.
    """
    trees: dict[str, ast.Module] = {}
    found: list[str] = []
    for cls in classes:
        module = defined_in(cls)
        if module not in trees:
            trees[module] = ast.parse(inspect.getsource(sys.modules[module]))
        body = next(
            node.body
            for node in trees[module].body
            if isinstance(node, ast.ClassDef) and node.name == cls.__qualname__
        )
        for before, node in itertools.pairwise(body):
            if (
                isinstance(before, ast.Assign | ast.AnnAssign)
                and isinstance(node, ast.Expr)
                and isinstance(node.value, ast.Constant)
                and isinstance(node.value.value, str)
            ):
                target = before.target if isinstance(before, ast.AnnAssign) else before.targets[0]
                found.append(f"{cls.__qualname__}.{ast.unparse(target)}")
    return found


def test_no_exported_class_documents_an_attribute_in_a_docstring_of_its_own():
    found = attribute_docstrings(exported_classes())

    assert found == [], (
        f"the API reference shows no docstring of these attributes of exported classes: {found}. "
        "Describe each in the class docstring's Attributes: section instead."
    )


class Described:
    """A class with a documented attribute of each kind, and one undocumented."""

    LIMIT = 3
    """The limit."""

    size: int = 2
    """The size."""

    PLAIN = 1


def test_the_attribute_docstring_guard_finds_each_documented_assignment():
    assert attribute_docstrings([Described]) == ["Described.LIMIT", "Described.size"]


# The API reference


@pytest.mark.skipif(WITHOUT_DOCS, reason="the sdist ships no docs/")
@pytest.mark.skipif(
    importlib.util.find_spec("sphinx") is None,
    reason="Sphinx is in the docs dependency group (uv sync --group docs)",
)
def test_the_reference_links_each_exports_source_and_shows_no_private_path(site_html: Path):
    page = site_html.joinpath("reference.html").read_text(encoding="utf-8")
    entries = dict(
        re.findall(
            r'<dt class="sig sig-object py" id="greenrobin_stocks\.(\w+)">(.*?)</dt>',
            page,
            re.DOTALL,
        )
    )

    assert [name for name in EXPORTS if "viewcode-link" not in entries.get(name, "")] == []
    assert sorted(set(re.findall(r"greenrobin_stocks\._[\w.]*", page))) == []


@pytest.mark.skipif(WITHOUT_DOCS, reason="the sdist ships no docs/")
@pytest.mark.skipif(
    importlib.util.find_spec("sphinx") is None,
    reason="Sphinx is in the docs dependency group (uv sync --group docs)",
)
def test_the_reference_describes_each_login_kind(site_html: Path):
    page = site_html.joinpath("reference.html").read_text(encoding="utf-8")

    for member, description in [
        ("FULL", "A full login with the username and password"),
        ("STORED_SESSION", "A login from the session file an earlier login stored."),
        ("TOKEN", "A login from an access or refresh token the caller held."),
    ]:
        assert f'id="greenrobin_stocks.LoginKind.{member}"' in page
        assert description in page


@pytest.mark.skipif(WITHOUT_DOCS, reason="the sdist ships no docs/")
@pytest.mark.skipif(
    importlib.util.find_spec("sphinx") is None,
    reason="Sphinx is in the docs dependency group (uv sync --group docs)",
)
def test_the_reference_lists_no_import_error_attribute_under_removed_name_error(site_html: Path):
    page = site_html.joinpath("reference.html").read_text(encoding="utf-8")

    assert 'id="greenrobin_stocks.RemovedNameError"' in page
    assert re.findall(r'id="greenrobin_stocks\.RemovedNameError\.(\w+)"', page) == []


# The reference shows a constructor only where callers build the class


def conf_constant(name: str) -> object:
    """The value ``docs/conf.py`` assigns to ``name``, read from its text."""
    tree = ast.parse(DOCS.joinpath("conf.py").read_text(encoding="utf-8"))
    [value] = [
        node.value
        for node in tree.body
        if isinstance(node, ast.Assign)
        and [ast.unparse(target) for target in node.targets] == [name]
    ]
    return ast.literal_eval(value)


@pytest.mark.skipif(WITHOUT_DOCS, reason="the sdist ships no docs/")
def test_the_reference_keeps_the_constructors_the_signature_check_compares():
    kept = conf_constant("_PUBLIC_CONSTRUCTORS")

    assert kept == PUBLIC_CONSTRUCTORS
    assert set(EXPORTS) >= PUBLIC_CONSTRUCTORS


def plain_text(html: str) -> str:
    """The words of an HTML fragment, quotes straightened and spaces collapsed."""
    text = html_module.unescape(re.sub(r"<[^>]+>", "", html)).replace(
        "\N{RIGHT SINGLE QUOTATION MARK}", "'"
    )
    return " ".join(text.split())


def init_summary(cls: type) -> str | None:
    """The first line of the constructor docstring autodoc finds for ``cls``, as text."""
    for method, default in ((cls.__init__, object.__init__), (cls.__new__, object.__new__)):
        if method.__doc__ and method.__doc__ != default.__doc__:
            return inspect.cleandoc(method.__doc__).splitlines()[0].replace("``", "")
    return None


def reference_entries(page: str) -> dict[str, tuple[str, str]]:
    """Each exported class's signature line and the rest of its entry, as text."""
    starts = list(
        re.finditer(
            r'<dt class="sig sig-object py" id="greenrobin_stocks\.(\w+)">(.*?)</dt>',
            page,
            re.DOTALL,
        )
    )
    ends = [match.start() for match in starts[1:]] + [len(page)]
    return {
        match.group(1): (plain_text(match.group(2)), plain_text(page[match.end() : end]))
        for match, end in zip(starts, ends, strict=True)
    }


@pytest.mark.skipif(WITHOUT_DOCS, reason="the sdist ships no docs/")
@pytest.mark.skipif(
    importlib.util.find_spec("sphinx") is None,
    reason="Sphinx is in the docs dependency group (uv sync --group docs)",
)
def test_the_reference_shows_a_constructor_only_where_callers_build_the_class(site_html: Path):
    entries = reference_entries(site_html.joinpath("reference.html").read_text(encoding="utf-8"))
    summaries = {name: init_summary(getattr(greenrobin_stocks, name)) for name in EXPORTS}

    with_parameters = {name for name in EXPORTS if "(" in entries[name][0]}
    with_init_doc = {
        name
        for name, summary in summaries.items()
        if summary is not None and summary in entries[name][1]
    }

    assert with_parameters == PUBLIC_CONSTRUCTORS
    assert with_init_doc == {"Client", "AsyncClient"}
    signature, body = entries["UnknownWatchlistError"]
    assert "name: str" not in signature
    assert "Build the exception" not in body
