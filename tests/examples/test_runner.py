"""The example runner's own tests, on synthetic Markdown and modules only.

Each test writes its own Markdown files or modules under ``tmp_path`` (or passes the
runner literal text) and asserts only on those, so pages and blocks added later change
nothing here.
"""

import asyncio
import importlib
import logging
import sys
import traceback
from collections.abc import Callable, Iterator
from pathlib import Path
from types import ModuleType
from typing import Any

import httpx2
import pytest

from greenrobin_stocks._core import RemovedNameError
from tests.conftest import HttpMock
from tests.examples.test_examples import (
    Block,
    collect,
    example_files,
    python_blocks,
    replies_for,
    replies_module,
    run_block,
    unmatched_replies,
    unrun_python_fences,
)

FENCE = "```"


@pytest.fixture
def synthetic_package(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, request: pytest.FixtureRequest
) -> Iterator[Callable[[str, str], str]]:
    """Write modules of one throwaway package under ``tmp_path``; give each's dotted name."""
    package = "runner_synthetic_" + "".join(c if c.isalnum() else "_" for c in request.node.name)
    (tmp_path / package).mkdir()
    (tmp_path / package / "__init__.py").write_text("", encoding="utf-8")
    monkeypatch.setattr(sys, "path", [str(tmp_path), *sys.path])
    importlib.invalidate_caches()

    def write(name: str, source: str) -> str:
        (tmp_path / package / f"{name}.py").write_text(source, encoding="utf-8")
        return f"{package}.{name}"

    yield write
    for name in [m for m in sys.modules if m == package or m.startswith(f"{package}.")]:
        del sys.modules[name]


def test_backtick_and_tilde_fences_are_blocks() -> None:
    markdown = f"Text.\n\n{FENCE}python\nx = 1\n{FENCE}\n\n~~~python\ny = 2\n~~~\n"

    assert python_blocks(markdown) == ["x = 1\n", "y = 2\n"]


def test_a_shorter_fence_inside_a_longer_one_is_body_text() -> None:
    markdown = f"````python\ns = '''\n{FENCE}\n'''\n````\n"

    assert python_blocks(markdown) == [f"s = '''\n{FENCE}\n'''\n"]


def test_a_closing_fence_of_the_other_character_does_not_close() -> None:
    markdown = f"{FENCE}python\na = 1\n~~~\nb = 2\n{FENCE}\n"

    assert python_blocks(markdown) == ["a = 1\n~~~\nb = 2\n"]


def test_an_indented_fence_has_its_body_dedented_by_the_fence_indent() -> None:
    markdown = f"- Step:\n\n  {FENCE}python\n  if True:\n      z = 3\n  {FENCE}\n"

    assert python_blocks(markdown) == ["if True:\n    z = 3\n"]


def test_the_first_word_of_the_info_string_decides() -> None:
    markdown = f'{FENCE}python title="x"\nt = 1\n{FENCE}\n'

    assert python_blocks(markdown) == ["t = 1\n"]


@pytest.mark.parametrize("info", ["bash", "console", "toml", "pycon", "py", "", "pythonic"])
def test_other_info_strings_are_not_run(info: str) -> None:
    markdown = f"{FENCE}{info}\nnot python\n{FENCE}\n"

    assert python_blocks(markdown) == []


@pytest.mark.parametrize(
    "opening",
    [
        f"{FENCE}py",
        f"{FENCE}Python",
        f"{FENCE}{{code-block}} python",
        "~~~{sourcecode} pycon",
        ":::{code-block} python",
    ],
)
def test_a_fence_rendered_as_python_that_does_not_run_is_found(opening: str) -> None:
    markdown = f"Text.\n\n{opening}\nx = 1\n{opening[:3]}\n"

    assert unrun_python_fences(markdown) == [opening[3:]]


@pytest.mark.parametrize(
    "opening",
    [
        f"{FENCE}python",
        f'{FENCE}python title="x"',
        f"{FENCE}bash",
        f"{FENCE}{{code-block}} bash",
        ":::{note}",
    ],
)
def test_a_running_or_non_python_fence_is_not_found(opening: str) -> None:
    markdown = f"{opening}\nx = 1\n{opening[:3]}\n"

    assert unrun_python_fences(markdown) == []


def test_a_backtick_line_with_a_backtick_in_its_info_is_not_a_fence() -> None:
    markdown = f"{FENCE}python `inline`\n{FENCE}python\nr = 1\n{FENCE}\n"

    assert python_blocks(markdown) == ["r = 1\n"]


def test_an_unclosed_fence_runs_to_the_end_of_the_file() -> None:
    markdown = f"{FENCE}python\nu = 1\nv = 2\n"

    assert python_blocks(markdown) == ["u = 1\nv = 2\n"]


def test_n_runnable_blocks_give_n_blocks_in_file_order() -> None:
    markdown = "".join(
        f"{FENCE}python\nn = {k}\n{FENCE}\n\n{FENCE}bash\necho {k}\n{FENCE}\n" for k in range(3)
    )

    assert python_blocks(markdown) == ["n = 0\n", "n = 1\n", "n = 2\n"]


def test_collect_reads_the_readme_then_each_page_and_names_each_block(tmp_path: Path) -> None:
    pages = tmp_path / "tests" / "examples" / "pages"
    pages.mkdir(parents=True)
    (tmp_path / "README.md").write_text(f"{FENCE}python\nr = 1\n{FENCE}\n", encoding="utf-8")
    (pages / "a-b.md").write_text(f"{FENCE}python\na = 1\n{FENCE}\n", encoding="utf-8")
    (pages / "notes.txt").write_text(f"{FENCE}python\nignored = 1\n{FENCE}\n", encoding="utf-8")

    blocks = collect(tmp_path)

    assert blocks == [
        Block("README.md", 1, "r = 1\n"),
        Block("tests/examples/pages/a-b.md", 1, "a = 1\n"),
    ]
    assert [b.test_id for b in blocks] == [
        "README.md-block-1",
        "tests/examples/pages/a-b.md-block-1",
    ]


def test_collect_numbers_blocks_from_one_within_each_file(tmp_path: Path) -> None:
    (tmp_path / "README.md").write_text(
        f"{FENCE}python\nfirst = 1\n{FENCE}\n{FENCE}python\nsecond = 2\n{FENCE}\n", encoding="utf-8"
    )

    blocks = collect(tmp_path)

    assert [(b.number, b.filename) for b in blocks] == [
        (1, "<README.md block 1>"),
        (2, "<README.md block 2>"),
    ]


def test_collect_finds_nothing_where_there_are_no_files(tmp_path: Path) -> None:
    assert collect(tmp_path) == []


def test_example_files_lists_only_files_that_exist(tmp_path: Path) -> None:
    pages = tmp_path / "tests" / "examples" / "pages"
    pages.mkdir(parents=True)
    (pages / "a.md").write_text("Text.\n", encoding="utf-8")

    assert example_files(tmp_path) == [pages / "a.md"]


def test_a_replies_module_with_no_readme_or_page_is_unmatched(tmp_path: Path) -> None:
    pages = tmp_path / "tests" / "examples" / "pages"
    replies = tmp_path / "tests" / "examples" / "replies"
    pages.mkdir(parents=True)
    replies.mkdir()
    (tmp_path / "README.md").write_text("Text.\n", encoding="utf-8")
    (pages / "a-b.md").write_text("Text.\n", encoding="utf-8")
    for name in ["__init__", "readme", "a_b", "gone"]:
        (replies / f"{name}.py").write_text("REPLIES = {}\n", encoding="utf-8")

    assert unmatched_replies(tmp_path) == ["tests/examples/replies/gone.py"]


@pytest.mark.parametrize(
    ("path", "module"),
    [
        ("README.md", "tests.examples.replies.readme"),
        ("tests/examples/pages/getting-started.md", "tests.examples.replies.getting_started"),
    ],
)
def test_replies_module_is_derived_from_the_path(path: str, module: str) -> None:
    assert replies_module(path) == module


def test_replies_for_an_absent_module_is_none(synthetic_package: Callable[[str, str], str]) -> None:
    present = synthetic_package("present", "REPLIES = {}\n")

    assert replies_for(present.replace("present", "absent"), 1) is None


def test_replies_for_a_missing_key_is_none_and_a_present_key_is_its_registration(
    synthetic_package: Callable[[str, str], str],
) -> None:
    module = synthetic_package("keyed", "def one(http):\n    pass\n\nREPLIES = {1: one}\n")

    assert replies_for(module, 2) is None
    found = replies_for(module, 1)
    assert found is not None
    assert found.__name__ == "one"


def test_an_import_error_inside_a_replies_module_propagates(
    synthetic_package: Callable[[str, str], str],
) -> None:
    module = synthetic_package("broken", "import runner_synthetic_no_such_module\nREPLIES = {}\n")

    with pytest.raises(ModuleNotFoundError, match="runner_synthetic_no_such_module"):
        replies_for(module, 1)


def test_run_block_registers_the_blocks_replies_before_running_it(
    http: HttpMock, monkeypatch: pytest.MonkeyPatch
) -> None:
    url = "https://api.robinhood.com/runner-synthetic/"

    def first(mock: HttpMock) -> None:
        mock.get(url, json={"ok": 1})

    replies = ModuleType("tests.examples.replies.runner_synthetic")
    vars(replies)["REPLIES"] = {1: first}
    monkeypatch.setitem(sys.modules, replies.__name__, replies)
    text = f"import httpx2\nhttpx2.get({url!r}).raise_for_status()\n"

    run_block(Block("tests/examples/pages/runner-synthetic.md", 1, text), http)

    assert [str(call.request.url) for call in http.calls] == [url]


def test_a_raising_block_raises_and_its_traceback_names_the_file_and_block(http: HttpMock) -> None:
    block = Block("README.md", 2, "x = 1\nraise ValueError('runner synthetic failure')\n")

    with pytest.raises(ValueError, match="runner synthetic failure") as info:
        run_block(block, http)

    frames = traceback.extract_tb(info.value.__traceback__)
    assert (frames[-1].filename, frames[-1].lineno) == ("<README.md block 2>", 2)


@pytest.mark.parametrize(
    ("text", "error"),
    [
        (
            "import greenrobin_stocks\ngreenrobin_stocks.Client().runner_no_such_method()\n",
            AttributeError,
        ),
        ("import greenrobin_stocks\ngreenrobin_stocks.runner_no_such_name\n", AttributeError),
        (
            "import greenrobin_stocks\ngreenrobin_stocks.login('username', 'password')\n",
            RemovedNameError,
        ),
    ],
)
def test_a_block_calling_a_name_the_library_lacks_raises(
    http: HttpMock, text: str, error: type[Exception]
) -> None:
    with pytest.raises(error):
        run_block(Block("tests/examples/pages/runner-synthetic.md", 1, text), http)


def test_a_block_runs_as_main(http: HttpMock) -> None:
    run_block(
        Block(
            "tests/examples/pages/runner-synthetic.md",
            1,
            "if __name__ != '__main__':\n    raise AssertionError(__name__)\n",
        ),
        http,
    )


def test_a_block_does_not_see_another_blocks_names(http: HttpMock) -> None:
    page = "tests/examples/pages/runner-synthetic.md"
    run_block(Block(page, 1, "runner_shared = 1\n"), http)

    with pytest.raises(NameError, match="runner_shared"):
        run_block(Block(page, 2, "runner_shared\n"), http)


PROBE = """\
import logging

CLOSED = []
LOOPS = []


class Recording(logging.Handler):
    def emit(self, record):
        pass

    def close(self):
        CLOSED.append(self)
        super().close()
"""

CHANGE_EVERYTHING = """\
import asyncio
import importlib
import logging

from {probe} import LOOPS, Recording

root = logging.getLogger()
library = logging.getLogger("greenrobin_stocks")
root.addHandler(Recording())
library.addHandler(Recording())
root.setLevel(logging.DEBUG)
library.setLevel(logging.ERROR)
library.propagate = False
library.disabled = True
logging.disable(logging.CRITICAL)
loop = asyncio.new_event_loop()
LOOPS.append(loop)
asyncio.set_event_loop(loop)
"""


def _logging_state() -> tuple[Any, ...]:
    root = logging.getLogger()
    library = logging.getLogger("greenrobin_stocks")
    return (
        list(root.handlers),
        root.level,
        list(library.handlers),
        library.level,
        library.propagate,
        library.disabled,
        logging.root.manager.disable,
    )


@pytest.mark.parametrize("ending", ["", "raise RuntimeError('after the changes')\n"])
def test_run_block_restores_the_state_a_block_changes(
    http: HttpMock,
    synthetic_package: Callable[[str, str], str],
    monkeypatch: pytest.MonkeyPatch,
    ending: str,
) -> None:
    probe = synthetic_package("probe", PROBE)
    loop_calls: list[asyncio.AbstractEventLoop | None] = []
    set_event_loop = asyncio.set_event_loop

    def spy(loop: asyncio.AbstractEventLoop | None) -> None:
        loop_calls.append(loop)
        set_event_loop(loop)

    monkeypatch.setattr(asyncio, "set_event_loop", spy)
    before = _logging_state()
    block = Block(
        "tests/examples/pages/runner-synthetic.md",
        1,
        CHANGE_EVERYTHING.format(probe=probe) + ending,
    )

    try:
        run_block(block, http)
    except RuntimeError:
        assert ending
    finally:
        module = sys.modules[probe]
        for loop in module.LOOPS:
            loop.close()

    assert _logging_state() == before
    assert len(module.CLOSED) == 2
    assert loop_calls[0] is not None
    assert loop_calls[-1] is None


def test_a_block_sees_a_home_under_pytests_temp_directory(
    http: HttpMock,
    synthetic_package: Callable[[str, str], str],
    tmp_path_factory: pytest.TempPathFactory,
) -> None:
    probe = synthetic_package("homes", "HOMES = []\n")

    run_block(
        Block(
            "tests/examples/pages/runner-synthetic.md",
            1,
            f"from pathlib import Path\nfrom {probe} import HOMES\nHOMES.append(Path.home())\n",
        ),
        http,
    )

    [home] = sys.modules[probe].HOMES
    assert home.is_relative_to(tmp_path_factory.getbasetemp())


def test_a_request_with_no_reply_fails_naming_its_url(http: HttpMock) -> None:
    url = "https://api.robinhood.com/runner-unmatched/"
    block = Block(
        "tests/examples/pages/runner-synthetic.md", 1, f"import httpx2\nhttpx2.get({url!r})\n"
    )

    with pytest.raises(httpx2.ConnectError, match=f"unmocked request: GET {url}"):
        run_block(block, http)

    assert http.unmatched() == [f"GET {url}"]
    # The suite mock would fail this test at teardown for the request it just proved unmatched.
    http.reset()
