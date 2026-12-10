"""The final-gate tool's command and entry, offline: its options, its login stop, its entry.

``launch`` runs on clients whose every request the suite mock answers, at a session location
under ``tmp_path``; ``main`` is never called. The entry module is checked by import and by
its syntax tree, so no collected item can start the tool.
"""

import ast
import importlib
import io
import re
import sys
from collections.abc import Iterator, Sequence
from pathlib import Path
from typing import Any, TypeGuard, cast

import httpx2
import pytest

from greenrobin_stocks import Client, FullLoginRequiredError
from tests.conftest import HttpMock
from tests.harness import FakeClock, build_client
from tests.integration.final_gate import command
from tests.integration.final_gate.command import launch, parse_arguments
from tests.integration.final_gate.gate import Gate, GatedTransport
from tests.integration.final_gate.products import ProductStep
from tests.integration.final_gate.run import FAILED_EXIT, Ended, RunArguments
from tests.integration.final_gate.selection import read_selection
from tests.integration.final_gate.steps import GateSection
from tests.integration.final_gate_offline import (
    FinalGateFactory,
    FinalGateScenarioFactory,
    non_gets,
)
from tests.integration.live_login import SETUP_MESSAGE

pytestmark = pytest.mark.unit

ENTRY = "tests.integration.final_gate.__main__"
ENTRY_FILE = Path(command.__file__).with_name("__main__.py")
START_COMMAND = "python -m tests.integration.final_gate"
RUN_SHEET = "tests/integration/final_gate_run_sheet.md"

EVERY_OPTION = (
    "--stock",
    "PENYX",
    "--fractional-stock",
    "FRACX",
    "--option-id",
    "opt-1",
    "--xsp-option-id",
    "xsp-1",
    "--xsp-spread-option-id",
    "xsp-2",
    "--crypto-pair",
    "QDOGX",
    "--account",
    "5QR00001",
    "--only",
    "crypto",
    "--product-contract",
    "futures=fut-1",
)


def defined_options(capsys: pytest.CaptureFixture[str]) -> set[str]:
    """Every option ``parse_arguments`` defines, read from its help, ``--help`` apart."""
    with pytest.raises(SystemExit):
        parse_arguments(["--help"])
    return set(re.findall(r"--[a-z][a-z-]*", capsys.readouterr().out)) - {"--help"}


def as_argv(arguments: RunArguments) -> list[str]:
    """The command options that name ``arguments``' instruments and account."""
    named = {
        "--stock": arguments.stock,
        "--fractional-stock": arguments.fractional_stock,
        "--option-id": arguments.option_id,
        "--xsp-option-id": arguments.xsp_option_id,
        "--xsp-spread-option-id": arguments.xsp_spread_option_id,
        "--crypto-pair": arguments.crypto_pair,
        "--account": arguments.account_number,
    }
    return [part for option, value in named.items() if value for part in (option, value)]


def no_login(client: Client) -> None:
    pass


def no_git(arguments: Sequence[str]) -> str | None:
    """A git that always fails, so the run selects every section and records nothing."""
    return None


def refusing_step() -> ProductStep:
    """A product step whose every callable fails: no test here reaches the product step."""

    def fails(*_args: object) -> Any:
        msg = "the product step was reached"
        raise AssertionError(msg)

    return ProductStep(
        product="test product",
        account=fails,
        quote=fails,
        smallest_quantity=fails,
        most_cost=fails,
        place_buy_limit=fails,
        order_state=fails,
        cancel=fails,
    )


@pytest.fixture
def logged_out(http: HttpMock, tmp_path: Path) -> Iterator[tuple[Client, Gate, io.StringIO]]:
    """A logged-out client storing under ``tmp_path``, with no session file, behind a gate.

    The third item is the gate's output.
    """
    stdout = io.StringIO()
    gate = Gate(io.StringIO(), stdout)
    http_client = httpx2.Client(
        transport=GatedTransport(gate, httpx2.MockTransport(http.handle)),
        follow_redirects=True,
        timeout=None,
    )
    client = Client(session_path=tmp_path / "tokens", http_client=http_client)
    try:
        yield client, gate, stdout
    finally:
        client.close()
        http_client.close()


def test_every_option_maps_into_the_run_arguments() -> None:
    assert parse_arguments(EVERY_OPTION) == RunArguments(
        stock="PENYX",
        fractional_stock="FRACX",
        option_id="opt-1",
        xsp_option_id="xsp-1",
        xsp_spread_option_id="xsp-2",
        account_number="5QR00001",
        product_contracts={"futures": "fut-1"},
        crypto_pair="QDOGX",
        only=frozenset({GateSection.CRYPTO}),
    )


def test_with_no_option_every_role_is_left_for_the_run_to_name() -> None:
    assert parse_arguments([]) == RunArguments()


def test_the_product_contract_option_is_repeated_per_product() -> None:
    arguments = parse_arguments(
        ["--product-contract", "futures=fut-1", "--product-contract", "events=evt=2"]
    )

    assert arguments.product_contracts == {"futures": "fut-1", "events": "evt=2"}


MALFORMED = "argument --product-contract: expected PRODUCT=ID"
TWICE = "a product's contract is named more than once"


@pytest.mark.parametrize(
    ("values", "error"),
    [
        pytest.param(["futures"], MALFORMED, id="no-separator"),
        pytest.param(["=fut-1"], MALFORMED, id="no-product"),
        pytest.param(["futures="], MALFORMED, id="no-contract"),
        pytest.param(["futures=fut-1", "futures=fut-2"], TWICE, id="named-twice"),
    ],
)
def test_a_malformed_product_contract_is_refused(
    values: Sequence[str], error: str, capsys: pytest.CaptureFixture[str]
) -> None:
    argv = [part for value in values for part in ("--product-contract", value)]

    with pytest.raises(SystemExit) as exit_:
        parse_arguments(argv)

    assert exit_.value.code == 2
    assert capsys.readouterr().err.splitlines()[-1].endswith(f"error: {error}")


def test_every_option_the_command_defines_is_mapped(capsys: pytest.CaptureFixture[str]) -> None:
    named = {part for part in EVERY_OPTION if part.startswith("--")}

    assert named <= defined_options(capsys)


def test_with_no_session_file_launch_stops_with_the_setup_message_and_sends_nothing(
    logged_out: tuple[Client, Gate, io.StringIO], http: HttpMock, monkeypatch: pytest.MonkeyPatch
) -> None:
    client, gate, stdout = logged_out
    monkeypatch.setattr(command, "run_ended", run_not_reached)

    code = launch(
        list(EVERY_OPTION),
        client=client,
        gate=gate,
        clock=FakeClock(),
        git=no_git,
    )

    assert stdout.getvalue().splitlines() == [SETUP_MESSAGE]
    assert code == FAILED_EXIT
    assert http.calls == []


def test_a_full_login_required_stops_with_the_setup_message_and_sends_nothing(
    final_gate_setup: FinalGateFactory, http: HttpMock, monkeypatch: pytest.MonkeyPatch
) -> None:
    setup = final_gate_setup()
    monkeypatch.setattr(command, "run_ended", run_not_reached)

    def full_login_required(client: Client) -> None:
        raise FullLoginRequiredError

    code = launch(
        list(EVERY_OPTION),
        client=setup.client,
        gate=setup.gate,
        clock=setup.clock,
        login=full_login_required,
        git=no_git,
    )

    assert setup.stdout.getvalue().splitlines() == [SETUP_MESSAGE]
    assert code == FAILED_EXIT
    assert http.calls == []


def test_a_logged_in_launch_reaches_run_with_the_collected_product_steps(
    final_gate_setup: FinalGateFactory, http: HttpMock, monkeypatch: pytest.MonkeyPatch
) -> None:
    setup = final_gate_setup()
    collected = (refusing_step(),)
    monkeypatch.setattr(command, "collect_product_steps", lambda: collected)
    seen: list[tuple[RunArguments, Sequence[ProductStep]]] = []
    real_run = command.run_ended

    def spy(arguments: RunArguments, **collaborators: Any) -> Ended:
        seen.append((arguments, collaborators["product_steps"]))
        return real_run(arguments, **collaborators)

    monkeypatch.setattr(command, "run_ended", spy)
    http.get("https://api.robinhood.com/accounts/", json={"results": [], "next": None})
    logins: list[Client] = []

    code = launch(
        ["--stock", "PENYX"],
        client=setup.client,
        gate=setup.gate,
        clock=setup.clock,
        login=logins.append,
        git=no_git,
    )

    assert logins == [setup.client]
    selection = read_selection(frozenset(), no_git)
    assert seen == [(RunArguments(stock="PENYX", selection=selection), collected)]
    assert seen[0][1] is collected
    lines = setup.stdout.getvalue().splitlines()
    assert lines == ["stopped at account reads: no single default account"]
    assert code == FAILED_EXIT
    assert non_gets(http) == []


def test_a_run_reached_under_pytests_capture_stops_at_its_confirmation_screen(
    final_gate_scenario: FinalGateScenarioFactory, http: HttpMock
) -> None:
    if sys.stdin.isatty():
        pytest.skip("pytest runs without capture, so its input is the terminal")
    scenario = final_gate_scenario()
    stdout = io.StringIO()
    gate = Gate(sys.stdin, stdout)
    clock = FakeClock()
    client = build_client(Client, handler=gate.guard(http.handle), clock=clock)

    try:
        code = launch(
            as_argv(scenario.arguments),
            client=client,
            gate=gate,
            clock=clock,
            login=no_login,
            git=no_git,
        )
    finally:
        cast("httpx2.Client", client._state.http).close()

    assert "stopped at confirmation: input is not a terminal" in stdout.getvalue().splitlines()
    assert non_gets(http) == []
    assert code == FAILED_EXIT


def test_importing_the_entry_starts_nothing(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    launched: list[Sequence[str]] = []

    def recorded(argv: Sequence[str], **collaborators: object) -> int:
        launched.append(argv)
        return 0

    monkeypatch.setattr(command, "launch", recorded)
    monkeypatch.delitem(sys.modules, ENTRY, raising=False)

    entry = importlib.import_module(ENTRY)

    assert launched == []
    assert capsys.readouterr().out == ""
    assert callable(entry.main)


def test_the_entrys_only_top_level_call_is_main_under_the_main_guard() -> None:
    tree = ast.parse(ENTRY_FILE.read_text(encoding="utf-8"))
    guards = [statement for statement in tree.body if is_main_guard(statement)]
    others = [statement for statement in tree.body if statement not in guards]

    assert len(guards) == 1
    assert calls_in(others) == []
    assert [ast.unparse(call.func) for call in calls_in(guards[0].body)] == ["SystemExit", "main"]


def test_the_entry_docstring_says_what_the_tool_does_and_how_to_start_it(
    capsys: pytest.CaptureFixture[str],
) -> None:
    docstring = ast.get_docstring(ast.parse(ENTRY_FILE.read_text(encoding="utf-8"))) or ""
    words = " ".join(docstring.split())

    assert "places real orders" in words
    assert "only with the owner present" in words
    assert START_COMMAND in words
    missing = {option for option in defined_options(capsys) if option not in words}
    assert missing == set()
    assert RUN_SHEET in words
    assert "lists the tool's steps" in words


def is_main_guard(statement: ast.stmt) -> TypeGuard[ast.If]:
    return isinstance(statement, ast.If) and ast.unparse(statement.test) == (
        "__name__ == '__main__'"
    )


def calls_in(statements: Sequence[ast.stmt]) -> list[ast.Call]:
    """Every call in ``statements`` that runs when they run, function bodies left out."""
    found: list[ast.Call] = []
    pending: list[ast.AST] = list(statements)
    while pending:
        node = pending.pop()
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
            pending += [*node.decorator_list, node.args]
            pending += [node.returns] if node.returns else []
            continue
        if isinstance(node, ast.Call):
            found.append(node)
        pending += ast.iter_child_nodes(node)
    return sorted(found, key=lambda call: (call.lineno, call.col_offset))


def run_not_reached(*args: object, **kwargs: object) -> Ended:
    msg = "run was reached"
    raise AssertionError(msg)
