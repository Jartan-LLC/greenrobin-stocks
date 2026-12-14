"""The final-gate tool's section selection: the path table, the git base and the passing tag.

The table's tests are pure. The git tests build a throwaway repository under ``tmp_path``
and read it through a runner bound to it, as ``run_git`` reads the checkout. The command's
tests run ``launch`` on ``final_gate_scenario`` with a scripted git.
"""

import os
import subprocess
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import pytest

import greenrobin_stocks
from tests.conftest import HttpMock
from tests.integration.final_gate.command import launch
from tests.integration.final_gate.gate import APPROVAL_WORD
from tests.integration.final_gate.run import FAILED_EXIT
from tests.integration.final_gate.selection import (
    ORDER_SECTIONS,
    PASSED_TAG,
    Git,
    Selection,
    choose,
    read_selection,
    record_pass,
    sections_of,
)
from tests.integration.final_gate.steps import INDEX_OPTION_STEPS, STEPS, GateSection
from tests.integration.final_gate_offline import (
    FinalGateFactory,
    FinalGateRun,
    FinalGateScenario,
    FinalGateScenarioFactory,
    FinalGateSetup,
    refusal,
    with_gate,
)

pytestmark = pytest.mark.unit

STOCK = GateSection.STOCK_ORDERS
OPTION = GateSection.OPTION_ORDERS
TRANSFERS = GateSection.TRANSFERS
API = GateSection.CRYPTO_TRADING_API
SRC = "src/greenrobin_stocks"
DEPENDENCIES = '[project]\nname = "x"\ndependencies = ["httpx2>=1"]\n'
APPROVE_ALL = f"{APPROVAL_WORD}\n" * 30
NO_SECTION: frozenset[GateSection] = frozenset()


def test_every_entry_of_the_package_is_in_the_table() -> None:
    package = Path(greenrobin_stocks.__file__).parent
    entries = [entry for entry in package.iterdir() if entry.name != "__pycache__"]

    missing = [
        entry.name
        for entry in entries
        if sections_of(f"{SRC}/{entry.name}{'/' if entry.is_dir() else ''}") is None
    ]
    assert missing == []


@pytest.mark.parametrize(
    ("path", "sections"),
    [
        pytest.param(f"{SRC}/_stock_orders/_placement/limits.py", {STOCK}, id="stock-orders"),
        pytest.param(f"{SRC}/_stock_orders/__init__.py", {STOCK}, id="a-subpackage-init"),
        pytest.param(f"{SRC}/_option_orders/x.py", {OPTION}, id="option-orders"),
        pytest.param(f"{SRC}/_market_data/x.py", {STOCK, OPTION, API}, id="market-data"),
        pytest.param(f"{SRC}/_banking/x.py", {TRANSFERS}, id="banking"),
        pytest.param(f"{SRC}/_crypto/x.py", {GateSection.CRYPTO, API}, id="crypto"),
        pytest.param(f"{SRC}/_crypto_trading_api/x.py", {API}, id="crypto-trading-api"),
        pytest.param(f"{SRC}/_futures/x.py", {GateSection.PRODUCTS}, id="futures"),
        pytest.param(f"{SRC}/_sessions/x.py", ORDER_SECTIONS, id="login"),
        pytest.param(f"{SRC}/_request/x.py", ORDER_SECTIONS, id="request-path"),
        pytest.param(f"{SRC}/_accounts/x.py", ORDER_SECTIONS, id="accounts"),
        pytest.param(f"{SRC}/_models/x.py", ORDER_SECTIONS, id="models"),
        pytest.param(f"{SRC}/_brand_new/x.py", ORDER_SECTIONS, id="unknown-source"),
        pytest.param(f"{SRC}/__init__.py", NO_SECTION, id="the-version"),
        pytest.param(f"{SRC}/_documents/x.py", NO_SECTION, id="no-order-area"),
        pytest.param(
            f"{SRC}/_documents/_watchlists/x.py", {GateSection.WATCHLISTS}, id="watchlists"
        ),
        pytest.param("tests/integration/final_gate/run.py", ORDER_SECTIONS, id="the-gate"),
        pytest.param("tests/integration/conftest.py", ORDER_SECTIONS, id="the-gate-conftest"),
        pytest.param(
            "tests/integration/cases/crypto_trading_api.py",
            {API},
            id="the-cases-the-api-section-loads-keys-with",
        ),
        pytest.param("tests/integration/gate_products/x.py", {GateSection.PRODUCTS}, id="products"),
        pytest.param("docs/index.md", NO_SECTION, id="docs"),
        pytest.param("uv.lock", NO_SECTION, id="lock"),
    ],
)
def test_each_path_reaches_its_sections(path: str, sections: set[GateSection]) -> None:
    assert set(choose([path], dependencies_changed=False)) == sections


@pytest.mark.parametrize(
    "path",
    [f"{SRC}/_sessions/renewal.py", f"{SRC}/_request/x.py", f"{SRC}/_core/x.py"],
)
def test_the_login_and_request_path_reach_the_refresh_check(path: str) -> None:
    assert GateSection.SESSION in choose([path], dependencies_changed=False)


@pytest.mark.parametrize("path", [f"{SRC}/_stock_orders/x.py", f"{SRC}/_documents/x.py"])
def test_an_order_or_documents_path_leaves_the_refresh_check_out(path: str) -> None:
    assert GateSection.SESSION not in choose([path], dependencies_changed=False)


@pytest.mark.parametrize("path", ["pyproject.toml", "uv.lock"])
@pytest.mark.parametrize(("changed", "sections"), [(True, ORDER_SECTIONS), (False, NO_SECTION)])
def test_pyproject_and_the_lock_reach_every_section_only_with_the_dependencies_changed(
    path: str, changed: bool, sections: set[GateSection]
) -> None:
    assert set(choose([path], dependencies_changed=changed)) == sections


def test_each_section_lists_the_paths_that_reach_it_in_order() -> None:
    paths = [f"{SRC}/_banking/b.py", f"{SRC}/_stock_orders/s.py", f"{SRC}/_banking/a.py"]

    assert choose(paths, dependencies_changed=False) == {
        TRANSFERS: [paths[0], paths[2]],
        STOCK: [paths[1]],
    }


class Repository:
    """A throwaway git repository and a runner bound to it."""

    def __init__(self, root: Path) -> None:
        self.root = root
        self.git("init", "--quiet")

    def git(self, *arguments: str) -> str:
        done = subprocess.run(  # noqa: S603 -- git with the test's fixed arguments
            [  # noqa: S607 -- the machine's git
                "git",
                "-c",
                "user.name=gate",
                "-c",
                "user.email=gate@example.invalid",
                "-c",
                "commit.gpgsign=false",
                "-c",
                "tag.gpgsign=false",
                *arguments,
            ],
            cwd=self.root,
            # GIT_DIR, GIT_WORK_TREE and GIT_INDEX_FILE, which git hooks and `git rebase --exec`
            # set, would send every call to that repository instead of cwd's. The machine's
            # global and system config could add hooks or signing to each commit.
            env={
                **environ_without_git(),
                "GIT_CONFIG_GLOBAL": os.devnull,
                "GIT_CONFIG_NOSYSTEM": "1",
            },
            capture_output=True,
            text=True,
            check=True,
        )
        return done.stdout

    def runner(self) -> Git:
        def run(arguments: Sequence[str]) -> str | None:
            try:
                return self.git(*arguments)
            except subprocess.CalledProcessError:
                return None

        return run

    def write(self, path: str, text: str = "x = 1\n") -> None:
        target = self.root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text)

    def commit(self, *paths: str, text: str = "x = 1\n") -> str:
        for path in paths:
            self.write(path, text)
        self.git("add", "--all")
        self.git("commit", "--quiet", "--allow-empty", "--message", "change")
        return self.git("rev-parse", "HEAD").strip()


def environ_without_git() -> dict[str, str]:
    """The environment with none of the caller's ``GIT_*`` variables."""
    return {name: value for name, value in os.environ.items() if not name.startswith("GIT_")}


@pytest.fixture
def repository(tmp_path: Path) -> Repository:
    found = Repository(tmp_path)
    found.commit(f"{SRC}/_banking/a.py", "pyproject.toml")
    return found


def refs_and_config(root: Path) -> tuple[str, str]:
    """A repository's refs and its config, read with no ``GIT_*`` variable of the caller's."""
    env = environ_without_git()
    refs = subprocess.run(  # noqa: S603 -- git with the test's fixed arguments
        ["git", "-C", str(root), "for-each-ref"],  # noqa: S607 -- the machine's git
        env=env,
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    return refs, (root / ".git" / "config").read_text(encoding="utf-8")


def test_the_helpers_git_works_in_its_own_repository_whatever_git_dir_names(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # GIVEN a decoy repository with one commit, and the variables git hooks and
    # `git rebase --exec` set pointing at it
    (tmp_path / "decoy").mkdir()
    (tmp_path / "own").mkdir()
    decoy = Repository(tmp_path / "decoy")
    decoy.commit("decoy.txt")
    before = refs_and_config(decoy.root)
    monkeypatch.setenv("GIT_DIR", str(decoy.root / ".git"))
    monkeypatch.setenv("GIT_WORK_TREE", str(decoy.root))
    monkeypatch.setenv("GIT_INDEX_FILE", str(decoy.root / ".git" / "index"))

    # WHEN a repository of the test's own is made, committed to and tagged
    own = Repository(tmp_path / "own")
    head = own.commit(f"{SRC}/_banking/a.py")
    own.git("tag", PASSED_TAG)

    # THEN the decoy gained no commit, tag or config change, and the test's own did
    assert refs_and_config(decoy.root) == before
    refs, _ = refs_and_config(own.root)
    assert f"{head} commit\trefs/heads/" in refs
    assert f"{head} commit\trefs/tags/{PASSED_TAG}" in refs


def test_the_base_is_the_passing_tag(repository: Repository) -> None:
    passed = repository.commit(f"{SRC}/_banking/b.py")
    repository.git("tag", PASSED_TAG, passed)
    head = repository.commit(f"{SRC}/_stock_orders/s.py")

    selection = read_selection((), repository.runner())

    assert selection.base == f"tag {PASSED_TAG} ({passed[:12]})"
    assert selection.chosen == {STOCK: f"{SRC}/_stock_orders/s.py"}
    assert selection.head == head
    assert selection.sections == {STOCK, GateSection.READS}


def test_without_the_passing_tag_the_base_is_the_newest_release_tag(repository: Repository) -> None:
    repository.git("tag", "v1.0.0")
    repository.commit(f"{SRC}/_crypto/c.py")

    selection = read_selection((), repository.runner())

    assert selection.base == "release tag v1.0.0"
    assert set(selection.chosen) == {GateSection.CRYPTO, API}


def test_without_either_tag_every_section_runs(repository: Repository) -> None:
    selection = read_selection((), repository.runner())

    assert set(selection.chosen) == ORDER_SECTIONS
    assert selection.base == "no gate pass or release tag"


def test_a_moved_file_reaches_the_sections_of_both_paths(repository: Repository) -> None:
    repository.git("tag", PASSED_TAG)
    (repository.root / SRC / "_stock_orders").mkdir()
    repository.git("mv", f"{SRC}/_banking/a.py", f"{SRC}/_stock_orders/a.py")
    repository.commit()

    assert set(read_selection((), repository.runner()).chosen) == {STOCK, TRANSFERS}


def test_an_untracked_source_file_is_a_change(repository: Repository) -> None:
    repository.git("tag", PASSED_TAG)
    repository.write(f"{SRC}/_option_orders/new.py")
    repository.write("notes/new.md")

    assert read_selection((), repository.runner()).chosen == {
        OPTION: f"{SRC}/_option_orders/new.py"
    }


@pytest.mark.parametrize("staged", [False, True], ids=["unstaged", "staged"])
def test_an_uncommitted_edit_to_a_tracked_source_file_is_a_change(
    repository: Repository, staged: bool
) -> None:
    repository.git("tag", PASSED_TAG)
    repository.write(f"{SRC}/_banking/a.py", "x = 2\n")
    if staged:
        repository.git("add", f"{SRC}/_banking/a.py")

    assert read_selection((), repository.runner()).chosen == {TRANSFERS: f"{SRC}/_banking/a.py"}


@pytest.mark.parametrize(
    ("before", "after", "sections"),
    [
        pytest.param(
            DEPENDENCIES, DEPENDENCIES + "readme = 'R.md'\n", NO_SECTION, id="another-field"
        ),
        pytest.param(DEPENDENCIES, DEPENDENCIES.replace(">=1", ">=2"), ORDER_SECTIONS, id="deps"),
    ],
)
def test_pyproject_reaches_every_section_only_when_its_dependencies_changed(
    repository: Repository, before: str, after: str, sections: set[GateSection]
) -> None:
    repository.commit("pyproject.toml", text=before)
    repository.git("tag", PASSED_TAG)
    repository.commit("pyproject.toml", text=after)

    assert set(read_selection((), repository.runner()).chosen) == sections


def lock(*, httpx2: str = "2.16.2", h11: str = "0.16.0", ruff: str = "0.15.0") -> str:
    """A ``uv.lock`` whose package needs httpx2, which needs h11, and whose dev group has ruff."""
    return f"""version = 1

[[package]]
name = "greenrobin-stocks"
source = {{ editable = "." }}
dependencies = [{{ name = "httpx2", extra = ["ws"] }}]

[package.dev-dependencies]
dev = [{{ name = "ruff" }}]

[[package]]
name = "httpx2"
version = "{httpx2}"
dependencies = [{{ name = "idna" }}]

[package.optional-dependencies]
ws = [{{ name = "h11" }}]

[[package]]
name = "idna"
version = "3.10"

[[package]]
name = "h11"
version = "{h11}"

[[package]]
name = "ruff"
version = "{ruff}"
"""


@pytest.mark.parametrize(
    ("after", "sections"),
    [
        pytest.param(lock(httpx2="2.17.0"), ORDER_SECTIONS, id="a-dependency"),
        pytest.param(lock(h11="0.16.1"), ORDER_SECTIONS, id="a-dependency-of-an-extra"),
        pytest.param(lock(ruff="0.15.1"), NO_SECTION, id="a-dev-tool"),
        pytest.param("not toml [", ORDER_SECTIONS, id="unreadable"),
    ],
)
def test_the_lock_reaches_every_section_only_when_a_runtime_version_changed(
    repository: Repository, after: str, sections: set[GateSection]
) -> None:
    repository.commit("uv.lock", text=lock())
    repository.git("tag", PASSED_TAG)
    repository.commit("uv.lock", text=after)

    assert set(read_selection((), repository.runner()).chosen) == sections


def test_only_replaces_the_choice_and_names_what_it_left_out(repository: Repository) -> None:
    repository.git("tag", PASSED_TAG)
    repository.commit(f"{SRC}/_stock_orders/s.py", f"{SRC}/_banking/b.py")

    selection = read_selection({GateSection.CRYPTO, GateSection.READS}, repository.runner())

    assert selection.chosen == {GateSection.CRYPTO: "--only"}
    assert selection.left_out == {STOCK, TRANSFERS}
    assert record_pass(selection, repository.runner()).startswith(f"{PASSED_TAG} not moved")


def test_a_pass_moves_the_tag_to_the_commit_the_run_started_on(repository: Repository) -> None:
    repository.git("tag", PASSED_TAG)
    repository.commit(f"{SRC}/_stock_orders/s.py")
    selection = read_selection((), repository.runner())
    repository.commit(f"{SRC}/_banking/later.py")

    line = record_pass(selection, repository.runner())

    assert selection.head is not None
    assert line == f"{PASSED_TAG} moved to {selection.head[:12]}"
    assert repository.git("rev-parse", f"{PASSED_TAG}^{{commit}}").strip() == selection.head


@pytest.mark.parametrize("staged", [False, True], ids=["unstaged", "staged"])
def test_a_pass_with_uncommitted_edits_leaves_the_tag_where_it_is(
    repository: Repository, staged: bool
) -> None:
    passed = repository.commit()
    repository.git("tag", PASSED_TAG, passed)
    repository.commit(f"{SRC}/_stock_orders/s.py")
    repository.write(f"{SRC}/_banking/a.py", "x = 2\n")
    if staged:
        repository.git("add", f"{SRC}/_banking/a.py")
    selection = read_selection((), repository.runner())

    line = record_pass(selection, repository.runner())

    assert line == f"{PASSED_TAG} not moved: uncommitted edits"
    assert repository.git("rev-parse", f"{PASSED_TAG}^{{commit}}").strip() == passed


def test_a_pass_with_a_step_not_run_leaves_the_tag_where_it_is(repository: Repository) -> None:
    passed = repository.commit()
    repository.git("tag", PASSED_TAG, passed)
    repository.commit(f"{SRC}/_stock_orders/s.py")
    selection = read_selection((), repository.runner())

    line = record_pass(selection, repository.runner(), not_run=("penny round trip", "limit sell"))

    assert line == f"{PASSED_TAG} not moved: not run: penny round trip, limit sell"
    assert repository.git("rev-parse", f"{PASSED_TAG}^{{commit}}").strip() == passed


def test_an_untracked_file_doesnt_keep_a_pass_from_moving_the_tag(repository: Repository) -> None:
    repository.git("tag", PASSED_TAG)
    repository.write(f"{SRC}/_banking/new.py")
    selection = read_selection((), repository.runner())

    assert record_pass(selection, repository.runner()).startswith(f"{PASSED_TAG} moved to")


def test_without_git_every_section_runs_and_no_pass_is_recorded() -> None:
    def no_git(arguments: Sequence[str]) -> str | None:
        return None

    selection = read_selection((), no_git)

    assert set(selection.chosen) == ORDER_SECTIONS
    assert record_pass(selection, no_git) == f"{PASSED_TAG} not moved: git was not read"


class ScriptedGit:
    """A git whose changes since the passing tag are one file, ``changed``; it records calls."""

    HEAD = "c0ffee" * 6 + "abcd"

    def __init__(self, changed: str = f"{SRC}/_stock_orders/s.py") -> None:
        self.changed = changed
        self.calls: list[tuple[str, ...]] = []

    def __call__(self, arguments: Sequence[str]) -> str | None:
        self.calls.append(tuple(arguments))
        match arguments[0]:
            case "rev-parse":
                return f"{self.HEAD}\n"
            case "diff":
                return f"{self.changed}\n"
            case "ls-files" | "status" | "tag":
                return ""
            case _:
                return None


def launch_on_the_change(
    setup: FinalGateSetup, scenario: FinalGateScenario, git: ScriptedGit
) -> FinalGateRun:
    """Launch the tool on ``scenario``, with the change ``git`` reads."""
    code = launch(
        [
            "--stock",
            "PENYX",
            "--fractional-stock",
            "FRACX",
            "--option-id",
            scenario.arguments.option_id or "",
            "--xsp-option-id",
            scenario.arguments.xsp_option_id or "",
            "--xsp-spread-option-id",
            scenario.arguments.xsp_spread_option_id or "",
        ],
        client=setup.client,
        gate=setup.gate,
        clock=setup.clock,
        login=lambda client: None,
        git=git,
    )
    return FinalGateRun(setup, code)


@pytest.mark.parametrize(("typed", "moved"), [(APPROVE_ALL, True), ("", False)])
def test_launch_moves_the_tag_only_after_a_run_that_exits_zero(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
    typed: str,
    moved: bool,
) -> None:
    scenario = final_gate_scenario()
    setup = final_gate_setup(typed, confirm=APPROVAL_WORD if moved else "no")
    git = ScriptedGit()

    ran = launch_on_the_change(setup, scenario, git)

    assert "section stock-orders: src/greenrobin_stocks/_stock_orders/s.py" in ran.confirmation
    assert "section reads: always" in ran.confirmation
    assert ran.outcome("limit buy") == ("rested, cancel confirmed" if moved else None)
    assert ran.outcome("equity option limit buy") is None
    tagged = ("tag", "--force", PASSED_TAG, ScriptedGit.HEAD) in git.calls
    assert tagged is moved
    if moved:
        assert ran.code == 0
        assert ran.outside[-1] == f"{PASSED_TAG} moved to {ScriptedGit.HEAD[:12]}"
    else:
        assert ran.code == FAILED_EXIT


ROUND_TRIPS = ("penny round trip", "fractional round trip")


@pytest.mark.parametrize(
    ("overrides", "typed", "not_run"),
    [
        pytest.param(
            {"regular": (-7200, -3600), "extended": (-9000, -3600)},
            APPROVE_ALL,
            ("extended-hours limit buy", *ROUND_TRIPS),
            id="after-hours",
        ),
        pytest.param(
            {"accounts": with_gate(day_trades=(2, 1))}, APPROVE_ALL, ROUND_TRIPS, id="held"
        ),
        pytest.param({}, f"no\n{APPROVE_ALL}", ("limit buy",), id="declined"),
        pytest.param(
            {"positions": []},
            APPROVE_ALL,
            ("limit sell", "stop-loss sell", "trailing-stop sell", "tax-lot limit sell"),
            id="no-held-position",
        ),
    ],
)
def test_a_pass_whose_chosen_section_left_a_step_unrun_keeps_the_tag(  # noqa: PLR0913, PLR0917 -- pytest fixtures and parameters
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
    overrides: dict[str, Any],
    typed: str,
    not_run: tuple[str, ...],
) -> None:
    scenario = final_gate_scenario(**overrides)
    git = ScriptedGit()

    ran = launch_on_the_change(final_gate_setup(typed, confirm=APPROVAL_WORD), scenario, git)

    assert ran.code == 0
    assert ran.outcome("limit buy with trailing zeros") == "rested, cancel confirmed"
    assert not any(call[0] == "tag" for call in git.calls)
    assert ran.outside[-1] == f"{PASSED_TAG} not moved: not run: {', '.join(not_run)}"


def test_a_pass_after_the_xsp_buy_limits_rejection_keeps_the_tag(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
) -> None:
    scenario = final_gate_scenario(answers={"XSP buy limit": refusal("price", 403)})
    git = ScriptedGit(f"{SRC}/_option_orders/o.py")

    ran = launch_on_the_change(final_gate_setup(APPROVE_ALL, confirm=APPROVAL_WORD), scenario, git)

    assert ran.code == 0
    assert ran.outcome("XSP buy limit") == "rejected, RequestRefusedError, status 403"
    assert not any(call[0] == "tag" for call in git.calls)
    # The rejection ends the section, so the XSP steps after it never ran.
    later_xsp_steps = [step.name for step in STEPS if step in INDEX_OPTION_STEPS][1:]
    assert ran.outside[-1] == f"{PASSED_TAG} not moved: not run: {', '.join(later_xsp_steps)}"


def test_a_selection_with_no_order_section_runs_the_reads_alone() -> None:
    assert Selection("x", {}).sections == {GateSection.READS}
