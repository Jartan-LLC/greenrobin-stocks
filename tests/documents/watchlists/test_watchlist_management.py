"""Creating, renaming and deleting a watchlist: one read, then exactly one write.

Every case registers the replies a wrong implementation would reach for (the write, a
second write after a failed one), so a refusal or a send-once rule is proved by what was
not sent, not by a missing registration.
"""

import ast
import inspect
import logging
import re
import typing
from pathlib import Path
from typing import Any

import httpx2
import pytest

import greenrobin_stocks
from greenrobin_stocks import (
    AmbiguousWatchlistError,
    AsyncClient,
    Client,
    ConnectionFailedError,
    IncompleteResponseError,
    LoginRequiredError,
    RequestFailedError,
    RequestRefusedError,
    RequestTimeoutError,
    RetryLaterError,
    UnexpectedResponseError,
    UnknownWatchlistError,
    UnreadableFieldError,
    Watchlist,
)
from greenrobin_stocks._documents import _watchlists
from greenrobin_stocks._documents._watchlists import management
from greenrobin_stocks._documents._watchlists.management import MANAGED_LISTS_URL, list_url
from greenrobin_stocks._documents._watchlists.models import WatchlistOwner
from tests.conftest import API, HttpMock, sent
from tests.docstring_raises import entries, raised
from tests.documents.watchlists.support import LIST_2, LISTS_URL, load, register_lists, watchlist
from tests.support import ANSWER_CLAUSE, REMOVED

pytestmark = pytest.mark.unit

USER_URL = f"{API}/user/"
MANAGED_URL = f"{API}/midlands/lists/"
ENERGY_ID = "e0e00000-0000-4000-8000-0000000000e1"
NEW_ID = "e0e00000-0000-4000-8000-0000000000e2"
ENERGY_URL = f"{MANAGED_URL}{ENERGY_ID}/"
OTHER_URL = f"{MANAGED_URL}{LIST_2}/"
OWNER_ID: str = load("load_user_profile")["id"]

LISTS_GET: tuple[str, str, Any] = ("GET", LISTS_URL, None)
USER_GET: tuple[str, str, Any] = ("GET", USER_URL, None)

CLIENTS = [pytest.param(Client, id="Client"), pytest.param(AsyncClient, id="AsyncClient")]
METHODS = ["create_watchlist", "rename_watchlist", "delete_watchlist"]
RESOLVING = [
    pytest.param("rename_watchlist", id="rename"),
    pytest.param("delete_watchlist", id="delete"),
]

# Each method's arguments in a good call, and the write it sends: method, URL, body.
GOOD_ARGS: dict[str, tuple[str, ...]] = {
    "create_watchlist": ("Energy",),
    "rename_watchlist": ("Energy", "Oil and gas"),
    "delete_watchlist": ("Energy",),
}
WRITES: dict[str, tuple[str, str, Any]] = {
    "create_watchlist": ("POST", MANAGED_URL, {"display_name": "Energy", "owner": OWNER_ID}),
    "rename_watchlist": ("PATCH", ENERGY_URL, {"display_name": "Oil and gas"}),
    "delete_watchlist": ("DELETE", ENERGY_URL, None),
}
READS: dict[str, tuple[str, str, Any]] = {
    "create_watchlist": USER_GET,
    "rename_watchlist": LISTS_GET,
    "delete_watchlist": LISTS_GET,
}


def calls(http: HttpMock) -> list[tuple[str, str, Any]]:
    """Every request the mock received: method, URL and decoded body, in order."""
    return [sent(call) for call in http.calls]


def writes(http: HttpMock) -> list[tuple[str, str, Any]]:
    return [entry for entry in calls(http) if entry[0] != "GET"]


def energy_lists(http: HttpMock) -> None:
    """Two lists, the second named ``"Energy"``."""
    register_lists(http, [watchlist(LIST_2, "Other"), watchlist(ENERGY_ID, "Energy")])


def owner(http: HttpMock, **reply: Any) -> None:
    """The ``user/`` reply: the committed profile, or another ``reply``."""
    if not reply:
        reply = {"json": load("load_user_profile")}
    http.get(USER_URL, **reply)


def every_write(http: HttpMock, count: int = 2) -> None:
    """``count`` record replies to every write any method could send, so a stray one is answered."""
    for _ in range(count):
        http.post(MANAGED_URL, json=watchlist(NEW_ID, "Energy"))
        for url in (ENERGY_URL, OTHER_URL):
            http.add("PATCH", url, json=watchlist(ENERGY_ID, "Oil and gas"))
            http.delete(url, status=204)


def prepare(http: HttpMock, method: str) -> None:
    """The read a method sends, answered well."""
    if method == "create_watchlist":
        owner(http)
    else:
        energy_lists(http)


def call(client: Client, method: str, *args: Any) -> Any:
    return getattr(client, method)(*args)


# Create reads the owner, then sends one POST of the display name and the owner


def test_create_reads_the_owner_then_posts_the_name_and_owner(client: Client, http: HttpMock):
    owner(http)
    created = watchlist(NEW_ID, "Energy")
    http.post(MANAGED_URL, json=created)
    every_write(http)

    result = client.create_watchlist("Energy")

    assert calls(http) == [
        USER_GET,
        ("POST", MANAGED_URL, {"display_name": "Energy", "owner": OWNER_ID}),
    ]
    assert type(result) is Watchlist
    assert result.raw == created
    assert result.display_name == "Energy"
    assert result.id == NEW_ID


def test_create_sends_the_name_as_given(client: Client, http: HttpMock):
    owner(http)
    every_write(http)

    client.create_watchlist(" Energy ")

    assert writes(http) == [("POST", MANAGED_URL, {"display_name": " Energy ", "owner": OWNER_ID})]


# A malformed, id-less or failed owner read raises, and nothing is posted


@pytest.mark.parametrize(
    ("reply", "expected", "message"),
    [
        pytest.param(
            {"json": [1]},
            UnreadableFieldError,
            rf"^WatchlistOwner: expected a JSON object; {re.escape(ANSWER_CLAUSE)}$",
            id="list",
        ),
        pytest.param(
            {"json": {**load("load_user_profile"), "id": "not-a-uuid"}},
            UnreadableFieldError,
            rf"^WatchlistOwner\.id: expected a hyphenated UUID; {re.escape(ANSWER_CLAUSE)}$",
            id="not-a-uuid",
        ),
        pytest.param({"status": 500, "body": "synthetic"}, RequestRefusedError, None, id="500"),
        pytest.param(
            {"body": httpx2.ReadTimeout("synthetic timeout")},
            RequestTimeoutError,
            None,
            id="timeout",
        ),
    ],
)
def test_an_unreadable_or_failed_owner_read_raises_and_posts_nothing(
    client: Client,
    http: HttpMock,
    reply: dict[str, Any],
    expected: type[Exception],
    message: str | None,
):
    owner(http, **reply)
    every_write(http)

    with pytest.raises(expected, match=message) as excinfo:
        client.create_watchlist("Energy")

    assert type(excinfo.value) is expected
    assert calls(http) == [USER_GET]


@pytest.mark.parametrize("value", [REMOVED, None, ""], ids=["absent", "null", "empty"])
def test_an_owner_without_an_id_raises_and_posts_nothing(
    client: Client, http: HttpMock, value: Any
):
    profile = load("load_user_profile")
    if value is REMOVED:
        del profile["id"]
    else:
        profile["id"] = value
    owner(http, json=profile)
    every_write(http)

    with pytest.raises(IncompleteResponseError) as excinfo:
        client.create_watchlist("Energy")

    assert excinfo.value.field == "id"
    assert excinfo.value.subject == USER_URL
    assert calls(http) == [USER_GET]


def test_the_owner_is_read_again_on_each_create(client: Client, http: HttpMock):
    owner(http)
    every_write(http)

    client.create_watchlist("Energy")
    client.create_watchlist("Energy")

    assert [entry[:2] for entry in calls(http)] == [
        ("GET", USER_URL),
        ("POST", MANAGED_URL),
        ("GET", USER_URL),
        ("POST", MANAGED_URL),
    ]


# Rename reads the lists, then sends one PATCH of the list with the new name


def test_rename_reads_the_lists_then_patches_the_list(client: Client, http: HttpMock):
    energy_lists(http)
    renamed = watchlist(ENERGY_ID, "Oil and gas")
    http.add("PATCH", ENERGY_URL, json=renamed)
    every_write(http)

    result = client.rename_watchlist("Energy", "Oil and gas")

    assert calls(http) == [LISTS_GET, ("PATCH", ENERGY_URL, {"display_name": "Oil and gas"})]
    assert type(result) is Watchlist
    assert result.raw == renamed
    assert result.display_name == "Oil and gas"


# Delete reads the lists, then sends one DELETE of the list with no body


def test_delete_reads_the_lists_then_deletes_the_list(client: Client, http: HttpMock):
    energy_lists(http)
    http.delete(ENERGY_URL, status=204)
    every_write(http)

    result = client.delete_watchlist("Energy")

    assert result is None
    assert calls(http) == [LISTS_GET, ("DELETE", ENERGY_URL, None)]
    assert http.calls[1].request.content == b""


def test_delete_returns_a_record_reply_as_a_watchlist(client: Client, http: HttpMock):
    energy_lists(http)
    deleted = watchlist(ENERGY_ID, "Energy")
    http.delete(ENERGY_URL, json=deleted)
    every_write(http)

    result = client.delete_watchlist("Energy")

    assert type(result) is Watchlist
    assert result.raw == deleted


# A reply with no body is None


@pytest.mark.parametrize("status", [204, 200])
@pytest.mark.parametrize("method", RESOLVING)
def test_a_write_reply_with_no_body_is_none(
    client: Client, http: HttpMock, method: str, status: int
):
    energy_lists(http)
    write_method, url, _ = WRITES[method]
    http.add(write_method, url, status=status, body=b"")
    every_write(http)

    assert call(client, method, *GOOD_ARGS[method]) is None
    assert writes(http) == [WRITES[method]]


# An unknown, shared or id-less list, or a failed lists read, raises with no write


@pytest.mark.parametrize("method", RESOLVING)
def test_an_unknown_list_name_raises_and_writes_nothing(
    client: Client, http: HttpMock, method: str
):
    energy_lists(http)
    every_write(http)

    with pytest.raises(UnknownWatchlistError) as excinfo:
        call(client, method, "Nope", *GOOD_ARGS[method][1:])

    assert excinfo.value.name == "Nope"
    assert calls(http) == [LISTS_GET]


@pytest.mark.parametrize("method", RESOLVING)
def test_a_shared_list_name_raises_and_writes_nothing(client: Client, http: HttpMock, method: str):
    register_lists(http, [watchlist(LIST_2, "Energy"), watchlist(ENERGY_ID, "Energy")])
    every_write(http)

    with pytest.raises(AmbiguousWatchlistError) as excinfo:
        call(client, method, *GOOD_ARGS[method])

    assert excinfo.value.name == "Energy"
    assert calls(http) == [LISTS_GET]


@pytest.mark.parametrize("method", RESOLVING)
def test_a_list_without_an_id_raises_and_writes_nothing(
    client: Client, http: HttpMock, method: str
):
    register_lists(http, [watchlist(LIST_2, "Other"), watchlist(ENERGY_ID, "Energy", id=REMOVED)])
    every_write(http)

    with pytest.raises(IncompleteResponseError) as excinfo:
        call(client, method, *GOOD_ARGS[method])

    assert excinfo.value.field == "id"
    assert excinfo.value.subject == "Energy"
    assert calls(http) == [LISTS_GET]


@pytest.mark.parametrize("method", RESOLVING)
def test_another_lists_unreadable_record_stops_no_write(
    client: Client, http: HttpMock, method: str
):
    register_lists(
        http, [watchlist(LIST_2, "Other", created_at="x"), watchlist(ENERGY_ID, "Energy")]
    )
    every_write(http)

    call(client, method, *GOOD_ARGS[method])

    assert writes(http) == [WRITES[method]]


@pytest.mark.parametrize(
    ("reply", "expected"),
    [
        pytest.param({"status": 500, "body": "synthetic"}, RequestRefusedError, id="500"),
        pytest.param(
            {"body": httpx2.ReadTimeout("synthetic timeout")}, RequestTimeoutError, id="timeout"
        ),
    ],
)
@pytest.mark.parametrize("method", RESOLVING)
def test_a_failed_lists_read_raises_and_writes_nothing(
    client: Client, http: HttpMock, method: str, reply: dict[str, Any], expected: type[Exception]
):
    http.get(LISTS_URL, query={}, **reply)
    every_write(http)

    with pytest.raises(expected):
        call(client, method, *GOOD_ARGS[method])

    assert calls(http) == [LISTS_GET]


# A bad name or new name raises before any request


@pytest.mark.parametrize("name", [None, 1, b"Energy"], ids=["none", "int", "bytes"])
@pytest.mark.parametrize("method", METHODS)
def test_a_name_that_is_not_a_string_raises_before_any_request(
    client: Client, http: HttpMock, method: str, name: object
):
    prepare(http, method)
    every_write(http)

    with pytest.raises(TypeError, match=rf"^name must be a str, not {type(name).__name__}$"):
        call(client, method, name, *GOOD_ARGS[method][1:])

    assert http.calls == []


@pytest.mark.parametrize("method", METHODS)
def test_an_empty_name_raises_before_any_request(client: Client, http: HttpMock, method: str):
    prepare(http, method)
    every_write(http)

    with pytest.raises(ValueError, match=r"^name must not be empty$"):
        call(client, method, "", *GOOD_ARGS[method][1:])

    assert http.calls == []


@pytest.mark.parametrize("new_name", [None, 1, b"Oil"], ids=["none", "int", "bytes"])
def test_a_new_name_that_is_not_a_string_raises_before_any_request(
    client: Client, http: HttpMock, new_name: object
):
    energy_lists(http)
    every_write(http)

    with pytest.raises(
        TypeError, match=rf"^new_name must be a str, not {type(new_name).__name__}$"
    ):
        client.rename_watchlist("Energy", new_name)  # type: ignore[arg-type]

    assert http.calls == []


def test_an_empty_new_name_raises_before_any_request(client: Client, http: HttpMock):
    energy_lists(http)
    every_write(http)

    with pytest.raises(ValueError, match=r"^new_name must not be empty$"):
        client.rename_watchlist("Energy", "")

    assert http.calls == []


def test_with_both_names_bad_the_error_names_name(client: Client, http: HttpMock):
    energy_lists(http)
    every_write(http)

    with pytest.raises(TypeError, match=r"^name must be a str, not NoneType$"):
        client.rename_watchlist(None, None)  # type: ignore[arg-type]

    assert http.calls == []


# A failed write raises the request path's error, and is sent once


@pytest.mark.parametrize(
    ("reply", "expected", "answered"),
    [
        pytest.param(
            {"status": 400, "json": {"display_name": ["synthetic"]}},
            RequestRefusedError,
            True,
            id="400",
        ),
        pytest.param(
            {"status": 403, "json": {"detail": "synthetic"}}, RequestRefusedError, True, id="403"
        ),
        pytest.param(
            {"status": 404, "json": {"detail": "synthetic"}}, RequestRefusedError, True, id="404"
        ),
        pytest.param({"status": 500, "body": "synthetic"}, RequestRefusedError, True, id="500"),
        pytest.param({"status": 503, "body": "synthetic"}, RetryLaterError, True, id="503"),
        pytest.param(
            {"body": httpx2.ReadTimeout("synthetic timeout")},
            RequestTimeoutError,
            False,
            id="timeout",
        ),
        pytest.param(
            {"body": httpx2.ConnectError("synthetic")}, ConnectionFailedError, False, id="connect"
        ),
    ],
)
@pytest.mark.parametrize("method", METHODS)
def test_a_failed_write_raises_and_is_sent_once(  # noqa: PLR0913, PLR0917 -- pytest fixtures and cases
    client: Client,
    http: HttpMock,
    method: str,
    reply: dict[str, Any],
    expected: type[RequestFailedError],
    answered: bool,
):
    prepare(http, method)
    write_method, url, _ = WRITES[method]
    http.add(write_method, url, **reply)
    every_write(http)

    with pytest.raises(expected) as excinfo:
        call(client, method, *GOOD_ARGS[method])

    assert type(excinfo.value) is expected
    assert calls(http) == [READS[method], WRITES[method]]
    if answered:
        error = excinfo.value
        assert isinstance(error, RequestRefusedError)
        assert error.status == reply["status"]
        assert error.body == reply.get("json", reply.get("body"))


# A reply that can't be read as a list raises after the one write


CREATED = "the watchlist may have been created, so read the lists before creating it again"


@pytest.mark.parametrize(
    ("reply", "body"),
    [
        pytest.param({"status": 204}, None, id="no-body"),
        pytest.param({"status": 201, "json": [1]}, [1], id="not-an-object"),
        pytest.param({"status": 201, "json": {}}, {}, id="empty-object"),
        pytest.param(
            {"status": 201, "json": {"display_name": "Energy"}},
            {"display_name": "Energy"},
            id="no-id",
        ),
    ],
)
def test_a_create_reply_that_is_not_a_list_raises_after_the_post(
    client: Client, http: HttpMock, reply: dict[str, Any], body: Any
):
    owner(http)
    http.post(MANAGED_URL, **reply)
    every_write(http)

    with pytest.raises(UnexpectedResponseError) as excinfo:
        client.create_watchlist("Energy")

    error = excinfo.value
    assert isinstance(error, RequestFailedError)
    assert error.method == "POST"
    assert error.status == reply["status"]
    assert error.body == body
    assert str(error).endswith(f"; {CREATED}; {ANSWER_CLAUSE}")
    assert writes(http) == [WRITES["create_watchlist"]]


def test_a_create_reply_that_is_not_an_object_is_chained_from_the_read(
    client: Client, http: HttpMock
):
    owner(http)
    http.post(MANAGED_URL, status=201, json=[1])
    every_write(http)

    with pytest.raises(UnexpectedResponseError) as excinfo:
        client.create_watchlist("Energy")

    assert type(excinfo.value.__cause__) is UnreadableFieldError


def test_the_outcome_is_the_created_one():
    assert management.CREATED_OUTCOME == CREATED


def test_a_failed_create_post_carries_no_note(client: Client, http: HttpMock):
    owner(http)
    http.post(MANAGED_URL, status=500, body="synthetic")
    every_write(http)

    with pytest.raises(RequestRefusedError) as excinfo:
        client.create_watchlist("Energy")

    assert getattr(excinfo.value, "__notes__", []) == []
    assert writes(http) == [WRITES["create_watchlist"]]


@pytest.mark.parametrize(
    "create",
    [
        pytest.param(Client.create_watchlist, id="Client"),
        pytest.param(AsyncClient.create_watchlist, id="AsyncClient"),
    ],
)
def test_the_create_still_returns_a_watchlist(create: object):
    assert typing.get_type_hints(create)["return"] is Watchlist


@pytest.mark.parametrize("method", RESOLVING)
def test_a_write_reply_that_is_not_an_object_raises_after_the_write(
    client: Client, http: HttpMock, method: str
):
    energy_lists(http)
    write_method, url, _ = WRITES[method]
    http.add(write_method, url, json=[1])
    every_write(http)

    with pytest.raises(
        UnreadableFieldError,
        match=rf"^Watchlist: expected a JSON object; {re.escape(ANSWER_CLAUSE)}$",
    ):
        call(client, method, *GOOD_ARGS[method])

    assert writes(http) == [WRITES[method]]


# A client not logged in sends nothing


@pytest.mark.parametrize("method", METHODS)
def test_a_client_not_logged_in_raises_and_sends_nothing(
    logged_out_client: Client, http: HttpMock, method: str
):
    prepare(http, method)
    every_write(http)

    with pytest.raises(LoginRequiredError):
        call(logged_out_client, method, *GOOD_ARGS[method])

    assert http.calls == []


# The signatures, the same on both clients (only the list management's methods)

POSITIONAL = inspect.Parameter.POSITIONAL_OR_KEYWORD
NO_DEFAULT = inspect.Parameter.empty
SIGNATURES: dict[str, tuple[list[tuple[str, object, object, object]], object]] = {
    "create_watchlist": ([("name", POSITIONAL, NO_DEFAULT, str)], Watchlist),
    "rename_watchlist": (
        [("name", POSITIONAL, NO_DEFAULT, str), ("new_name", POSITIONAL, NO_DEFAULT, str)],
        Watchlist | None,
    ),
    "delete_watchlist": ([("name", POSITIONAL, NO_DEFAULT, str)], Watchlist | None),
}


@pytest.mark.parametrize("cls", CLIENTS)
@pytest.mark.parametrize("name", METHODS)
def test_each_method_has_its_signature(cls: type, name: str):
    method = getattr(cls, name)
    signature = inspect.signature(method)
    expected_parameters, expected_return = SIGNATURES[name]

    parameters = list(signature.parameters.values())[1:]

    assert [(p.name, p.kind, p.default, p.annotation) for p in parameters] == expected_parameters
    assert signature.return_annotation == expected_return
    assert inspect.iscoroutinefunction(method) is (cls is AsyncClient)


@pytest.mark.parametrize("name", METHODS)
def test_the_methods_belong_to_the_watchlists_mixins(name: str):
    assert name in vars(_watchlists.SyncMethods)
    assert name in vars(_watchlists.AsyncMethods)


RAISES = {
    "create_watchlist": {
        "IncompleteResponseError",
        "LoginRequiredError",
        "RequestFailedError",
        "TypeError",
        "UnexpectedResponseError",
        "UnreadableFieldError",
        "ValueError",
    },
    "rename_watchlist": {
        "AmbiguousWatchlistError",
        "IncompleteResponseError",
        "LoginRequiredError",
        "RequestFailedError",
        "TypeError",
        "UnexpectedResponseError",
        "UnknownWatchlistError",
        "UnreadableFieldError",
        "ValueError",
    },
    "delete_watchlist": {
        "AmbiguousWatchlistError",
        "IncompleteResponseError",
        "LoginRequiredError",
        "RequestFailedError",
        "TypeError",
        "UnexpectedResponseError",
        "UnknownWatchlistError",
        "UnreadableFieldError",
        "ValueError",
    },
}


@pytest.mark.parametrize("cls", CLIENTS)
@pytest.mark.parametrize("name", METHODS)
def test_each_docstring_names_the_exceptions_it_raises(cls: type, name: str):
    names = {exception.__name__ for exception in raised(getattr(cls, name))}

    assert names == RAISES[name]


# The Raises entries for a refusal before any request, which sends nothing (R-6 in
# ``docs/api-convention.md``): each entry says so.
INPUT_REFUSALS = {
    exception: ["nothing is sent."]
    for exception in ("TypeError", "ValueError", "LoginRequiredError")
}
SAFETY_SENTENCES: dict[str, dict[str, list[str]]] = {
    "create_watchlist": INPUT_REFUSALS,
    "rename_watchlist": INPUT_REFUSALS,
    "delete_watchlist": INPUT_REFUSALS,
}


@pytest.mark.parametrize(
    ("name", "exception"),
    [(name, exception) for name, entries in SAFETY_SENTENCES.items() for exception in entries],
)
@pytest.mark.parametrize("cls", CLIENTS)
def test_each_raises_entry_states_what_was_sent(cls: type, name: str, exception: str):
    entry = entries(getattr(cls, name))[exception]

    for sentence in SAFETY_SENTENCES[name][exception]:
        assert sentence in entry, sentence


# The area's own URLs


def test_the_management_urls_are_robinhoods_lists_endpoints():
    assert MANAGED_LISTS_URL == "https://api.robinhood.com/midlands/lists/"
    assert list_url(ENERGY_ID) == f"https://api.robinhood.com/midlands/lists/{ENERGY_ID}/"


# Nothing of the list management is exported (membership, never the full list)

MANAGEMENT_NAMES = [
    "create_watchlist",
    "rename_watchlist",
    "delete_watchlist",
    "WatchlistOwner",
    "MANAGED_LISTS_URL",
    "list_url",
]


@pytest.mark.parametrize("name", MANAGEMENT_NAMES)
def test_no_management_name_is_exported(name: str):
    assert name not in _watchlists.__all__
    assert name not in greenrobin_stocks.__all__


def test_the_owner_model_is_private():
    assert not hasattr(greenrobin_stocks, "WatchlistOwner")
    assert WatchlistOwner.__module__ == "greenrobin_stocks._documents._watchlists.models"


# The area logs nothing of its own


def test_the_management_methods_log_nothing_of_their_own(
    client: Client, http: HttpMock, caplog: pytest.LogCaptureFixture
):
    owner(http)
    energy_lists(http)
    energy_lists(http)
    http.add("PATCH", ENERGY_URL, json=watchlist(ENERGY_ID, "Oil and gas"))
    http.delete(ENERGY_URL, status=500, body="synthetic")
    every_write(http)

    with caplog.at_level(logging.DEBUG):
        client.create_watchlist("Energy")
        client.rename_watchlist("Energy", "Oil and gas")
        with pytest.raises(RequestRefusedError):
            client.delete_watchlist("Energy")

    names = {record.name for record in caplog.records}
    assert any(name.startswith("greenrobin_stocks._request") for name in names)
    assert not any(name.startswith("greenrobin_stocks._documents") for name in names)


# The management module imports only the names below

ALLOWED_IMPORTS = {
    "greenrobin_stocks._core",
    "greenrobin_stocks._request",
    "greenrobin_stocks._request.entries",
    "greenrobin_stocks._models.base",
    "greenrobin_stocks._market_data",
    "greenrobin_stocks._inputs.text_input",
    "greenrobin_stocks._documents._watchlists.lists",
    "greenrobin_stocks._documents._watchlists.models",
}


def test_the_management_module_imports_only_what_it_may():
    source = Path(management.__file__)
    tree = ast.parse(source.read_text(), filename=str(source))
    imported: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            assert node.level == 0, "relative import"
            imported.add(node.module or "")

    assert imported <= ALLOWED_IMPORTS
    assert "greenrobin_stocks._documents._watchlists" not in imported
