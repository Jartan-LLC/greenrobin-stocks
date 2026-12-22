"""The example runner's own tests, on synthetic Markdown and modules.

Each test writes its own Markdown files or modules under ``tmp_path`` (or passes the
runner literal text) and asserts only on those, so pages and blocks added later change
nothing here. The one exception, ``project_walks``' test, counts the walks of whatever
files the project has.
"""

import asyncio
import contextlib
import getpass
import importlib
import logging
import sys
import traceback
from collections import Counter
from collections.abc import Callable, Iterator, Mapping
from pathlib import Path
from types import ModuleType
from typing import Any

import httpx2
import pytest

from greenrobin_stocks._core import RemovedNameError
from tests.conftest import HttpMock, posts
from tests.examples import runner
from tests.examples.runner import (
    Block,
    Runnable,
    Walk,
    collect,
    duplicate_names,
    example_files,
    project_walks,
    replies_for,
    replies_module,
    run_block,
    stale_replies,
    unmatched_replies,
    unrun_python_fences,
    walk,
    walk_files,
)
from tests.harness import ScriptedStream
from tests.sessions.support import TOKEN_URL, token_answer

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

    assert [b.text for b in walk(markdown).blocks] == ["x = 1\n", "y = 2\n"]


def test_a_shorter_fence_inside_a_longer_one_is_body_text() -> None:
    markdown = f"````python\ns = '''\n{FENCE}\n'''\n````\n"

    assert [b.text for b in walk(markdown).blocks] == [f"s = '''\n{FENCE}\n'''\n"]


def test_a_closing_fence_of_the_other_character_does_not_close() -> None:
    markdown = f"{FENCE}python\na = 1\n~~~\nb = 2\n{FENCE}\n"

    assert [b.text for b in walk(markdown).blocks] == ["a = 1\n~~~\nb = 2\n"]


def test_an_indented_fence_has_its_body_dedented_by_the_fence_indent() -> None:
    markdown = f"- Step:\n\n  {FENCE}python\n  if True:\n      z = 3\n  {FENCE}\n"

    assert [b.text for b in walk(markdown).blocks] == ["if True:\n    z = 3\n"]


def test_the_first_word_of_the_info_string_decides() -> None:
    markdown = f'{FENCE}python title="x"\nt = 1\n{FENCE}\n'

    assert [b.text for b in walk(markdown).blocks] == ["t = 1\n"]


@pytest.mark.parametrize("info", ["bash", "console", "toml", "pycon", "py", "", "pythonic"])
def test_other_info_strings_are_not_run(info: str) -> None:
    markdown = f"{FENCE}{info}\nnot python\n{FENCE}\n"

    assert [b.text for b in walk(markdown).blocks] == []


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

    assert walk(markdown).unrun == (opening[3:],)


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

    assert walk(markdown).unrun == ()


@pytest.mark.parametrize("outer", ["````", "~~~~"])
def test_a_python_fence_inside_a_directive_fence_is_walked(outer: str) -> None:
    markdown = (
        f"{FENCE}python first\na = 1\n{FENCE}\n\n"
        f"{outer}{{note}}\nText.\n\n{FENCE}python inner\nb = 2\n{FENCE}\n\n{FENCE}py\nc = 3\n"
        f"{FENCE}\n{outer}\n\n{FENCE}python last\nd = 4\n{FENCE}\n"
    )

    walked = walk(markdown)

    assert walked.blocks == (
        Runnable(1, "first", "a = 1\n"),
        Runnable(2, "inner", "b = 2\n"),
        Runnable(3, "last", "d = 4\n"),
    )
    assert walked.unrun == ("py",)


@pytest.mark.parametrize("directive", ["code-block", "sourcecode", "code", "code-cell"])
def test_a_fence_inside_a_literal_directive_is_text(directive: str) -> None:
    markdown = (
        f"````{{{directive}}} markdown\n{FENCE}python\nx = 1\n{FENCE}\n:::{{code-block}} py\n````\n"
    )

    walked = walk(markdown)

    assert (walked.blocks, walked.unrun) == ((), ())


def test_a_backtick_line_with_a_backtick_in_its_info_is_not_a_fence() -> None:
    markdown = f"{FENCE}python `inline`\n{FENCE}python\nr = 1\n{FENCE}\n"

    assert [b.text for b in walk(markdown).blocks] == ["r = 1\n"]


def test_an_unclosed_fence_runs_to_the_end_of_the_file() -> None:
    markdown = f"{FENCE}python\nu = 1\nv = 2\n"

    assert [b.text for b in walk(markdown).blocks] == ["u = 1\nv = 2\n"]


def test_n_runnable_blocks_give_n_blocks_in_file_order() -> None:
    markdown = "".join(
        f"{FENCE}python\nn = {k}\n{FENCE}\n\n{FENCE}bash\necho {k}\n{FENCE}\n" for k in range(3)
    )

    assert [b.text for b in walk(markdown).blocks] == ["n = 0\n", "n = 1\n", "n = 2\n"]


def test_collect_reads_the_readme_then_each_page_and_names_each_block(tmp_path: Path) -> None:
    pages = tmp_path / "tests" / "examples" / "pages"
    pages.mkdir(parents=True)
    (tmp_path / "README.md").write_text(f"{FENCE}python\nr = 1\n{FENCE}\n", encoding="utf-8")
    (pages / "a-b.md").write_text(f"{FENCE}python\na = 1\n{FENCE}\n", encoding="utf-8")
    (pages / "notes.txt").write_text(f"{FENCE}python\nignored = 1\n{FENCE}\n", encoding="utf-8")

    blocks = collect(walk_files(tmp_path))

    assert blocks == [
        Block("README.md", 1, None, "r = 1\n"),
        Block("tests/examples/pages/a-b.md", 1, None, "a = 1\n"),
    ]
    assert [b.test_id for b in blocks] == [
        "README.md-block-1",
        "tests/examples/pages/a-b.md-block-1",
    ]


def test_collect_numbers_blocks_from_one_within_each_file(tmp_path: Path) -> None:
    (tmp_path / "README.md").write_text(
        f"{FENCE}python\nfirst = 1\n{FENCE}\n{FENCE}python\nsecond = 2\n{FENCE}\n", encoding="utf-8"
    )

    blocks = collect(walk_files(tmp_path))

    assert [(b.number, b.filename) for b in blocks] == [
        (1, "<README.md block 1>"),
        (2, "<README.md block 2>"),
    ]


def test_collect_finds_nothing_where_there_are_no_files(tmp_path: Path) -> None:
    assert collect(walk_files(tmp_path)) == []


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

    assert replies_for(present.replace("present", "absent"), "one") is None


def test_replies_for_a_missing_key_is_none_and_a_present_key_is_its_registration(
    synthetic_package: Callable[[str, str], str],
) -> None:
    module = synthetic_package(
        "keyed", "def one(http, stream):\n    pass\n\nREPLIES = {'one': one}\n"
    )

    assert replies_for(module, "two") is None
    assert replies_for(module, None) is None
    found = replies_for(module, "one")
    assert found is not None
    assert found.__name__ == "one"


def test_an_import_error_inside_a_replies_module_propagates(
    synthetic_package: Callable[[str, str], str],
) -> None:
    module = synthetic_package("broken", "import runner_synthetic_no_such_module\nREPLIES = {}\n")

    with pytest.raises(ModuleNotFoundError, match="runner_synthetic_no_such_module"):
        replies_for(module, "one")


def test_run_block_registers_the_blocks_replies_before_running_it(
    http: HttpMock, monkeypatch: pytest.MonkeyPatch
) -> None:
    url = "https://api.robinhood.com/runner-synthetic/"

    def first(mock: HttpMock, stream: ScriptedStream) -> None:
        mock.get(url, json={"ok": 1})

    replies = ModuleType("tests.examples.replies.runner_synthetic")
    vars(replies)["REPLIES"] = {"first": first}
    monkeypatch.setitem(sys.modules, replies.__name__, replies)
    text = f"import httpx2\nhttpx2.get({url!r}).raise_for_status()\n"

    run_block(Block("tests/examples/pages/runner-synthetic.md", 1, "first", text), http)

    assert [str(call.request.url) for call in http.calls] == [url]


@pytest.mark.parametrize(
    "text",
    [
        "import greenrobin_stocks\n"
        "with greenrobin_stocks.Client() as rh:\n"
        "    rh.login('username')\n",
        "import asyncio\n"
        "import greenrobin_stocks\n"
        "async def main():\n"
        "    async with greenrobin_stocks.AsyncClient() as rh:\n"
        "        await rh.login('username')\n"
        "asyncio.run(main())\n",
    ],
    ids=["Client", "AsyncClient"],
)
def test_a_block_logging_in_with_the_username_only_is_answered_the_made_up_password(
    http: HttpMock, text: str
) -> None:
    http.post(TOKEN_URL, json=token_answer())
    prompt = getpass.getpass

    run_block(Block("tests/examples/pages/runner-synthetic.md", 1, None, text), http)

    [(_, _, body)] = posts(http)
    assert body["password"] == runner.PROMPTED_PASSWORD
    assert getpass.getpass is prompt


def test_a_raising_block_raises_and_its_traceback_names_the_file_and_block(http: HttpMock) -> None:
    block = Block("README.md", 2, None, "x = 1\nraise ValueError('runner synthetic failure')\n")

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
        run_block(Block("tests/examples/pages/runner-synthetic.md", 1, None, text), http)


def test_a_block_runs_as_main(http: HttpMock) -> None:
    run_block(
        Block(
            "tests/examples/pages/runner-synthetic.md",
            1,
            None,
            "if __name__ != '__main__':\n    raise AssertionError(__name__)\n",
        ),
        http,
    )


def test_a_block_does_not_see_another_blocks_names(http: HttpMock) -> None:
    page = "tests/examples/pages/runner-synthetic.md"
    run_block(Block(page, 1, None, "runner_shared = 1\n"), http)

    with pytest.raises(NameError, match="runner_shared"):
        run_block(Block(page, 2, None, "runner_shared\n"), http)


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
        None,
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
            None,
            f"from pathlib import Path\nfrom {probe} import HOMES\nHOMES.append(Path.home())\n",
        ),
        http,
    )

    [home] = sys.modules[probe].HOMES
    assert home.is_relative_to(tmp_path_factory.getbasetemp())


def test_a_request_with_no_reply_fails_naming_its_url(http: HttpMock) -> None:
    url = "https://api.robinhood.com/runner-unmatched/"
    block = Block(
        "tests/examples/pages/runner-synthetic.md", 1, None, f"import httpx2\nhttpx2.get({url!r})\n"
    )

    with pytest.raises(httpx2.ConnectError, match=f"unmocked request: GET {url}"):
        run_block(block, http)

    assert http.unmatched() == [f"GET {url}"]
    # The suite mock would fail this test at teardown for the request it just proved unmatched.
    http.reset()


def test_the_second_info_word_names_a_block_and_a_block_without_one_has_none() -> None:
    markdown = f"{FENCE}python quotes-client\nq = 1\n{FENCE}\n\n{FENCE}python\nu = 2\n{FENCE}\n"

    assert walk(markdown).blocks == (
        Runnable(1, "quotes-client", "q = 1\n"),
        Runnable(2, None, "u = 2\n"),
    )


def test_a_named_block_is_identified_by_its_name_and_an_unnamed_one_by_its_ordinal() -> None:
    named = Block("README.md", 1, "quick-start", "")
    unnamed = Block("README.md", 2, None, "")

    assert (named.test_id, named.filename) == ("README.md-quick-start", "<README.md quick-start>")
    assert (unnamed.test_id, unnamed.filename) == ("README.md-block-2", "<README.md block 2>")


def test_the_lines_outside_fences_are_kept_in_order() -> None:
    markdown = f"# Title\n\n{FENCE}python kept\n# not a heading\n{FENCE}\n\n## After\n"

    assert walk(markdown).outside == ("# Title", "", "", "## After")


def test_a_name_used_twice_in_one_file_is_reported() -> None:
    twice = f"{FENCE}python kept\na = 1\n{FENCE}\n{FENCE}python kept\nb = 2\n{FENCE}\n"
    once = f"{FENCE}python kept\nc = 3\n{FENCE}\n{FENCE}python\nd = 4\n{FENCE}\n{FENCE}python\n{FENCE}\n"

    assert duplicate_names({"a.md": walk(twice), "b.md": walk(once)}) == {"a.md": ["kept"]}


def _no_replies(http: HttpMock, stream: ScriptedStream) -> None:
    pass


def test_a_replies_key_naming_no_block_of_its_file_is_reported(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    replies = ModuleType("tests.examples.replies.runner_stale")
    vars(replies)["REPLIES"] = {"kept": _no_replies, "gone": _no_replies}
    monkeypatch.setitem(sys.modules, replies.__name__, replies)
    walks = {"tests/examples/pages/runner-stale.md": walk(f"{FENCE}python kept\n{FENCE}\n")}

    assert stale_replies(walks) == {"tests/examples/pages/runner-stale.md": ["gone"]}


@pytest.mark.parametrize("inserted", ["python inserted", "python"], ids=["named", "unnamed"])
def test_a_block_inserted_before_a_named_one_leaves_its_replies_and_its_request(
    tmp_path: Path, http: HttpMock, monkeypatch: pytest.MonkeyPatch, inserted: str
) -> None:
    # GIVEN a page whose block named "kept" has the only registration
    url = "https://api.robinhood.com/runner-keying/"

    def kept(mock: HttpMock, stream: ScriptedStream) -> None:
        mock.get(url, json={"ok": 1})

    replies = ModuleType("tests.examples.replies.runner_keying")
    vars(replies)["REPLIES"] = {"kept": kept}
    monkeypatch.setitem(sys.modules, replies.__name__, replies)
    page = tmp_path / "tests" / "examples" / "pages" / "runner-keying.md"
    page.parent.mkdir(parents=True)
    kept_block = (
        f"{FENCE}python kept\nimport httpx2\nhttpx2.get({url!r}).raise_for_status()\n{FENCE}\n"
    )

    def run_kept() -> tuple[int, object, list[str]]:
        http.reset()
        blocks = collect(walk_files(tmp_path))
        [block] = [block for block in blocks if block.name == "kept"]
        registration = replies_for(replies_module(block.path), block.name)
        run_block(block, http)
        others = [replies_for(replies_module(b.path), b.name) for b in blocks if b is not block]
        assert others == [None] * (len(blocks) - 1)
        return block.number, registration, [str(call.request.url) for call in http.calls]

    page.write_text(kept_block, encoding="utf-8")
    before = run_kept()

    # WHEN a Python block is inserted before it
    page.write_text(f"{FENCE}{inserted}\nother = 1\n{FENCE}\n\n{kept_block}", encoding="utf-8")
    after = run_kept()

    # THEN it moved to second place, yet keeps its registration and sends the same request
    assert before == (1, kept, [url])
    assert after == (2, kept, [url])


def _counting_walks(monkeypatch: pytest.MonkeyPatch) -> Counter[str]:
    walked: Counter[str] = Counter()
    real = runner.walk

    def spy(markdown: str) -> Walk:
        walked[markdown] += 1
        return real(markdown)

    monkeypatch.setattr(runner, "walk", spy)
    return walked


def test_walk_files_walks_each_file_once(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    pages = tmp_path / "tests" / "examples" / "pages"
    pages.mkdir(parents=True)
    texts = {
        "README.md": f"{FENCE}python r\nr = 1\n{FENCE}\n",
        "tests/examples/pages/a.md": "A.\n",
        "tests/examples/pages/b.md": f"{FENCE}py\nb = 1\n{FENCE}\n",
    }
    for path, text in texts.items():
        (tmp_path / path).write_text(text, encoding="utf-8")
    walked = _counting_walks(monkeypatch)

    walks = walk_files(tmp_path)

    assert list(walks) == list(texts)
    assert walked == Counter(texts.values())


def test_collect_and_the_unrun_finder_read_only_the_walks_they_are_given(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # No file exists at the path, and walking anything again fails the test.
    walked = _counting_walks(monkeypatch)
    path = "tests/examples/pages/runner-nowhere.md"
    walks = {path: Walk((Runnable(1, "n", "n = 1\n"),), ("py",), ())}

    assert collect(walks) == [Block(path, 1, "n", "n = 1\n")]
    assert unrun_python_fences(walks) == [f"{path} (py)"]
    assert not walked


@pytest.fixture
def fresh_project_walks() -> Iterator[None]:
    """Empty ``project_walks``' cache, then give it back the run's walks afterwards."""
    held = project_walks()
    project_walks.cache_clear()
    yield

    # The page test took its page from the run's walks at import, and checks it is the same.
    def held_walks(root: Path) -> Mapping[str, Walk]:
        return held

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(runner, "walk_files", held_walks)
        project_walks.cache_clear()
        assert project_walks() is held


@pytest.mark.usefixtures("fresh_project_walks")
def test_project_walks_walks_each_project_file_once_across_calls(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    walked = _counting_walks(monkeypatch)
    files = example_files(runner.PROJECT_ROOT)

    first = project_walks()
    second = project_walks()

    assert second is first
    assert list(first) == [file.relative_to(runner.PROJECT_ROOT).as_posix() for file in files]
    assert walked == Counter(file.read_text(encoding="utf-8") for file in files)


OPENING_URL = "https://api.robinhood.com/runner-stream/"
_UPGRADE = '{"Upgrade": "websocket", "Connection": "Upgrade"}'

OPENINGS = {
    "Client": f"""\
import httpx2

with httpx2.Client() as client:
    response = client.get({OPENING_URL!r}, headers={_UPGRADE})
assert response.status_code == 101, response.status_code
""",
    "AsyncClient": f"""\
import asyncio

import httpx2


async def main():
    async with httpx2.AsyncClient() as client:
        response = await client.get({OPENING_URL!r}, headers={_UPGRADE})
    assert response.status_code == 101, response.status_code


asyncio.run(main())
""",
}


def _stream_replies(
    monkeypatch: pytest.MonkeyPatch, *, script: bool
) -> tuple[str, list[ScriptedStream]]:
    """Register a block named "opens" whose replies keep its stream, scripting it if asked."""
    streams: list[ScriptedStream] = []

    def opens(http: HttpMock, stream: ScriptedStream) -> None:
        if script:
            stream.close(1000)
        streams.append(stream)

    replies = ModuleType("tests.examples.replies.runner_stream")
    vars(replies)["REPLIES"] = {"opens": opens}
    monkeypatch.setitem(sys.modules, replies.__name__, replies)
    return "tests/examples/pages/runner-stream.md", streams


@pytest.mark.parametrize("client", list(OPENINGS))
def test_a_scripted_stream_receives_the_blocks_opening(
    http: HttpMock, monkeypatch: pytest.MonkeyPatch, client: str
) -> None:
    path, streams = _stream_replies(monkeypatch, script=True)

    run_block(Block(path, 1, "opens", OPENINGS[client]), http)

    [stream] = streams
    assert [str(opening.url) for opening in stream.openings] == [OPENING_URL]
    assert http.calls == []


@pytest.mark.parametrize("client", list(OPENINGS))
def test_an_opening_with_nothing_scripted_fails_at_once_as_unmatched(
    http: HttpMock, monkeypatch: pytest.MonkeyPatch, client: str
) -> None:
    path, streams = _stream_replies(monkeypatch, script=False)

    with pytest.raises(httpx2.ConnectError, match=f"unmocked request: GET {OPENING_URL}"):
        run_block(Block(path, 1, "opens", OPENINGS[client]), http)

    assert [stream.openings for stream in streams] == [[]]
    assert http.unmatched() == [f"GET {OPENING_URL}"]
    # The suite mock would fail this test at teardown for the request it just proved unmatched.
    http.reset()


@pytest.mark.parametrize("ending", ["", "raise RuntimeError('after the block')\n"])
def test_run_block_restores_both_transport_methods(
    http: HttpMock, monkeypatch: pytest.MonkeyPatch, ending: str
) -> None:
    path, _ = _stream_replies(monkeypatch, script=True)
    suites = (httpx2.HTTPTransport.handle_request, httpx2.AsyncHTTPTransport.handle_async_request)
    outcome = pytest.raises(RuntimeError) if ending else contextlib.nullcontext()

    with outcome:
        run_block(Block(path, 1, "opens", OPENINGS["Client"] + ending), http)

    assert httpx2.HTTPTransport.handle_request is suites[0]
    assert httpx2.AsyncHTTPTransport.handle_async_request is suites[1]
