"""A scripted watchlist server for the final-gate tests that run the watchlist step."""

import json
from collections.abc import Callable
from dataclasses import dataclass, field

import httpx2
import pytest

from greenrobin_stocks._documents._watchlists.lists import LISTS_URL
from greenrobin_stocks._documents._watchlists.management import MANAGED_LISTS_URL, list_url
from greenrobin_stocks._request import user_profile_url
from tests.conftest import HttpMock
from tests.integration.final_gate_offline import FinalGateRefusal

OWNER_ID = "0f000002-0000-4000-8000-0000000000f2"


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
