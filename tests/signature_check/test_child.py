"""The surface child, run through the default launcher on package sources the tests write.

Each source is a made-up ``greenrobin_stocks`` under ``tmp_path``; one test reads the
installed package to show the child reads it as the API diff report's reader does.
"""

from dataclasses import replace
from pathlib import Path

import pytest

from tests.api_diff.surface import read_surface
from tests.signature_check.baseline import ReadFailure, launch_child
from tests.signature_check.child import main
from tests.signature_check.conftest import SOURCE_BODY, method, param, sig, write_source
from tests.signature_check.records import CALLER_BUILT, Export

pytestmark = pytest.mark.unit

UNEXPORTED_ANNOTATION = """\
from greenrobin_stocks._models.model import Model

__version__ = "4.0.0"


class _State:
    pass


class UnknownContract:
    def __init__(self, state: _State) -> None:
        self.state = state


class Stream:
    def __init__(self, state: _State) -> None:
        self.state = state


class Client:
    pass


class AsyncClient:
    pass


__all__ = ["Client", "AsyncClient", "UnknownContract", "Stream"]
"""


def with_line(after: str, line: str) -> str:
    """``SOURCE_BODY`` with ``line`` added after the line ``after``."""
    assert after in SOURCE_BODY
    return SOURCE_BODY.replace(after, f"{after}\n{line}")


def test_a_written_source_reads_with_its_exports_methods_and_constructors(
    tmp_path: Path,
) -> None:
    source = write_source(tmp_path)

    read = launch_child(source)

    assert read.version == "4.0.0"
    assert read.exports == (
        Export("Client", "client"),
        Export("AsyncClient", "client"),
        Export("Thing", "model"),
        Export("Oops", "exception"),
        Export("NoPrice", "type"),
        Export("Plain", "type"),
    )
    get_thing = (
        param("symbol", "positional-only", annotation="str"),
        param("raw", "keyword-only", "False", "bool"),
    )
    init = (param("timeout", "keyword-only", "10.0", "float"),)
    assert read.methods == (
        method("Client", "__init__", *init, returns="None"),
        method("Client", "get_thing", *get_thing, returns="Thing"),
        method("AsyncClient", "__init__", *init, returns="None"),
        method("AsyncClient", "get_thing", *get_thing, returns="Thing", coroutine=True),
    )
    assert read.constructors == (
        sig("NoPrice", "__init__", param("size", default="3", annotation="int"), returns="None"),
    )
    assert read.problems == ()


def test_a_constructor_annotation_naming_an_unexported_class_still_reads(
    tmp_path: Path,
) -> None:
    source = write_source(tmp_path, UNEXPORTED_ANNOTATION)

    read = launch_child(source)

    assert read.constructors == (
        sig(
            "UnknownContract",
            "__init__",
            param("state", annotation="<no stable text>"),
            returns="None",
        ),
    )
    assert len(read.problems) == 1
    assert read.problems[0].startswith(
        "UnknownContract.__init__: parameter state: annotation has no stable text: class "
    )


def test_a_constructor_of_a_class_callers_dont_build_is_not_read(tmp_path: Path) -> None:
    # Stream's constructor takes a private type, as QuoteStream's does: it is neither read nor
    # reported, though the same constructor on a caller-built class is.
    source = write_source(tmp_path, UNEXPORTED_ANNOTATION)

    read = launch_child(source)

    assert Export("Stream", "type") in read.exports
    assert "Stream" not in {c.owner for c in read.constructors}
    assert not [p for p in read.problems if p.startswith("Stream.")]


def test_a_problem_in_another_method_of_an_exported_class_is_not_kept(tmp_path: Path) -> None:
    body = with_line(
        "        self.size = size", "\n    def area(self, unit=object()):\n        pass"
    )
    source = write_source(tmp_path, body)

    read = launch_child(source)

    assert read.problems == ()


def test_a_client_default_with_no_stable_text_makes_the_read_fail(tmp_path: Path) -> None:
    body = with_line(
        "        return Thing()\n\n\nclass AsyncClient:",
        "    def get_more(self, unit=object()):\n        pass\n",
    )
    source = write_source(tmp_path, body)

    with pytest.raises(
        ReadFailure, match=r"Client\.get_more: parameter unit: default has no stable"
    ):
        launch_child(source)


def test_a_source_that_fails_to_import_makes_the_read_fail(tmp_path: Path) -> None:
    source = write_source(tmp_path, "from greenrobin_stocks._gone import Client\n")

    with pytest.raises(ReadFailure, match="exited with status 1: ModuleNotFoundError"):
        launch_child(source)


def test_a_source_without_the_package_fails_rather_than_read_the_installed_one(
    tmp_path: Path,
) -> None:
    with pytest.raises(ReadFailure, match="SourceMismatchError: greenrobin_stocks was imported"):
        launch_child(tmp_path)


def test_a_coroutine_turned_plain_reads_with_its_flag_cleared(tmp_path: Path) -> None:
    plain = SOURCE_BODY.replace("    async def get_thing", "    def get_thing")
    assert plain != SOURCE_BODY

    sources = [
        write_source(tmp_path / name, body) for name, body in (("a", SOURCE_BODY), ("b", plain))
    ]

    coroutine, cleared = launch_child(sources[0]), launch_child(sources[1])
    assert cleared == replace(
        coroutine,
        methods=tuple(
            replace(m, coroutine=False) if m.label == "AsyncClient.get_thing" else m
            for m in coroutine.methods
        ),
    )
    assert cleared != coroutine


def test_the_installed_surface_is_the_one_the_diff_report_reader_reads() -> None:
    expected = read_surface()

    read = launch_child(None)

    assert read.exports == tuple(Export(e.name, e.kind) for e in expected.exports)
    assert [
        (
            m.owner,
            m.name,
            [(p.name, p.kind, p.default, p.annotation) for p in m.parameters],
            m.returns,
            m.coroutine,
        )
        for m in read.methods
    ] == [
        (
            m.client,
            m.name,
            [(p.name, p.kind, p.default, p.annotation) for p in m.parameters],
            m.returns,
            m.coroutine,
        )
        for m in expected.methods
    ]


def test_the_installed_read_has_constructors_of_exactly_the_caller_built_types() -> None:
    read = launch_child(None)

    assert sorted(c.owner for c in read.constructors) == sorted(CALLER_BUILT)
    # Nor does it keep a problem of another exported class's constructor, such as a stream's.
    owners = {p.split(".__init__: ", 1)[0] for p in read.problems if ".__init__: " in p}
    assert owners <= {*CALLER_BUILT, "Client", "AsyncClient"}


def test_the_child_refuses_more_than_one_source(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["a", "b"]) == 2
    assert "usage:" in capsys.readouterr().err
