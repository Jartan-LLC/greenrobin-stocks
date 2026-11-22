"""The contribution seam: the slots composed into the clients and the package root.

The sample slot (``tests.client.sample_area``), composed into ``tests.client.sample_package``,
contributes the way an area does. Its requests reach caller-built ``MockTransport``s.
"""

import asyncio
import inspect
from collections.abc import Mapping, Sequence
from pathlib import Path
from types import ModuleType

import httpx2
import pytest

import greenrobin_stocks
from greenrobin_stocks import _clients, _request
from greenrobin_stocks._clients import SLOTS, client_doc, complete_doc
from greenrobin_stocks._core import (
    AsyncCore,
    ClientState,
    LoginRequiredError,
    SyncCore,
    check_exports,
    check_members,
    set_logged_in,
)
from greenrobin_stocks._core import seam as core_seam
from tests.client import sample_area, sample_package
from tests.client.sample_area import SampleQuote
from tests.client.test_clients import fresh_clients_module
from tests.client.test_core_imports import imported, within
from tests.test_package import SLOTS as SLOT_ORDER

pytestmark = pytest.mark.unit

SLOT_NAMES = ("SyncMethods", "AsyncMethods", "__all__", "construct", "CLIENT_DOC")
ROOT_EXPORTS = ["Client", "AsyncClient", "GreenrobinStocksError", "LoginRequiredError"]
SAMPLE_EXPORTS = ["SampleKind", "SampleNotFoundError", "SampleQuote"]
PACKAGE = Path(greenrobin_stocks.__file__).parent


class Recorder:
    """A ``MockTransport`` handler answering every request with one sample quote."""

    def __init__(self) -> None:
        self.urls: list[str] = []

    def __call__(self, request: httpx2.Request) -> httpx2.Response:
        self.urls.append(str(request.url))
        return httpx2.Response(200, json={"symbol": "AAPL", "price": "187.2500"})


def sync_client(recorder: Recorder) -> sample_package.Client:
    return sample_package.Client(
        http_client=httpx2.Client(transport=httpx2.MockTransport(recorder))
    )


def async_client(recorder: Recorder) -> sample_package.AsyncClient:
    http = httpx2.AsyncClient(transport=httpx2.MockTransport(recorder))
    return sample_package.AsyncClient(http_client=http)


# The slots


def test_the_slots_are_the_fifteen_in_slot_order():
    assert [slot.__name__ for slot in SLOTS] == [f"greenrobin_stocks.{name}" for name in SLOT_ORDER]


@pytest.mark.parametrize("slot", SLOTS, ids=lambda slot: slot.__name__)
def test_each_slot_has_the_five_names(slot: ModuleType):
    assert [name for name in SLOT_NAMES if not hasattr(slot, name)] == []
    assert issubclass(slot.SyncMethods, SyncCore)
    assert issubclass(slot.AsyncMethods, AsyncCore)
    assert isinstance(slot.__all__, list)
    assert isinstance(slot.CLIENT_DOC, str)


def test_the_clients_derive_from_every_slots_mixin_in_slot_order():
    assert greenrobin_stocks.Client.__bases__ == (*(slot.SyncMethods for slot in SLOTS), SyncCore)
    assert greenrobin_stocks.AsyncClient.__bases__ == (
        *(slot.AsyncMethods for slot in SLOTS),
        AsyncCore,
    )


@pytest.mark.parametrize("module", [*SLOTS, core_seam], ids=lambda module: module.__name__)
def test_the_seam_and_every_slot_say_which_names_an_area_fills(module: ModuleType):
    doc = module.__doc__ or ""

    assert [name for name in SLOT_NAMES if f"``{name}``" not in doc] == []


def is_slot_import_forbidden(name: str) -> bool:
    """The root, ``_clients`` and any module without a leading ``_`` are off limits."""
    if name == "greenrobin_stocks":
        return True
    if not within(name, "greenrobin_stocks"):
        return False
    first = name.split(".")[1]
    return first == "_clients" or not first.startswith("_")


def slot_files() -> list[Path]:
    found = sorted(path for name in SLOT_ORDER for path in (PACKAGE / name).rglob("*.py"))
    assert len({path.parent for path in found}) >= len(SLOT_ORDER)
    return found


@pytest.mark.parametrize("path", slot_files(), ids=lambda path: f"{path.parent.name}/{path.name}")
def test_no_slot_module_imports_the_clients_the_root_or_a_public_module(path: Path):
    assert [name for name in imported(path) if is_slot_import_forbidden(name)] == []


def test_the_slot_import_rule_refuses_the_root_the_clients_and_public_modules():
    for forbidden in (
        "greenrobin_stocks",
        "greenrobin_stocks._clients",
        "greenrobin_stocks.globals",
        "greenrobin_stocks.request",
        "greenrobin_stocks.Client",
    ):
        assert is_slot_import_forbidden(forbidden), forbidden
    for allowed in (
        "greenrobin_stocks._core",
        "greenrobin_stocks._request",
        "greenrobin_stocks._crypto.quotes",
        "httpx2",
        "decimal",
    ):
        assert not is_slot_import_forbidden(allowed), allowed


# The sample method on both clients, sent through the client it was called on


def test_the_sample_method_is_a_method_on_client_and_a_coroutine_method_on_async_client():
    sync, coroutine = (
        sync_client(Recorder()).get_sample_quote,
        async_client(Recorder()).get_sample_quote,
    )

    assert inspect.ismethod(sync)
    assert not inspect.iscoroutinefunction(sync)
    assert inspect.ismethod(coroutine)
    assert inspect.iscoroutinefunction(coroutine)
    assert inspect.signature(sync) == inspect.signature(coroutine)
    assert list(inspect.signature(sync).parameters) == ["symbol"]
    doc = inspect.getdoc(sample_area.SyncMethods.get_sample_quote)
    assert doc
    assert inspect.getdoc(sync) == doc
    assert inspect.getdoc(coroutine) == doc


def test_each_client_sends_the_sample_request_through_its_own_http_client():
    sync_transport, async_transport = Recorder(), Recorder()

    sync_quote = sync_client(sync_transport).get_sample_quote("AAPL")
    async_quote = asyncio.run(async_client(async_transport).get_sample_quote("MSFT"))

    assert sync_transport.urls == [f"{sample_area.URL}quotes/AAPL/"]
    assert async_transport.urls == [f"{sample_area.URL}quotes/MSFT/"]
    for quote in (sync_quote, async_quote):
        assert isinstance(quote, SampleQuote)
        assert (quote.symbol, quote.price) == ("AAPL", "187.2500")


# The guarded sample method


def test_the_guarded_sample_method_raises_and_sends_nothing_until_logged_in():
    sync_transport, async_transport = Recorder(), Recorder()
    sync, coroutine = sync_client(sync_transport), async_client(async_transport)

    with pytest.raises(LoginRequiredError, match="get_sample_account can only be called"):
        sync.get_sample_account()
    with pytest.raises(LoginRequiredError, match="get_sample_account can only be called"):
        asyncio.run(coroutine.get_sample_account())
    assert sync_transport.urls == []
    assert async_transport.urls == []

    set_logged_in(sync._state, True)
    set_logged_in(coroutine._state, True)

    assert sync.get_sample_account().symbol == "AAPL"
    assert asyncio.run(coroutine.get_sample_account()).symbol == "AAPL"
    assert sync_transport.urls == [f"{sample_area.URL}account/"]
    assert async_transport.urls == [f"{sample_area.URL}account/"]


# A clash with another mixin, the core base or the client fails, naming both owners


class QuoteAgain(SyncCore):
    def get_sample_quote(self, symbol: str) -> SampleQuote:
        raise NotImplementedError


class CloseAgain(SyncCore):
    def close(self) -> None:
        raise NotImplementedError


class InitAgain(SyncCore):
    def __init__(self) -> None:
        raise NotImplementedError


class HelperOne(SyncCore):
    def _helper(self) -> None:
        raise NotImplementedError


class HelperTwo(SyncCore):
    def _helper(self) -> None:
        raise NotImplementedError


class SlottedOne(SyncCore):
    __slots__ = ()
    first: int


class SlottedTwo(SyncCore):
    __slots__ = ()
    second: int


SHIPPED_MIXINS = [slot.SyncMethods for slot in SLOTS]
HERE = __name__


@pytest.mark.parametrize(
    ("mixins", "name", "owners"),
    [
        pytest.param(
            [sample_area.SyncMethods, QuoteAgain],
            "get_sample_quote",
            ("tests.client.sample_area.SyncMethods", f"{HERE}.QuoteAgain"),
            id="another-mixin",
        ),
        pytest.param(
            [CloseAgain],
            "close",
            (f"{HERE}.CloseAgain", "greenrobin_stocks._core.client.SyncCore"),
            id="core-base",
        ),
        pytest.param(
            [InitAgain],
            "__init__",
            (f"{HERE}.InitAgain", "greenrobin_stocks._clients.Client"),
            id="the-client",
        ),
        pytest.param(
            [HelperOne, HelperTwo],
            "_helper",
            (f"{HERE}.HelperOne", f"{HERE}.HelperTwo"),
            id="private-name",
        ),
    ],
)
def test_a_clashing_contribution_fails_naming_the_name_and_both_owners(
    mixins: list[type], name: str, owners: tuple[str, str]
):
    client = greenrobin_stocks.Client
    mro, namespace = client.__mro__, dict(vars(client))

    with pytest.raises(TypeError) as raised:
        check_members(client, SyncCore, [*SHIPPED_MIXINS, *mixins])

    message = str(raised.value)
    assert f"{name!r}" in message
    assert all(owner in message for owner in owners), message
    assert "greenrobin_stocks._clients.Client" in message
    assert client.__mro__ == mro
    assert dict(vars(client)) == namespace


def test_slots_and_annotations_on_two_mixins_are_no_clash():
    check_members(greenrobin_stocks.Client, SyncCore, [*SHIPPED_MIXINS, SlottedOne, SlottedTwo])


def test_the_shipped_and_sample_compositions_pass_the_member_check():
    check_members(greenrobin_stocks.Client, SyncCore, SHIPPED_MIXINS)
    check_members(greenrobin_stocks.AsyncClient, AsyncCore, [slot.AsyncMethods for slot in SLOTS])
    check_members(sample_package.Client, SyncCore, [*SHIPPED_MIXINS, sample_area.SyncMethods])


# The sample's model, exception and export resolve and are listed


@pytest.mark.parametrize("name", SAMPLE_EXPORTS)
def test_the_sample_exports_resolve_by_attribute_and_from_import(name: str):
    namespace: dict[str, object] = {}

    exec(f"from tests.client.sample_package import {name}", namespace)  # noqa: S102 -- the from form a caller writes

    assert namespace[name] is getattr(sample_package, name) is getattr(sample_area, name)


def test_the_sample_exports_follow_the_roots_own_in_all():
    assert sample_package.__all__ == [*ROOT_EXPORTS, *SAMPLE_EXPORTS]
    assert greenrobin_stocks.__all__[: len(ROOT_EXPORTS)] == ROOT_EXPORTS


def test_the_roots_all_is_its_own_then_each_slots_in_slot_order():
    # A slot whose merge line is missing still has its names bound by its star import, so
    # only this comparison sees them drop out of ``__all__`` and the reference page.
    slot_exports = [name for slot in SLOTS for name in slot.__all__]

    assert greenrobin_stocks.__all__ == [*ROOT_EXPORTS, *slot_exports]


# A duplicate or a 3.4.16 export fails naming it


def export_groups(
    sample: dict[str, object],
) -> list[tuple[str, Mapping[str, object], Sequence[str]]]:
    return [
        ("greenrobin_stocks", vars(greenrobin_stocks), ROOT_EXPORTS),
        *((slot.__name__, vars(slot), slot.__all__) for slot in SLOTS),
        ("tests.sample", sample, list(sample)),
    ]


@pytest.mark.parametrize(
    ("name", "message"),
    [
        ("Client", "'Client' is exported twice, by greenrobin_stocks and by tests.sample"),
        ("login", "tests.sample exports 'login', a 3.4.16 name"),
    ],
)
def test_a_sample_export_already_exported_or_removed_fails_naming_it(name: str, message: str):
    with pytest.raises(TypeError, match=message):
        check_exports(export_groups({name: sample_area.SampleKind}))


def test_the_shipped_slot_exports_pass_the_export_check():
    check_exports(export_groups({"SampleKind": sample_area.SampleKind}))


# Construction hooks, once each in slot order, and the clients' docstring sections


@pytest.mark.parametrize("cls", [greenrobin_stocks.Client, greenrobin_stocks.AsyncClient])
def test_each_slot_hook_runs_once_in_slot_order(
    cls: type[greenrobin_stocks.Client | greenrobin_stocks.AsyncClient],
    monkeypatch: pytest.MonkeyPatch,
):
    calls: list[tuple[str, ClientState, object, dict[str, object]]] = []

    def recorder(slot: ModuleType) -> object:
        def record(state: ClientState, *args: object, **settings: object) -> None:
            calls.append((slot.__name__.rsplit(".", 1)[1], state, args, settings))

        return record

    for slot in SLOTS:
        monkeypatch.setattr(slot, "construct", recorder(slot))

    client = cls(timeout=5)

    assert [name for name, _, _, _ in calls] == SLOT_ORDER
    assert all(state is client._state for _, state, _, _ in calls)
    assert [args for _, _, args, _ in calls] == [(5,), *([()] * (len(SLOT_ORDER) - 1))]
    assert calls[0][3] == {"max_retries": _request.MAX_RETRIES}


def test_a_later_slot_hook_failing_closes_the_clients_own_httpx2_client(
    monkeypatch: pytest.MonkeyPatch,
):
    states: list[ClientState] = []

    def refuse(state: ClientState) -> None:
        states.append(state)
        raise ValueError("refused by the last slot")

    monkeypatch.setattr(SLOTS[-1], "construct", refuse)

    with pytest.raises(ValueError, match="refused by the last slot"):
        greenrobin_stocks.Client()
    [state] = states
    assert state.http.is_closed


def test_the_client_doc_joins_the_non_empty_sections_in_order():
    assert client_doc(["First.", "", "Second.\n\nStill second.", ""]) == (
        "First.\n\nSecond.\n\nStill second."
    )
    assert client_doc(["", ""]) == ""


def test_an_indented_docstring_is_dedented_before_its_sections_are_added():
    class StandIn:
        pass

    StandIn.__doc__ = "Summary.\n\n    Body.\n\n    {client_doc}\n    "

    complete_doc(StandIn, client_doc="First.\n\nSecond.")

    assert StandIn.__doc__ == "Summary.\n\nBody.\n\nFirst.\n\nSecond."


def test_an_empty_section_leaves_no_trailing_blank_line():
    class StandIn:
        pass

    StandIn.__doc__ = "Summary.\n\n    Body.\n\n    {client_doc}\n    "

    complete_doc(StandIn, client_doc="")

    assert StandIn.__doc__ == "Summary.\n\nBody."


def test_the_docstrings_carry_every_slots_section_in_slot_order(monkeypatch: pytest.MonkeyPatch):
    sections = {
        _request: "Request section.",
        SLOTS[1]: "Models section.",
        SLOTS[-1]: "IPO section.\n\nIts second paragraph.",
    }
    for slot in SLOTS:
        monkeypatch.setattr(slot, "CLIENT_DOC", "")
    for slot, section in sections.items():
        monkeypatch.setattr(slot, "CLIENT_DOC", section)

    module = fresh_clients_module()

    for cls in (module.Client, module.AsyncClient):
        doc = inspect.getdoc(cls) or ""
        assert doc.endswith(
            "Request section.\n\nModels section.\n\nIPO section.\n\nIts second paragraph."
        )
        assert "{" not in doc
        assert "\n    " not in doc


def test_the_shipped_docstrings_contain_every_slots_section():
    for cls in (_clients.Client, _clients.AsyncClient):
        assert all(slot.CLIENT_DOC in (cls.__doc__ or "") for slot in SLOTS)
