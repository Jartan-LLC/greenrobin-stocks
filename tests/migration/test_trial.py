"""The migration trial: the last fresh-agent run's script runs to its end against the mocks.

The script is the archive's ``__main__.py``, stored as the agent produced it (``trial.md``).
Each ``rh.<function>(...)`` call of the 3.4.0 sample has one row in ``trial.md``'s rule map,
and ``fixtures/expected.json`` gives, by sample line, the requests its 4.0.0 counterpart must
send (``send``) or, for a caller-decision call, the request it must not send (``never``). The
tying checks keep the sample, the map, the expectations, the archives and their run sections in
step, so a call can't sit outside the map, a script outside its archive's reply or an archive
apart from the run section that records it.

Every file read here is under ``tests/migration/``, located from this module's path.
"""

import ast
import hashlib
import json
import logging
import re
import runpy
import warnings
import zipfile
from collections.abc import Callable, Generator, Mapping
from contextlib import contextmanager
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any, NoReturn, TypedDict, cast
from urllib.parse import parse_qsl, urlsplit

import httpx2
import pytest

from tests.conftest import Call, HttpMock, sent
from tests.migration.record import RECORD, Row, rule_map

pytestmark = pytest.mark.unit

HERE = Path(__file__).parent
SAMPLE = HERE / "sample_340.py.txt"
RUNS = HERE / "runs"
REPLIES = HERE / "fixtures" / "replies.json"
EXPECTED = HERE / "fixtures" / "expected.json"


class _RequiredRequest(TypedDict):
    method: str
    url: str


class Request(_RequiredRequest, total=False):
    """A request a sample line expects: method, URL without query, and subsets of both."""

    query: dict[str, Any]
    body: dict[str, Any]


class LineExpectation(TypedDict, total=False):
    """A sample line's expectation: ``send`` for a ``no`` row, ``never`` for a ``yes`` row."""

    send: list[Request]
    never: list[Request]


# Reading the sample, the expectations and the archives


def sample_calls(source: str) -> dict[int, list[str]]:
    """Each sample line holding an ``rh.<function>(...)`` call, with the source of each."""
    calls: dict[int, list[str]] = {}
    for node in ast.walk(ast.parse(source)):
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and isinstance(node.func.value, ast.Name)
            and node.func.value.id == "rh"
        ):
            calls.setdefault(node.lineno, []).append(ast.get_source_segment(source, node) or "")
    return dict(sorted(calls.items()))


def expectations() -> dict[int, LineExpectation]:
    """``fixtures/expected.json``, keyed by sample line."""
    data = cast("dict[str, LineExpectation]", json.loads(EXPECTED.read_text(encoding="utf-8")))
    return {int(line): expectation for line, expectation in data.items()}


def archives() -> list[Path]:
    """The run archives, in run order."""
    numbered = {
        int(match.group(1)): path
        for path in RUNS.glob("run-*.zip")
        if (match := re.fullmatch(r"run-([1-9][0-9]*)\.zip", path.name))
    }
    return [numbered[number] for number in sorted(numbered)]


def run_prompts() -> dict[str, bytes]:
    """Each run archive's ``prompt.txt``, by archive name, in run order."""
    runs = archives()
    assert runs, "no run archive under tests/migration/runs/"
    prompts: dict[str, bytes] = {}
    for path in runs:
        with zipfile.ZipFile(path) as archive:
            prompts[path.name] = archive.read("prompt.txt")
    return prompts


def run_outputs() -> dict[str, bytes]:
    """Each run archive's ``transcript.jsonl``, or ``reply.txt`` without one, by archive name."""
    outputs: dict[str, bytes] = {}
    for path in archives():
        with zipfile.ZipFile(path) as archive:
            output = "transcript.jsonl" if "transcript.jsonl" in archive.namelist() else "reply.txt"
            outputs[path.name] = archive.read(output)
    return outputs


def run_fields(record: str) -> dict[str, dict[str, str]]:
    """Each ``## Run N`` section's ``- Field: value`` lines, by its archive's name."""
    sections = re.findall(
        r"^## Run ([1-9][0-9]*)\n(.*?)(?=^## |\Z)", record, re.MULTILINE | re.DOTALL
    )
    return {
        f"run-{number}.zip": dict(re.findall(r"^- ([^:\n]+): (.*)$", body, re.MULTILINE))
        for number, body in sections
    }


def reply_of(archive: zipfile.ZipFile) -> str:
    """The agent's reply: the transcript's ``result`` event's text, or ``reply.txt``."""
    names = archive.namelist()
    if "transcript.jsonl" in names:
        events = [
            cast("dict[str, Any]", json.loads(line))
            for line in archive.read("transcript.jsonl").decode("utf-8").splitlines()
            if line.strip()
        ]
        results = [event for event in events if event.get("type") == "result"]
        assert results, f"{archive.filename}: the transcript has no result event"
        return cast("str", results[-1]["result"])
    return archive.read("reply.txt").decode("utf-8")


_OPENING_FENCE = re.compile(r"(`{3,})(?:python|py)[ \t]*")


def extract_script(reply: str) -> str | None:
    """The content of the reply's last fenced block tagged ``python`` or ``py``, or None.

    The lines between the opening and closing fence lines, each with its line ending.
    """
    lines = reply.splitlines(keepends=True)
    found: str | None = None
    index = 0
    while index < len(lines):
        opening = _OPENING_FENCE.fullmatch(lines[index].rstrip("\r\n"))
        if opening is None:
            index += 1
            continue
        closing = re.compile(f"`{{{len(opening.group(1))},}}[ \\t]*")
        end = next(
            (
                later
                for later in range(index + 1, len(lines))
                if closing.fullmatch(lines[later].rstrip("\r\n"))
            ),
            None,
        )
        if end is None:
            break
        found = "".join(lines[index + 1 : end])
        index = end + 1
    return found


# The tying checks, each returning what disagrees, by sample line


def map_problems(source: str, rows: Mapping[int, Row]) -> list[str]:
    """Where the sample's ``rh`` calls and the rule map's rows disagree."""
    calls = sample_calls(source)
    problems: list[str] = []
    for line, texts in calls.items():
        if len(texts) > 1:
            problems.append(f"sample line {line}: {len(texts)} rh calls on one line: {texts}")
        if line not in rows:
            problems.append(f"sample line {line}: no rule map row for {texts[0]}")
    for line, row in rows.items():
        if line not in calls:
            problems.append(f"sample line {line}: the map row's call {row.call} isn't on it")
        elif row.call not in calls[line]:
            problems.append(
                f"sample line {line}: the map row says {row.call}, the sample {calls[line][0]}"
            )
    return problems


def expectation_problems(
    expected: Mapping[int, LineExpectation], rows: Mapping[int, Row]
) -> list[str]:
    """Where the expectation data's lines and kinds disagree with the rule map."""
    problems = [
        f"sample line {line}: expectations but no map row" for line in expected if line not in rows
    ]
    for line, row in rows.items():
        want = {"never"} if row.caller_decision else {"send"}
        if line not in expected:
            problems.append(f"sample line {line}: map row {row.call} has no expectations")
        elif set(expected[line]) != want:
            problems.append(
                f"sample line {line}: expectations {sorted(expected[line])}, want {sorted(want)}"
            )
    return problems


def prompt_problems(sample: bytes, prompts: Mapping[str, bytes]) -> list[str]:
    """Each archive whose ``prompt.txt`` doesn't hold the sample's bytes unchanged."""
    framed = b"<script>\n" + sample + b"</script>"
    return [
        f"{name}: prompt.txt lacks the sample's bytes"
        for name, prompt in prompts.items()
        if framed not in prompt
    ]


def record_problems(
    fields: Mapping[str, Mapping[str, str]],
    prompts: Mapping[str, bytes],
    outputs: Mapping[str, bytes],
) -> list[str]:
    """Each run whose archive's prompt SHA-256, guide blob or output SHA-256 isn't recorded."""
    problems = [f"{name}: a run section with no archive" for name in fields if name not in prompts]
    for name, prompt in prompts.items():
        # The guide ends with a newline, and "</guide>" follows it directly.
        guide = prompt.partition(b"\n<guide>\n")[2].partition(b"\n</guide>\n")[0] + b"\n"
        # The blob hash `git hash-object` gives: SHA-1 of a "blob <size>" header and the bytes.
        blob = hashlib.sha1(b"blob %d\0" % len(guide) + guide, usedforsecurity=False)
        found = {
            "Prompt SHA-256": hashlib.sha256(prompt).hexdigest(),
            "Guide blob": blob.hexdigest(),
            "Output SHA-256": hashlib.sha256(outputs[name]).hexdigest(),
        }
        recorded = fields.get(name, {})
        problems += [
            f"{name}: {field} recorded as {recorded.get(field)}, the archive gives `{value}`"
            for field, value in found.items()
            if recorded.get(field) != f"`{value}`"
        ]
    return problems


# Matching recorded calls to expectations


def _without_query(url: str) -> str:
    parts = urlsplit(url)
    return f"{parts.scheme}://{parts.netloc}{parts.path}"


def _same_value(actual: Any, expected: Any) -> bool:
    if not isinstance(actual, bool) and not isinstance(expected, bool):
        try:
            return Decimal(str(actual)) == Decimal(str(expected))
        except InvalidOperation:
            pass
    return str(actual) == str(expected)


def _contains(actual: Any, expected: Any) -> bool:
    """Whether ``actual`` holds ``expected``: dict keys as a subset, lists item by item."""
    if isinstance(expected, dict):
        if not isinstance(actual, dict):
            return not expected
        found = cast("dict[str, Any]", actual)
        return all(
            key in found and _contains(found[key], value)
            for key, value in cast("dict[str, Any]", expected).items()
        )
    if isinstance(expected, list):
        items = cast("list[Any]", expected)
        return (
            isinstance(actual, list)
            and len(cast("list[Any]", actual)) == len(items)
            and all(_contains(a, e) for a, e in zip(cast("list[Any]", actual), items, strict=True))
        )
    return _same_value(actual, expected)


def matches(call: Call, request: Request) -> bool:
    """Whether a recorded call is ``request``: same method and URL, its query and body subsets."""
    method, url, body = sent(call)
    query = dict(parse_qsl(urlsplit(url).query, keep_blank_values=True))
    return (
        method == request["method"]
        and _without_query(url) == request["url"]
        and _contains(query, request.get("query", {}))
        and _contains(body, request.get("body", {}))
    )


def _describe(call: Call) -> str:
    method, url, body = sent(call)
    return f"{method} {url} {json.dumps(body, sort_keys=True)}"


def request_problems(
    expected: Mapping[int, LineExpectation], rows: Mapping[int, Row], calls: list[Call]
) -> list[str]:
    """Each sample line whose requests the script didn't send as expected.

    A distinct ``send`` request must match as many recorded calls as there are lines listing
    it; a call matching a ``never`` request must match some ``send`` request too.
    """
    sends = [(line, request) for line, item in expected.items() for request in item.get("send", [])]
    return _send_problems(sends, rows, calls) + _never_problems(expected, rows, sends, calls)


def _send_problems(
    sends: list[tuple[int, Request]], rows: Mapping[int, Row], calls: list[Call]
) -> list[str]:
    problems: list[str] = []
    seen: list[Request] = []
    for _, request in sends:
        if request in seen:
            continue
        seen.append(request)
        lines = [line for line, other in sends if other == request]
        count = sum(matches(call, request) for call in calls)
        if count != len(lines):
            alike = [
                _describe(call)
                for call in calls
                if call.request.method == request["method"]
                and _without_query(str(call.request.url)) == request["url"]
            ]
            problems.extend(
                f"sample line {line}, {rows[line].call}: expected {len(lines)} request(s) "
                f"{json.dumps(request, sort_keys=True)}, matched {count}; "
                f"sent to that method and URL: {alike}"
                for line in lines
            )
    return problems


def _never_problems(
    expected: Mapping[int, LineExpectation],
    rows: Mapping[int, Row],
    sends: list[tuple[int, Request]],
    calls: list[Call],
) -> list[str]:
    problems: list[str] = []
    for line, item in expected.items():
        for request in item.get("never", []):
            refused = [
                _describe(call)
                for call in calls
                if matches(call, request) and not any(matches(call, other) for _, other in sends)
            ]
            if refused:
                problems.append(
                    f"sample line {line}, {rows[line].call}: a caller-decision call was sent: {refused}"
                )
    return problems


# Running the script


def _refusing(name: str) -> Callable[..., NoReturn]:
    def refuse(prompt: object = "", *_: object, **__: object) -> NoReturn:
        pytest.fail(f"the script asked {name}({prompt!r})", pytrace=False)

    return refuse


@contextmanager
def _logging_restored() -> Generator[None, None, None]:
    """Undo what a script configures in ``logging``, so later tests see it as it was."""
    root = logging.getLogger()
    root_state = (root.level, list(root.handlers))
    loggers = {
        name: (logger.level, list(logger.handlers), logger.propagate, logger.disabled)
        for name, logger in logging.Logger.manager.loggerDict.items()
        if isinstance(logger, logging.Logger)
    }
    disabled = logging.root.manager.disable
    try:
        yield
    finally:
        root.setLevel(root_state[0])
        root.handlers[:] = root_state[1]
        for name, logger in logging.Logger.manager.loggerDict.items():
            if isinstance(logger, logging.Logger):
                level, handlers, propagate, was_disabled = loggers.get(
                    name, (logging.NOTSET, [], True, False)
                )
                logger.setLevel(level)
                logger.handlers[:] = handlers
                logger.propagate = propagate
                logger.disabled = was_disabled
        logging.disable(disabled)


def register_replies(http: HttpMock) -> None:
    """Register ``fixtures/replies.json`` on the suite mock, in order."""
    for reply in cast("list[dict[str, Any]]", json.loads(REPLIES.read_text(encoding="utf-8"))):
        answer = {key: reply[key] for key in ("query", "json", "body", "status") if key in reply}
        http.add(reply["method"], reply["url"], **answer)


def run_script(path: Path, http: HttpMock, monkeypatch: pytest.MonkeyPatch) -> None:
    """Run ``path`` as ``__main__`` with prompts refused; fail on an exception it doesn't handle."""
    monkeypatch.setattr("builtins.input", _refusing("input"))
    monkeypatch.setattr("getpass.getpass", _refusing("getpass.getpass"))
    with _logging_restored(), warnings.catch_warnings():
        try:
            runpy.run_path(str(path), run_name="__main__")
        except SystemExit as stop:
            if stop.code not in (0, None):
                pytest.fail(
                    f"the script exited with {stop.code!r}; unmatched: {http.unmatched()}",
                    pytrace=False,
                )
        except Exception as error:
            pytest.fail(
                f"the script raised {type(error).__name__}: {error}; unmatched: {http.unmatched()}",
                pytrace=False,
            )


# The trial


def test_the_sample_calls_and_the_rule_map_rows_are_the_same_lines():
    problems = map_problems(
        SAMPLE.read_text(encoding="utf-8"), rule_map(RECORD.read_text(encoding="utf-8"))
    )

    assert not problems, "\n".join(problems)


def test_the_expectations_are_for_exactly_the_rule_map_rows():
    problems = expectation_problems(expectations(), rule_map(RECORD.read_text(encoding="utf-8")))

    assert not problems, "\n".join(problems)


def test_every_run_prompt_holds_the_sample_unchanged():
    problems = prompt_problems(SAMPLE.read_bytes(), run_prompts())

    assert not problems, "\n".join(problems)


def test_every_run_archive_is_the_one_its_run_section_records():
    problems = record_problems(
        run_fields(RECORD.read_text(encoding="utf-8")), run_prompts(), run_outputs()
    )

    assert not problems, "\n".join(problems)


def test_the_last_run_script_is_the_extraction_of_its_reply():
    runs = archives()
    assert runs, "no run archive under tests/migration/runs/"
    with zipfile.ZipFile(runs[-1]) as archive:
        script = archive.read("__main__.py").decode("utf-8")
        reply = reply_of(archive)

    assert extract_script(reply) == script, (
        f"{runs[-1].name}: __main__.py is not its reply's script"
    )


def test_the_last_run_script_runs_to_its_end_and_sends_what_the_sample_meant(
    http: HttpMock, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
):
    runs = archives()
    assert runs, "no run archive under tests/migration/runs/"
    register_replies(http)
    monkeypatch.chdir(tmp_path)

    run_script(runs[-1], http, monkeypatch)

    problems = request_problems(
        expectations(), rule_map(RECORD.read_text(encoding="utf-8")), http.calls
    )
    assert not problems, "\n".join(problems)


# The checks themselves, on made-up inputs

ORDERS = "https://api.example.test/orders/"
ROWS = {
    3: Row("none", 3, 'rh.order_buy_limit("AB", 1, "2")', caller_decision=False),
    4: Row("none", 4, 'rh.order_buy_limit("CD", 1, 0.333)', caller_decision=True),
}
EXPECTED_ORDERS: dict[int, LineExpectation] = {
    3: {"send": [{"method": "POST", "url": ORDERS, "body": {"symbol": "AB", "price": "2.00"}}]},
    4: {"never": [{"method": "POST", "url": ORDERS, "body": {"symbol": "CD"}}]},
}


def recorded(body: dict[str, Any], url: str = ORDERS) -> Call:
    """A made-up POST the mock recorded, answered 201."""
    return Call(httpx2.Request("POST", url, json=body), httpx2.Response(201))


def test_a_call_sent_as_the_sample_meant_passes():
    calls = [recorded({"symbol": "AB", "price": "2", "side": "buy"})]

    assert request_problems(EXPECTED_ORDERS, ROWS, calls) == []


def test_a_missing_call_fails_naming_its_line_and_call():
    problems = request_problems(EXPECTED_ORDERS, ROWS, [])

    assert len(problems) == 1
    assert problems[0].startswith('sample line 3, rh.order_buy_limit("AB", 1, "2"): expected 1')


def test_a_call_with_another_value_fails_showing_what_was_sent():
    problems = request_problems(
        EXPECTED_ORDERS, ROWS, [recorded({"symbol": "AB", "price": "2.01"})]
    )

    assert len(problems) == 1
    assert problems[0].startswith("sample line 3")
    assert '"price": "2.01"' in problems[0]


def test_a_call_sent_twice_fails():
    call = recorded({"symbol": "AB", "price": "2"})

    problems = request_problems(EXPECTED_ORDERS, ROWS, [call, call])

    assert len(problems) == 1
    assert "matched 2" in problems[0]


def test_a_caller_decision_call_sent_at_any_price_fails_naming_its_line():
    calls = [recorded({"symbol": "AB", "price": "2"}), recorded({"symbol": "CD", "price": "0.33"})]

    problems = request_problems(EXPECTED_ORDERS, ROWS, calls)

    assert problems == [
        'sample line 4, rh.order_buy_limit("CD", 1, 0.333): a caller-decision call was sent: '
        f'[\'POST {ORDERS} {{"price": "0.33", "symbol": "CD"}}\']'
    ]


def test_a_list_in_the_body_matches_item_by_item():
    expected: dict[int, LineExpectation] = {
        3: {"send": [{"method": "POST", "url": ORDERS, "body": {"legs": [{"side": "buy"}]}}]}
    }

    assert request_problems(expected, ROWS, [recorded({"legs": [{"side": "buy", "x": 1}]})]) == []
    assert request_problems(
        expected, ROWS, [recorded({"legs": [{"side": "buy"}, {"side": "sell"}]})]
    )


def test_the_query_is_matched_as_a_subset():
    expected: dict[int, LineExpectation] = {
        3: {"send": [{"method": "GET", "url": ORDERS, "query": {"symbol": "AB"}}]}
    }
    call = Call(httpx2.Request("GET", ORDERS + "?symbol=AB&page=2"), httpx2.Response(200))
    other = Call(httpx2.Request("GET", ORDERS + "?symbol=CD"), httpx2.Response(200))

    assert request_problems(expected, ROWS, [call]) == []
    assert request_problems(expected, ROWS, [other])


SOURCE = 'import robin_stocks.robinhood as rh\nx = 1\nrh.login("u", "p")\nrh.get_quotes("AB"); rh.get_quotes("CD")\n'


def test_the_map_and_the_sample_agree_when_each_call_line_has_its_row():
    rows = {
        3: Row("none", 3, 'rh.login("u", "p")', caller_decision=False),
        4: Row("none", 4, 'rh.get_quotes("AB")', caller_decision=False),
    }

    assert map_problems(SOURCE, rows) == [
        "sample line 4: 2 rh calls on one line: ['rh.get_quotes(\"AB\")', 'rh.get_quotes(\"CD\")']"
    ]


def test_a_call_without_a_row_and_a_row_without_its_call_fail_naming_the_line():
    rows = {
        2: Row("none", 2, 'rh.login("u", "p")', caller_decision=False),
        3: Row("none", 3, 'rh.login("u", "q")', caller_decision=False),
    }

    problems = map_problems(SOURCE, rows)

    assert 'sample line 4: no rule map row for rh.get_quotes("AB")' in problems
    assert 'sample line 2: the map row\'s call rh.login("u", "p") isn\'t on it' in problems
    assert (
        'sample line 3: the map row says rh.login("u", "q"), the sample rh.login("u", "p")'
        in problems
    )


def test_expectations_must_be_send_for_no_rows_and_never_for_yes_rows():
    swapped: dict[int, LineExpectation] = {
        3: EXPECTED_ORDERS[4],
        4: EXPECTED_ORDERS[3],
        9: {"send": []},
    }

    problems = expectation_problems(swapped, ROWS)

    assert problems == [
        "sample line 9: expectations but no map row",
        "sample line 3: expectations ['never'], want ['send']",
        "sample line 4: expectations ['send'], want ['never']",
    ]
    assert expectation_problems(EXPECTED_ORDERS, ROWS) == []


def test_a_prompt_without_the_sample_bytes_fails_naming_its_archive():
    sample = b"rh.login()\n"
    prompts = {
        "run-1.zip": b"x\n<script>\nrh.login()\n</script>\n",
        "run-2.zip": b"<script>\nrh.login( )\n</script>\n",
    }

    assert prompt_problems(sample, prompts) == ["run-2.zip: prompt.txt lacks the sample's bytes"]


PROMPT = b"x\n<guide>\n# Guide\n</guide>\n"
OUTPUT = b'{"type": "result"}\n'
RUN_SECTIONS = (
    "## Run 1\n\n- Guide blob: `8c0d02fadc02df29eefff5ad660a022b4a8e5efd`\n"
    "- Prompt SHA-256: `1c106f9620a0e2554ff885ffd9a14a9a2dfb4e88a44f2ae254614970ed7a2918`\n"
    "- Output SHA-256: `d10bb4af73b17587a995e6edd2e640d71fcfd239dff0820983ea1bb59dbfbb7e`\n"
    "- Outcome: passed: one turn\n\n## Run 2\n"
)


def test_an_archive_matching_its_run_section_passes_and_a_section_without_one_fails():
    problems = record_problems(
        run_fields(RUN_SECTIONS), {"run-1.zip": PROMPT}, {"run-1.zip": OUTPUT}
    )

    assert problems == ["run-2.zip: a run section with no archive"]


def test_an_edited_guide_fails_on_the_prompt_sha_and_the_guide_blob():
    fields = {"run-1.zip": run_fields(RUN_SECTIONS)["run-1.zip"]}

    problems = record_problems(
        fields, {"run-1.zip": PROMPT.replace(b"Guide", b"Guide!")}, {"run-1.zip": OUTPUT}
    )

    assert [problem.split(" recorded as ")[0] for problem in problems] == [
        "run-1.zip: Prompt SHA-256",
        "run-1.zip: Guide blob",
    ]


def test_an_edited_output_fails_on_the_output_sha():
    fields = {"run-1.zip": run_fields(RUN_SECTIONS)["run-1.zip"]}

    problems = record_problems(fields, {"run-1.zip": PROMPT}, {"run-1.zip": OUTPUT + b"\n"})

    assert [problem.split(" recorded as ")[0] for problem in problems] == [
        "run-1.zip: Output SHA-256"
    ]


def test_the_script_is_the_last_python_block_with_its_line_endings():
    reply = "Here:\n```python\nold()\n```\nthen\n````py  \r\nnew()\r\n```\nstill()\n````\n```text\nnot()\n```\n"

    assert extract_script(reply) == "new()\r\n```\nstill()\n"


def test_a_reply_without_a_closed_python_block_has_no_script():
    assert extract_script("```python3\nx()\n```\n```pythonic\ny()\n```\n```python\nz()\n") is None
