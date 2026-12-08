"""Offline tests of the read-case registry: collection, its refusals and the uncovered check."""

import importlib
import pkgutil
import sys
import textwrap
import uuid
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest

from greenrobin_stocks import Client
from tests.conftest import HttpMock
from tests.integration import registry
from tests.integration.registry import (
    CaseContext,
    DuplicateMethodError,
    Kind,
    NeverCall,
    ReadCase,
    Registry,
    RegistryError,
    collect,
    uncovered,
)

pytestmark = pytest.mark.unit

_HEADER = "from tests.integration.registry import Kind, NeverCall, ReadCase\n\n"

PackageMaker = Callable[[dict[str, str]], str]


def _read(_: CaseContext) -> object:
    return None


def _case(method: str, source: str | None = None) -> ReadCase:
    return ReadCase(method, _read, source=source)


@pytest.fixture
def make_package(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[PackageMaker]:
    """Write a case package of the given modules under ``tmp_path``; return its name."""
    monkeypatch.setattr(sys, "path", [str(tmp_path), *sys.path])
    names: list[str] = []

    def make(modules: dict[str, str]) -> str:
        name = f"registry_cases_{uuid.uuid4().hex}"
        package = tmp_path / name
        package.mkdir()
        (package / "__init__.py").write_text("")
        for module, body in modules.items():
            (package / f"{module}.py").write_text(_HEADER + textwrap.dedent(body))
        importlib.invalidate_caches()
        names.append(name)
        return name

    yield make
    for loaded in [m for m in sys.modules if m.split(".")[0] in names]:
        del sys.modules[loaded]


def test_collect_merges_every_module_in_name_order(make_package: PackageMaker) -> None:
    # GIVEN modules written out of name order
    package = make_package(
        {
            "zeta": """
                CASES = (ReadCase("get_z", lambda ctx: None),)
                NEVER_CALL = (NeverCall("cancel_z", Kind.ORDER),)
            """,
            "alpha": """
                CASES = (ReadCase("get_a1", lambda ctx: None), ReadCase("get_a2", lambda ctx: None))
                NEVER_CALL = (NeverCall("withdraw_a", Kind.MONEY),)
            """,
            "mid": """
                CASES = ()
                NEVER_CALL = (NeverCall("logout", Kind.SESSION),)
            """,
        }
    )

    collected = collect(package)

    assert [c.method for c in collected.cases] == ["get_a1", "get_a2", "get_z"]
    assert collected.never_call == (
        NeverCall("withdraw_a", Kind.MONEY),
        NeverCall("logout", Kind.SESSION),
        NeverCall("cancel_z", Kind.ORDER),
    )


@pytest.mark.parametrize(
    ("first", "second"),
    [
        pytest.param(
            'CASES = (ReadCase("get_x", lambda ctx: None),)\nNEVER_CALL = ()',
            'CASES = (ReadCase("get_x", lambda ctx: None),)\nNEVER_CALL = ()',
            id="case-twice",
        ),
        pytest.param(
            'CASES = ()\nNEVER_CALL = (NeverCall("get_x", Kind.ORDER),)',
            'CASES = ()\nNEVER_CALL = (NeverCall("get_x", Kind.ACCOUNT_EDIT),)',
            id="entry-twice",
        ),
        pytest.param(
            'CASES = (ReadCase("get_x", lambda ctx: None),)\nNEVER_CALL = ()',
            'CASES = ()\nNEVER_CALL = (NeverCall("get_x", Kind.MONEY),)',
            id="case-and-entry",
        ),
    ],
)
def test_collect_fails_naming_a_method_declared_twice_across_modules(
    make_package: PackageMaker, first: str, second: str
) -> None:
    package = make_package(
        {
            "first": first + '\nCASES += (ReadCase("get_ok", lambda ctx: None),)',
            "second": second,
        }
    )

    with pytest.raises(DuplicateMethodError, match=r"\bget_x\b") as raised:
        collect(package)
    assert "get_ok" not in str(raised.value)


def test_duplicate_method_error_is_a_registry_error() -> None:
    with pytest.raises(RegistryError, match=r"\bget_x\b"):
        Registry((_case("get_x"), _case("get_x")), ())


@pytest.mark.parametrize(
    ("body", "missing"),
    [
        pytest.param('NEVER_CALL = (NeverCall("logout", Kind.SESSION),)', "CASES", id="no-cases"),
        pytest.param('CASES = (ReadCase("get_a", lambda ctx: None),)', "NEVER_CALL", id="no-never"),
        pytest.param('CASES = ("get_a",)\nNEVER_CALL = ()', "CASES", id="cases-not-read-cases"),
        pytest.param(
            'CASES = ()\nNEVER_CALL = [NeverCall("logout", Kind.SESSION)]',
            "NEVER_CALL",
            id="never-call-a-list",
        ),
    ],
)
def test_collect_fails_naming_a_module_missing_or_mistyping_a_declaration(
    make_package: PackageMaker, body: str, missing: str
) -> None:
    package = make_package({"complete": "CASES = ()\nNEVER_CALL = ()", "partial": body})

    with pytest.raises(RegistryError, match=rf"{package}\.partial\b.*\b{missing}\b") as raised:
        collect(package)
    assert "complete" not in str(raised.value)
    assert not isinstance(raised.value, DuplicateMethodError)


def test_registry_rejects_a_source_that_names_no_case() -> None:
    with pytest.raises(RegistryError, match=r"\bget_orders\b.*\bget_accounts\b") as raised:
        Registry((_case("get_orders", source="get_accounts"), _case("get_quotes")), ())
    assert "get_quotes" not in str(raised.value)


def test_registry_rejects_a_source_that_is_a_never_call_entry() -> None:
    with pytest.raises(RegistryError, match=r"\bget_orders\b.*\bplace_order\b"):
        Registry(
            (_case("get_orders", source="place_order"),),
            (NeverCall("place_order", Kind.ORDER),),
        )


@pytest.mark.parametrize(
    ("cases", "in_cycle"),
    [
        pytest.param((_case("get_a", source="get_a"),), {"get_a"}, id="self"),
        pytest.param(
            (
                _case("get_root"),
                _case("get_a", source="get_b"),
                _case("get_b", source="get_c"),
                _case("get_c", source="get_a"),
            ),
            {"get_a", "get_b", "get_c"},
            id="three",
        ),
        pytest.param(
            (
                _case("get_root", source="get_a"),
                _case("get_a", source="get_b"),
                _case("get_b", source="get_a"),
            ),
            {"get_a", "get_b"},
            id="led-into",
        ),
    ],
)
def test_registry_rejects_a_source_cycle_naming_a_case_on_it(
    cases: tuple[ReadCase, ...], in_cycle: set[str]
) -> None:
    with pytest.raises(RegistryError, match="cycle") as raised:
        Registry(cases, ())
    named = str(raised.value).split(":")[0]
    assert named in in_cycle


def test_registry_accepts_a_source_chain_and_finds_a_case_by_method() -> None:
    chain = (
        _case("get_documents", source="get_accounts"),
        _case("get_accounts"),
        _case("get_document", source="get_documents"),
    )

    built = Registry(chain, (NeverCall("logout", Kind.SESSION),))

    assert built.case("get_document") is chain[2]
    with pytest.raises(KeyError, match="logout"):
        built.case("logout")


def test_collect_on_the_case_package_holds_every_declaration_of_its_modules() -> None:
    collected = collect()

    package = importlib.import_module(registry.CASES_PACKAGE)
    for info in pkgutil.iter_modules(package.__path__):
        module = importlib.import_module(f"{registry.CASES_PACKAGE}.{info.name}")
        assert all(case in collected.cases for case in module.CASES)
        assert all(entry in collected.never_call for entry in module.NEVER_CALL)


class _Sample:
    LIMIT = 3

    def get_read(self) -> None: ...

    def get_covered(self) -> None: ...

    def place_listed(self) -> None: ...

    def place_unlisted(self) -> None: ...

    def _private_helper(self) -> None: ...

    @property
    def state(self) -> int:
        return 0

    @staticmethod
    def build_static() -> None: ...

    @classmethod
    def build_class(cls) -> None: ...


def test_uncovered_names_exactly_the_public_methods_with_neither_case_nor_entry() -> None:
    sample_registry = Registry((_case("get_covered"),), (NeverCall("place_listed", Kind.ORDER),))

    assert uncovered(_Sample, sample_registry) == [
        "build_class",
        "build_static",
        "get_read",
        "place_unlisted",
    ]


def test_uncovered_names_nothing_when_every_public_method_is_declared() -> None:
    full = Registry(
        (_case("get_read"), _case("get_covered"), _case("build_class")),
        (
            NeverCall("place_listed", Kind.ORDER),
            NeverCall("place_unlisted", Kind.ACCOUNT_EDIT),
            NeverCall("build_static", Kind.SESSION),
        ),
    )

    assert uncovered(_Sample, full) == []


def test_every_public_client_method_has_a_case_or_a_never_call_entry(http: HttpMock) -> None:
    # The live suite's test_uncovered checks the same, but only on a live run; here a new
    # public method without a case fails its own change. Collecting imports the case modules
    # and calls nothing.
    assert uncovered(Client, collect()) == []
    assert http.calls == []
