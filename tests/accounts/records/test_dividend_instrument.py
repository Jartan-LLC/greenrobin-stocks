"""``get_dividends_by_instrument`` checks ``instrument`` before anything else.

``instrument`` is the instrument URL a ``Dividend`` names: a value that isn't a ``str`` raises
``TypeError``, and one that isn't an https instrument URL on Robinhood's hosts ``ValueError``,
each naming the argument and not the value, before ``dividend_data`` is read. Every case runs
on ``Client`` and ``AsyncClient`` through the harness.
"""

from collections.abc import Iterator
from decimal import Decimal
from typing import Any

import pytest

from greenrobin_stocks import AsyncClient, Client, Dividend
from greenrobin_stocks._models.base import build
from tests.accounts.records.support import dividends
from tests.conftest import HttpMock
from tests.docstring_raises import raised

pytestmark = pytest.mark.unit

INSTRUMENT_ID = "0f6b4a5e-1c2d-4e3f-8a9b-0c1d2e3f4a5b"
NOT_STR = [pytest.param(5, id="int"), pytest.param(None, id="none")]
NOT_AN_INSTRUMENT_URL = [
    pytest.param("AAPL", id="symbol"),
    pytest.param(f"http://api.robinhood.com/instruments/{INSTRUMENT_ID}/", id="http"),
    pytest.param(f"https://example.com/instruments/{INSTRUMENT_ID}/", id="other-host"),
    pytest.param(f"https://api.robinhood.com/positions/{INSTRUMENT_ID}/", id="other-path"),
]
# A dividend_data check_dividend_data refuses with TypeError: reaching it fails the case.
UNREAD = 5


def models(entries: list[dict[str, Any]]) -> list[Dividend]:
    return [build(Dividend, entry) for entry in entries]


def unread_dividends() -> Iterator[Dividend]:
    """An iterator of the captured dividends, which shows whether it was read."""
    return iter(models(dividends()))


@pytest.mark.parametrize("instrument", NOT_STR)
def test_an_instrument_that_isnt_a_str_raises_type_error_before_the_data_is_read(
    client: Client, http: HttpMock, instrument: Any
):
    with pytest.raises(TypeError) as raised_error:
        client.get_dividends_by_instrument(instrument, UNREAD)  # pyright: ignore[reportArgumentType]

    assert str(raised_error.value) == f"instrument must be a str, not {type(instrument).__name__}"
    assert http.calls == []


@pytest.mark.parametrize("instrument", NOT_AN_INSTRUMENT_URL)
def test_an_instrument_that_isnt_an_instrument_url_raises_value_error_before_the_data_is_read(
    client: Client, http: HttpMock, instrument: str
):
    with pytest.raises(ValueError, match=r"^instrument (must|is) ") as raised_error:
        client.get_dividends_by_instrument(instrument, UNREAD)  # pyright: ignore[reportArgumentType]

    assert instrument not in str(raised_error.value)
    assert INSTRUMENT_ID not in str(raised_error.value)
    assert http.calls == []


@pytest.mark.parametrize("instrument", NOT_AN_INSTRUMENT_URL)
def test_a_refused_instrument_leaves_an_iterator_unread(
    client: Client, http: HttpMock, instrument: str
):
    data = unread_dividends()

    with pytest.raises(ValueError, match=r"^instrument "):
        client.get_dividends_by_instrument(instrument, data)

    assert len(list(data)) == len(dividends())
    assert http.calls == []


def test_a_dividends_instrument_url_summarizes_as_before(client: Client, http: HttpMock):
    instrument = dividends()[1]["instrument"]

    summary = client.get_dividends_by_instrument(instrument, unread_dividends())

    assert summary is not None
    assert summary.amount_paid_to_date == Decimal("0.12")
    assert http.calls == []


@pytest.mark.parametrize("cls", [Client, AsyncClient])
def test_the_raises_name_both_argument_errors(cls: type[Client | AsyncClient]):
    assert {TypeError, ValueError} <= raised(cls.get_dividends_by_instrument)
