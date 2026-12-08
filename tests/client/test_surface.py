"""The whole-surface test: every public callable against the convention, and parity.

``test_public_surface`` reads the package's exports and the two clients when it runs, so a
method, model or exception an area adds later is checked with no edit here. The other tests
run the same two functions on the samples of ``tests.client.surface_samples``, each of which
breaks one thing, and assert the failure names it.
"""

import pytest

import greenrobin_stocks
from tests.client import surface, surface_samples
from tests.client.surface import assert_convention, assert_parity, package_owned
from tests.client.surface_samples import (
    InitAsync,
    InitSync,
    SampleDecodeError,
    SampleInstrument,
    SampleOrder,
)

pytestmark = pytest.mark.unit


def owned_or_sample(cls: type) -> bool:
    return package_owned(cls) or cls.__module__ == surface_samples.__name__


def recorded_by_the_checker(
    monkeypatch: pytest.MonkeyPatch, classes: list[type], owned: surface.Owned
) -> list[str]:
    """The qualnames of the callables ``assert_convention`` hands to the checker."""
    received: list[str] = []

    def stand_in(obj: object) -> None:
        received.append(getattr(obj, "__qualname__", repr(obj)))

    monkeypatch.setattr(surface, "assert_follows_convention", stand_in)
    assert_convention(classes, owned=owned)
    return received


def exported_package_classes() -> list[type]:
    exported = [getattr(greenrobin_stocks, name) for name in greenrobin_stocks.__all__]
    return [value for value in exported if isinstance(value, type) and package_owned(value)]


# The package passes


def test_public_surface():
    classes = exported_package_classes()

    assert_convention(classes, owned=package_owned)
    assert_parity(greenrobin_stocks.Client, greenrobin_stocks.AsyncClient)


def test_the_surface_includes_the_clients_and_the_exceptions():
    assert {
        greenrobin_stocks.Client,
        greenrobin_stocks.AsyncClient,
        greenrobin_stocks.GreenrobinStocksError,
        greenrobin_stocks.LoginRequiredError,
    } <= set(exported_package_classes())


def test_the_clients_constructors_and_methods_reach_the_checker(monkeypatch: pytest.MonkeyPatch):
    clients: list[type] = [greenrobin_stocks.Client, greenrobin_stocks.AsyncClient]

    received = recorded_by_the_checker(monkeypatch, clients, package_owned)

    assert {"Client.__init__", "AsyncClient.__init__", "SyncCore.close", "AsyncCore.close"} <= set(
        received
    )


def test_package_owned_is_the_package_and_its_modules():
    assert package_owned(greenrobin_stocks.Client)
    assert package_owned(greenrobin_stocks.GreenrobinStocksError)
    assert not package_owned(Exception)
    assert not package_owned(SampleOrder)


# A contribution breaking a Checked rule, named on each client


def test_a_method_breaking_a2_is_named_on_each_client():
    client, async_client = surface_samples.A2_BREAK
    line = "A-2 Options are keyword-only: parameter 'span': has a default but is not keyword-only"

    with pytest.raises(AssertionError) as failure:
        assert_convention([client, async_client], owned=owned_or_sample)

    assert str(failure.value) == (
        f"Client.get_history: A2BreakSyncMethods.get_history\n{line}\n"
        f"AsyncClient.get_history: A2BreakAsyncMethods.get_history\n{line}"
    )


# An exported class's own __init__ and classmethod


def test_an_exported_class_whose_init_breaks_a2_is_named():
    with pytest.raises(AssertionError) as failure:
        assert_convention([SampleOrder], owned=owned_or_sample)

    assert str(failure.value) == (
        "SampleOrder.__init__: SampleOrder.__init__\n"
        "A-2 Options are keyword-only: parameter 'quantity': has a default but is not keyword-only"
    )


def test_an_exported_class_whose_classmethod_breaks_a2_is_named():
    with pytest.raises(AssertionError) as failure:
        assert_convention([SampleInstrument], owned=owned_or_sample)

    assert str(failure.value) == (
        "SampleInstrument.from_symbol: SampleInstrument.from_symbol\n"
        "A-2 Options are keyword-only: parameter 'exchange': has a default but is not keyword-only"
    )


# Private names and members from outside the package are not handed over


def test_private_methods_are_not_handed_to_the_checker(monkeypatch: pytest.MonkeyPatch):
    client, async_client = surface_samples.PRIVATE

    received = recorded_by_the_checker(monkeypatch, [client, async_client], owned_or_sample)
    # This test guards the private-method exclusion, not the shipped surface every area grows.
    received = [name for name in received if not name.startswith(("SyncMethods.", "AsyncMethods."))]

    assert sorted(received) == [
        "AsyncClient.__init__",
        "AsyncCore.close",
        "Client.__init__",
        "PrivateAsyncMethods.get_earnings",
        "PrivateSyncMethods.get_earnings",
        "SyncCore.close",
    ]


def test_an_exceptions_inherited_and_private_members_are_not_handed_over(
    monkeypatch: pytest.MonkeyPatch,
):
    received = recorded_by_the_checker(monkeypatch, [SampleDecodeError], owned_or_sample)

    assert received == ["SampleDecodeError.describe"]


def test_samples_whose_only_breaks_are_unchecked_members_pass():
    client, async_client = surface_samples.PRIVATE

    assert_convention([client, async_client, SampleDecodeError], owned=owned_or_sample)
    assert_parity(client, async_client)


# A method on one client only, named with the client lacking it


def test_a_method_on_one_client_only_is_named_with_the_client_lacking_it():
    client, async_client = surface_samples.ONE_SIDED

    with pytest.raises(AssertionError) as failure:
        assert_parity(client, async_client)

    assert str(failure.value) == (
        "Client and AsyncClient differ:\n"
        "get_movers: missing from Client\n"
        "get_watchlist: missing from AsyncClient"
    )


# One parameter differing, named with its method


@pytest.mark.parametrize(
    ("pair", "difference"),
    [
        pytest.param(
            surface_samples.NAME,
            "get_quote: parameter 1: 'symbol' on Client, 'ticker' on AsyncClient",
            id="name",
        ),
        pytest.param(
            surface_samples.ORDER,
            "get_price: parameter 1: 'symbol' on Client, 'side' on AsyncClient\n"
            "get_price: parameter 2: 'side' on Client, 'symbol' on AsyncClient",
            id="order",
        ),
        pytest.param(
            surface_samples.KIND,
            "get_ratings: parameter 'symbol': kind positional or keyword on Client, "
            "keyword-only on AsyncClient",
            id="kind",
        ),
        pytest.param(
            surface_samples.DEFAULT,
            "get_news: parameter 'limit': default 10 on Client, 20 on AsyncClient",
            id="default",
        ),
        pytest.param(
            surface_samples.ANNOTATION,
            "get_fundamentals: parameter 'symbol': annotation str on Client, "
            "str | None on AsyncClient",
            id="annotation",
        ),
    ],
)
def test_a_differing_parameter_is_named_with_its_method(
    pair: surface_samples.Pair, difference: str
):
    client, async_client = pair

    with pytest.raises(AssertionError) as failure:
        assert_parity(client, async_client)

    assert str(failure.value) == f"Client and AsyncClient differ:\n{difference}"


# Coroutine-ness, named with the method


@pytest.mark.parametrize(
    ("pair", "difference"),
    [
        pytest.param(
            surface_samples.COROUTINE_ON_SYNC,
            "get_splits: Client.get_splits is a coroutine function",
            id="coroutine-on-client",
        ),
        pytest.param(
            surface_samples.PLAIN_ON_ASYNC,
            "get_events: AsyncClient.get_events is not a coroutine function",
            id="plain-on-async-client",
        ),
    ],
)
def test_wrong_coroutine_ness_is_named_with_the_method(pair: surface_samples.Pair, difference: str):
    client, async_client = pair

    with pytest.raises(AssertionError) as failure:
        assert_parity(client, async_client)

    assert str(failure.value) == f"Client and AsyncClient differ:\n{difference}"


# The constructors may differ only in http_client's type


def test_constructors_differing_in_another_parameters_type_fail():
    with pytest.raises(AssertionError) as failure:
        assert_parity(InitSync, InitAsync)

    assert str(failure.value) == (
        "InitSync and InitAsync differ:\n"
        "__init__: parameter 'timeout': annotation float on InitSync, int on InitAsync"
    )
