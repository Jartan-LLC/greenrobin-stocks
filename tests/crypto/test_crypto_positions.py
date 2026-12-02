"""Crypto positions (#74): every position, or only those still held, as models.

Every request in these cases is answered by the suite mock, which fails a case that sends
one it has no reply for.
"""

from collections.abc import Callable
from datetime import UTC, datetime, timedelta, timezone
from decimal import Decimal
from typing import Any

import pytest

from greenrobin_stocks import (
    Client,
    CryptoCurrency,
    CryptoPosition,
    RequestRefusedError,
)
from tests.conftest import HttpMock
from tests.crypto.support import (
    ACCOUNT_ID,
    ACCOUNTS_URL,
    CURRENCY_ID,
    HOLDINGS_URL,
    PAGE_FAILURES,
    Failure,
    assert_not_logged_instead,
    fixture,
    next_link,
    on_client,
    page,
    position,
    register_crypto_account,
    register_pages,
    sent_query,
    sent_requests,
    watch_logs,
)

pytestmark = pytest.mark.unit

# The crypto account listing, which every read here sends first.
LISTING = ("GET", ACCOUNTS_URL)


@pytest.fixture(autouse=True)
def one_crypto_account(http: HttpMock) -> None:
    """The login's one crypto account, in the listing every crypto read here reads first."""
    register_crypto_account(http)


ALL: dict[str, str] = {}
NONZERO = {"nonzero": "true"}
QUANTITIES = ("quantity", "quantity_available", "quantity_held_for_buy", "quantity_held_for_sell")

Reader = tuple[Callable[[Client], Any], dict[str, str]]
READERS: list[Any] = [
    pytest.param((on_client(lambda c: c.get_crypto_positions()), ALL), id="get_crypto_positions"),
    pytest.param(
        (on_client(lambda c: c.get_open_crypto_positions()), NONZERO),
        id="get_open_crypto_positions",
    ),
]


# Positions read as models


def test_positions_read_as_models(client: Client, http: HttpMock):
    sent = [
        position("1.5"),
        position("0.000000000000000001", id="b0b00000-0000-4000-8000-000000000006"),
    ]
    http.get(HOLDINGS_URL, query=ALL, json=page(*sent))

    positions = client.get_crypto_positions()

    assert len(positions) == 2
    first = positions[0]
    assert isinstance(first, CryptoPosition)
    assert [p.raw for p in positions] == sent
    for name in QUANTITIES:
        value = getattr(first, name)
        assert isinstance(value, Decimal)
        assert value == Decimal(sent[0][name])
    assert positions[1].quantity == Decimal("0.000000000000000001")
    assert first.id == sent[0]["id"]
    assert first.account_id == ACCOUNT_ID
    assert isinstance(first.currency, CryptoCurrency)
    assert first.currency.id == CURRENCY_ID
    assert first.currency.code == "DOGE"
    assert first.currency.raw == sent[0]["currency"]
    assert first.created_at == datetime(2026, 1, 2, 3, 4, 5, tzinfo=timezone(timedelta(hours=-4)))
    assert first.updated_at == datetime(2026, 2, 3, 4, 5, 6, tzinfo=UTC)
    assert sent_requests(http) == [LISTING, ("GET", HOLDINGS_URL)]


# No holdings read []


@pytest.mark.parametrize("reader", READERS)
def test_no_holdings_read_an_empty_list(client: Client, http: HttpMock, reader: Reader):
    call, query = reader
    http.get(HOLDINGS_URL, query=query, json=fixture("get_crypto_positions"))

    assert call(client) == []


# The positions of every page; any failing page raises, never a partial list


@pytest.mark.parametrize("reader", READERS)
def test_the_positions_of_every_page_are_read(client: Client, http: HttpMock, reader: Reader):
    call, query = reader
    sent = [position(f"{n}.5", id=f"b0b00000-0000-4000-8000-00000000000{n}") for n in range(1, 6)]
    register_pages(http, HOLDINGS_URL, sent, per_page=2, query=query)

    positions = call(client)

    assert [p.raw for p in positions] == sent
    assert len(http.calls) == 4


@pytest.mark.parametrize("reader", READERS)
@pytest.mark.parametrize("failure", PAGE_FAILURES)
def test_a_failing_first_page_raises(
    client: Client,
    http: HttpMock,
    caplog: pytest.LogCaptureFixture,
    reader: Reader,
    failure: Failure,
):
    call, query = reader
    reply, expected = failure
    watch_logs(caplog)
    http.get(HOLDINGS_URL, query=query, **reply)

    with pytest.raises(expected):
        call(client)

    assert_not_logged_instead(caplog)


@pytest.mark.parametrize("reader", READERS)
def test_a_failing_later_page_raises(client: Client, http: HttpMock, reader: Reader):
    call, query = reader
    second = next_link(HOLDINGS_URL, query, 1)
    http.get(HOLDINGS_URL, query=query, json={"next": second, "results": [position("1")]})
    http.get(second, status=500)

    with pytest.raises(RequestRefusedError):
        call(client)

    assert len(http.calls) == 3


# Open positions ask with nonzero=true and keep only a non-zero quantity


def holdings_with_zero_and_absent() -> list[dict[str, Any]]:
    return [
        position("0.000000000000000000", id="b0b00000-0000-4000-8000-000000000007"),
        position("12.5", id="b0b00000-0000-4000-8000-000000000008"),
        position(None, id="b0b00000-0000-4000-8000-000000000009"),
    ]


def test_open_positions_keep_only_a_non_zero_quantity(client: Client, http: HttpMock):
    http.get(HOLDINGS_URL, query=NONZERO, json=page(*holdings_with_zero_and_absent()))

    positions = client.get_open_crypto_positions()

    assert sent_query(http) == NONZERO
    assert [p.quantity for p in positions] == [Decimal("12.5")]
    assert positions[0].id == "b0b00000-0000-4000-8000-000000000008"


def test_all_positions_keep_zero_and_absent_quantities(client: Client, http: HttpMock):
    http.get(HOLDINGS_URL, query=ALL, json=page(*holdings_with_zero_and_absent()))

    positions = client.get_crypto_positions()

    assert sent_query(http) == {}
    assert [p.quantity for p in positions] == [Decimal(0), Decimal("12.5"), None]


def test_open_positions_keep_robinhoods_order(client: Client, http: HttpMock):
    sent = [
        position(q, id=f"b0b00000-0000-4000-8000-00000000001{n}")
        for n, q in enumerate(["3", "0", "-1", "2"])
    ]
    http.get(HOLDINGS_URL, query=NONZERO, json=page(*sent))

    assert [p.quantity for p in client.get_open_crypto_positions()] == [
        Decimal(3),
        Decimal(-1),
        Decimal(2),
    ]
