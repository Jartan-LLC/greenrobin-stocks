"""The final gate's watchlist writes, offline: create, a duplicate, rename and delete.

Each run chooses the watchlist section alone, on ``final_gate_scenario``'s account reads, and
answers the watchlist requests from ``WatchlistServer``: a small stand-in for Robinhood's lists
that keeps the lists the run made, answers each write as the test asks, and records every
request on the suite mock. The server is installed before the collaborators are built, so the
client's handler goes through it.
"""

import dataclasses
import json
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

import httpx2
import pytest

from greenrobin_stocks._documents._watchlists.lists import LISTS_URL
from greenrobin_stocks._documents._watchlists.management import MANAGED_LISTS_URL, list_url
from greenrobin_stocks._request import user_profile_url
from greenrobin_stocks._sessions.wire import TOKEN_URL
from tests.conftest import HttpMock
from tests.integration.final_gate.gate import APPROVAL_WORD
from tests.integration.final_gate.run import RunArguments, run
from tests.integration.final_gate.selection import selecting
from tests.integration.final_gate.steps import GateSection
from tests.integration.final_gate.watchlists import LIST_NAME_PREFIX, RENAMED_SUFFIX
from tests.integration.final_gate_offline import (
    FINAL_GATE_ACCOUNTS,
    FinalGateFactory,
    FinalGateRefusal,
    FinalGateRun,
    FinalGateScenarioFactory,
    masked_reason,
    non_gets,
    refusal,
)
from tests.sessions.renewal_support import refresh_answer

pytestmark = pytest.mark.unit

REFUSED_FIELD = "display_name"
"""The field a planted refusal's reason is under."""

CREATE = "watchlist create"
DUPLICATE = "watchlist duplicate create"
RENAME = "watchlist rename"
DELETE = "watchlist delete"
STEPS = (CREATE, DUPLICATE, RENAME, DELETE)
APPROVE_ALL = f"{APPROVAL_WORD}\n" * 8
WATCHLISTS_ONLY = selecting({GateSection.WATCHLISTS}, "--only")
OWNER_ID = "0f000002-0000-4000-8000-0000000000f2"
GATE = FINAL_GATE_ACCOUNTS[1]
REFUSED = "rejected, RequestRefusedError, status 400"
CREATED_OWNER_MATCHES = (
    "created, reply Watchlist, fields id, display_name; owner matches profile: yes"
)
OTHER_OWNER_ID = "0f00000f-0000-4000-8000-00000000000f"
EMPTY = "empty"
"""A write's answer: a 201 with no body."""

Answer = str | FinalGateRefusal | Exception
"""How the server answers a write: ``"ok"``, ``EMPTY``, a refusal, or a transport error."""
NAME_TAKEN = FinalGateRefusal(400, {"display_name": ["exists"]})
Handle = Callable[[httpx2.Request], httpx2.Response]


@dataclass
class WatchlistServer:
    """Robinhood's lists as the run's writes leave them, each write answered as told."""

    http: HttpMock
    create: Answer = "ok"
    duplicate: Answer = NAME_TAKEN
    rename: Answer = "ok"
    delete: Answer = "ok"
    lists: list[dict[str, object]] = field(default_factory=list[dict[str, object]])
    creates: int = 0
    handle: Handle | None = None
    owner: str | None = None
    """The ``owner`` a create's reply names; ``None`` echoes the one sent."""
    expired: bool = False
    """Whether the first create is answered 401, as with an expired access token, unrecorded."""

    def install(self, monkeypatch: pytest.MonkeyPatch) -> "WatchlistServer":
        """Answer the suite mock's requests through the server; call before the setup."""
        self.handle = self.http.handle
        monkeypatch.setattr(self.http, "handle", self.dispatch)
        return self

    def dispatch(self, request: httpx2.Request) -> httpx2.Response:
        """Register the answer ``request`` gets, then let the suite mock answer it."""
        assert self.handle is not None
        request.read()
        url = str(request.url).split("?", 1)[0]
        if request.method == "GET" and url == user_profile_url():
            self.http.get(url, json={"id": OWNER_ID})
        elif request.method == "GET" and url == LISTS_URL:
            self.http.get(url, json={"results": list(self.lists), "next": None})
        elif request.method == "POST" and url == MANAGED_LISTS_URL and self.expired:
            self.expired = False
            self.http.add("POST", url, json={"detail": "planted expiry"}, status=401)
        elif request.method == "POST" and url == MANAGED_LISTS_URL:
            self.creates += 1
            answer = self.create if self.creates == 1 else self.duplicate
            sent = json.loads(request.content)
            record: dict[str, object] = {
                "id": f"1157a000-0000-4000-8000-{self.creates:012x}",
                "display_name": sent["display_name"],
                "owner": self.owner or sent["owner"],
            }
            self._answer(request, answer, lambda: self.lists.append(record), record)
        elif request.method in {"PATCH", "DELETE"}:
            self._edit(request)
        return self.handle(request)

    def _edit(self, request: httpx2.Request) -> None:
        (found,) = [item for item in self.lists if list_url(str(item["id"])) == str(request.url)]
        if request.method == "PATCH":
            renamed = {**found, **json.loads(request.content)}
            self._answer(request, self.rename, lambda: found.update(renamed), renamed)
        else:
            self._answer(request, self.delete, lambda: self.lists.remove(found), None)

    def _answer(
        self,
        request: httpx2.Request,
        answer: Answer,
        apply: Callable[[], object],
        record: dict[str, object] | None,
    ) -> None:
        method, url = request.method, str(request.url)
        if isinstance(answer, FinalGateRefusal):
            self.http.add(method, url, json=answer.body, status=answer.status)
            return
        if isinstance(answer, Exception):
            self.http.add(method, url, body=answer)
            return
        apply()
        if answer == EMPTY or record is None:
            self.http.add(method, url, body=b"", status=201 if record else 204)
        else:
            self.http.add(method, url, json=record, status=201 if method == "POST" else 200)


@pytest.fixture
def server(http: HttpMock, monkeypatch: pytest.MonkeyPatch) -> WatchlistServer:
    return WatchlistServer(http).install(monkeypatch)


@dataclass(frozen=True)
class Ran(FinalGateRun):
    """One run, and the requests its writes sent."""

    http: HttpMock

    def writes(self) -> list[tuple[str, str]]:
        return [(request.method, str(request.url)) for request in non_gets(self.http)]

    def after(self, name: str) -> str:
        outside = self.outside
        return outside[outside.index(f"{name}: {self.outcome(name)}") + 1]


def start(  # noqa: PLR0913 -- the fixtures, the input and the run's terms
    setup_factory: FinalGateFactory,
    scenario_factory: FinalGateScenarioFactory,
    http: HttpMock,
    typed: str = APPROVE_ALL,
    *,
    arguments: RunArguments | None = None,
    session_dir: Path | None = None,
) -> Ran:
    scenario = scenario_factory()
    setup = setup_factory(typed, confirm=APPROVAL_WORD, session_dir=session_dir)
    chosen = arguments or dataclasses.replace(scenario.arguments, selection=WATCHLISTS_ONLY)
    code = run(chosen, client=setup.client, gate=setup.gate, clock=setup.clock)
    return Ran(setup, code, http)


def names_sent(ran: Ran) -> list[str]:
    return [
        json.loads(request.content)["display_name"]
        for request in non_gets(ran.http)
        if request.method in {"POST", "PATCH"}
    ]


def test_the_list_is_created_its_duplicate_refused_then_renamed_and_deleted(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
    server: WatchlistServer,
) -> None:
    server.duplicate = refusal(REFUSED_FIELD)

    ran = start(final_gate_setup, final_gate_scenario, http)

    assert ran.outcome(CREATE) == CREATED_OWNER_MATCHES
    assert ran.outcome(DUPLICATE) == REFUSED
    assert ran.after(DUPLICATE) == masked_reason(REFUSED_FIELD)
    assert ran.outcome(RENAME) == "renamed, reply Watchlist, fields id, display_name"
    assert ran.outcome(DELETE) == "deleted, reply none"
    first_id = list_url("1157a000-0000-4000-8000-000000000001")
    assert ran.writes() == [
        ("POST", MANAGED_LISTS_URL),
        ("POST", MANAGED_LISTS_URL),
        ("PATCH", first_id),
        ("DELETE", first_id),
    ]
    name, duplicate, renamed = names_sent(ran)
    assert name.startswith(LIST_NAME_PREFIX)
    assert (duplicate, renamed) == (name, f"{name}{RENAMED_SUFFIX}")
    assert server.lists == []
    assert [block[0] for block in ran.screens] == [f"step: {step}" for step in STEPS]
    assert not any(line.startswith(("still open", "failed", "stopped")) for line in ran.outside)
    assert ran.code == 0


def test_a_write_answered_401_is_sent_again_after_the_refresh_on_its_one_approval(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
    server: WatchlistServer,
    tmp_path: Path,
) -> None:
    # GIVEN the create answered 401, as with an expired access token, and the refresh accepted
    server.expired = True
    http.post(TOKEN_URL, json=refresh_answer())

    ran = start(final_gate_setup, final_gate_scenario, http, session_dir=tmp_path / "sessions")

    assert ran.outcome(CREATE) == CREATED_OWNER_MATCHES
    assert ran.writes()[:3] == [
        ("POST", MANAGED_LISTS_URL),
        ("POST", TOKEN_URL),
        ("POST", MANAGED_LISTS_URL),
    ]
    assert [block[0] for block in ran.screens] == [f"step: {step}" for step in STEPS]
    assert ran.outcome(DELETE) == "deleted, reply none"
    assert server.lists == []


def test_a_create_reply_naming_another_owner_is_recorded_as_no_match_naming_no_id(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
    server: WatchlistServer,
) -> None:
    server.owner = OTHER_OWNER_ID

    ran = start(final_gate_setup, final_gate_scenario, http)

    assert ran.outcome(CREATE) == (
        "created, reply Watchlist, fields id, display_name; owner matches profile: no"
    )
    assert ran.outcome(DELETE) == "deleted, reply none"
    assert not any(OWNER_ID in line or OTHER_OWNER_ID in line for line in ran.outside)


def test_each_write_shows_its_request_on_its_screen_before_it_is_sent(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
    server: WatchlistServer,
) -> None:
    ran = start(final_gate_setup, final_gate_scenario, http)

    for block, (method, url) in zip(ran.screens, ran.writes(), strict=True):
        assert f"request: {method} {url}" in block
        assert not any(line.startswith("most it can cost") for line in block)
    create_screen = ran.screens[0]
    (body,) = [line for line in create_screen if line.startswith("body: ")]
    assert json.loads(body.removeprefix("body: "))["owner"] == OWNER_ID


def test_an_empty_create_reply_is_recorded_and_the_list_is_still_deleted(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
    server: WatchlistServer,
) -> None:
    # GIVEN a create answered 201 with no body: the library raises after the list exists
    server.create = EMPTY

    ran = start(final_gate_setup, final_gate_scenario, http)

    assert ran.outcome(CREATE) == (
        "sent, may have been made, UnreadableFieldError, no status, "
        "Watchlist: expected a JSON object"
    )
    assert ran.outcome(DUPLICATE) == REFUSED
    assert ran.outcome(RENAME) == "renamed, reply Watchlist, fields id, display_name"
    assert ran.outcome(DELETE) == "deleted, reply none"
    assert server.lists == []
    assert not any(line.startswith("still open") for line in ran.outside)
    assert ran.code == 0


def test_with_the_rename_refused_the_list_is_deleted_by_its_first_name(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
    server: WatchlistServer,
) -> None:
    server.create = EMPTY
    server.rename = refusal(REFUSED_FIELD)

    ran = start(final_gate_setup, final_gate_scenario, http)

    assert ran.outcome(RENAME) == REFUSED
    assert ran.after(RENAME) == masked_reason(REFUSED_FIELD)
    assert ran.outcome(DELETE) == "deleted, reply none"
    assert server.lists == []


def test_a_rename_answered_with_no_body_is_recorded_and_the_delete_finds_the_new_name(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
    server: WatchlistServer,
) -> None:
    # GIVEN the rename made and answered with no body, which the library returns as None
    server.rename = EMPTY

    ran = start(final_gate_setup, final_gate_scenario, http)

    assert ran.outcome(RENAME) == "renamed, reply none"
    assert ran.outcome(DELETE) == "deleted, reply none"
    assert server.lists == []


def test_an_accepted_duplicate_leaves_both_lists_for_the_owner_and_skips_the_rest(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
    server: WatchlistServer,
) -> None:
    server.duplicate = "ok"

    ran = start(final_gate_setup, final_gate_scenario, http)

    assert ran.outcome(DUPLICATE) == "accepted, two lists share the name"
    name = names_sent(ran)[0]
    shared = f"skipped, two lists may share the name {name}; delete both in the app"
    assert (ran.outcome(RENAME), ran.outcome(DELETE)) == (shared, shared)
    assert [method for method, _ in ran.writes()] == ["POST", "POST"]
    assert len(server.lists) == 2
    assert ran.outside[-1] == f"still open: {CREATE}, {DUPLICATE}"
    assert ran.code == 0


def test_a_declined_create_sends_nothing_and_skips_the_rest(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
    server: WatchlistServer,
) -> None:
    ran = start(final_gate_setup, final_gate_scenario, http, "no\n")

    assert ran.outcome(CREATE) == "declined"
    for step in (DUPLICATE, RENAME, DELETE):
        assert ran.outcome(step) == "skipped, no list created", step
    assert ran.writes() == []
    assert ran.code == 0


def test_a_refused_create_is_its_answer_and_leaves_nothing_open(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
    server: WatchlistServer,
) -> None:
    server.create = refusal(REFUSED_FIELD)

    ran = start(final_gate_setup, final_gate_scenario, http)

    assert ran.outcome(CREATE) == REFUSED
    assert ran.after(CREATE) == masked_reason(REFUSED_FIELD)
    assert ran.outcome(DELETE) == "skipped, no list created"
    assert not any(line.startswith("still open") for line in ran.outside)


def test_a_create_that_never_connected_made_nothing(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
    server: WatchlistServer,
) -> None:
    server.create = httpx2.ConnectError("planted")

    ran = start(final_gate_setup, final_gate_scenario, http)

    assert ran.outcome(CREATE) == "failed, ConnectionFailedError, no status"
    assert ran.outcome(DELETE) == "skipped, no list created"
    assert not any(line.startswith("still open") for line in ran.outside)


def test_a_declined_delete_lists_the_list_still_open(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
    server: WatchlistServer,
) -> None:
    typed = f"{APPROVAL_WORD}\n" * 3 + "no\n"

    ran = start(final_gate_setup, final_gate_scenario, http, typed)

    assert ran.outcome(DELETE) == "declined"
    assert len(server.lists) == 1
    assert ran.outside[-1] == f"still open: {CREATE}"


def test_a_list_none_of_the_runs_names_finds_is_recorded_as_never_made(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
    server: WatchlistServer,
) -> None:
    # GIVEN a create that fails after sending, a 500, and made no list
    server.create = FinalGateRefusal(500, {"detail": "planted"})

    ran = start(final_gate_setup, final_gate_scenario, http)

    assert ran.outcome(CREATE) == "sent, may have been made, RequestRefusedError, status 500"
    assert ran.outcome(DELETE) == "no list of the run's names found"
    assert not any(line.startswith("still open") for line in ran.outside)


def test_the_watchlist_steps_run_only_when_their_section_is_chosen(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
    server: WatchlistServer,
) -> None:
    scenario = final_gate_scenario()
    setup = final_gate_setup("", confirm=APPROVAL_WORD)
    arguments = dataclasses.replace(
        scenario.arguments, selection=selecting({GateSection.CRYPTO}, "--only")
    )

    run(arguments, client=setup.client, gate=setup.gate, clock=setup.clock)

    lines = setup.stdout.getvalue().splitlines()
    assert not any(line.startswith(STEPS) for line in lines)
    assert server.creates == 0
