"""The three tax-lot open dates read as ``datetime.date``, and another form is refused.

Each read case runs on ``Client`` and ``AsyncClient`` through the harness, with the lot built
by ``get_tax_lots``, ``get_selected_tax_lots`` or ``get_closed_tax_lots``.
"""

import datetime
import typing
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

import pytest

from greenrobin_stocks import (
    Client,
    ClosedTaxLot,
    SelectedTaxLot,
    TaxLot,
    UnreadableFieldError,
)
from greenrobin_stocks._models.base import Model
from tests.accounts.records.lot_support import (
    OPEN_LOT_QUERY,
    ORDER_ID,
    SYMBOL,
    answer_instrument,
    answer_positions,
    closed_lot,
    open_lot,
    open_lots_url,
    order_lot_query,
    order_lots_url,
    selected_lot,
)
from tests.accounts.records.support import FIRST, SECOND, accounts, answer_listing, answer_pages
from tests.conftest import HttpMock

pytestmark = pytest.mark.unit


@dataclass(frozen=True)
class DateRead:
    """One lot read and the open-date field its model declares."""

    model: type[Model]
    field: str
    entry: Callable[[], dict[str, Any]]
    read: Callable[[Client, HttpMock, dict[str, Any]], list[Any]]

    def answer(self, value: str | None) -> dict[str, Any]:
        """The read's synthetic lot with its open date set to ``value``."""
        return {**self.entry(), self.field: value}


def _read_open(client: Client, http: HttpMock, entry: dict[str, Any]) -> list[Any]:
    answer_listing(http, accounts())
    answer_positions(http, FIRST)
    answer_instrument(http)
    answer_pages(http, open_lots_url(FIRST), [entry], **OPEN_LOT_QUERY)
    return client.get_tax_lots(SYMBOL, account_number=FIRST)


def _read_order(kind: str) -> Callable[[Client, HttpMock, dict[str, Any]], list[Any]]:
    def read(client: Client, http: HttpMock, entry: dict[str, Any]) -> list[Any]:
        answer_listing(http, accounts())
        answer_pages(http, order_lots_url(kind), [entry], **order_lot_query(SECOND))
        method = client.get_selected_tax_lots if kind == "selected" else client.get_closed_tax_lots
        return list(method(ORDER_ID, account_number=SECOND))

    return read


READS = {
    "open": DateRead(TaxLot, "open_date", lambda: open_lot(1), _read_open),
    "selected": DateRead(
        SelectedTaxLot,
        "tax_lot_open_date",
        lambda: selected_lot(1, SECOND),
        _read_order("selected"),
    ),
    "closed": DateRead(
        ClosedTaxLot, "open_date", lambda: closed_lot(1, SECOND), _read_order("closed")
    ),
}
READ_IDS = list(READS)

OTHER_FORMS = [
    pytest.param("2026-01-02T00:00:00Z", id="timestamp"),
    pytest.param("01/02/2026", id="us-order"),
    pytest.param("2026-02-30", id="no-such-day"),
]


@pytest.mark.parametrize("kind", READ_IDS)
def test_the_open_date_is_annotated_a_date_or_none(kind: str):
    lots = READS[kind]

    assert typing.get_type_hints(lots.model)[lots.field] == datetime.date | None


@pytest.mark.parametrize("kind", READ_IDS)
def test_a_year_month_day_open_date_reads_as_a_date_and_stays_text_in_raw(
    kind: str, client: Client, http: HttpMock
):
    lots = READS[kind]

    [lot] = lots.read(client, http, lots.answer("2026-01-02"))

    assert isinstance(lot, lots.model)
    assert type(getattr(lot, lots.field)) is datetime.date
    assert getattr(lot, lots.field) == datetime.date(2026, 1, 2)
    assert lot.raw[lots.field] == "2026-01-02"


@pytest.mark.parametrize("value", [None, ""], ids=["null", "empty"])
@pytest.mark.parametrize("kind", READ_IDS)
def test_a_null_or_empty_open_date_reads_none(
    kind: str, value: str | None, client: Client, http: HttpMock
):
    lots = READS[kind]

    [lot] = lots.read(client, http, lots.answer(value))

    assert getattr(lot, lots.field) is None


@pytest.mark.parametrize("value", OTHER_FORMS)
@pytest.mark.parametrize("kind", READ_IDS)
def test_an_open_date_in_another_form_raises_naming_the_field_not_the_value(
    kind: str, value: str, client: Client, http: HttpMock
):
    lots = READS[kind]

    with pytest.raises(UnreadableFieldError) as raised:
        lots.read(client, http, lots.answer(value))

    message = str(raised.value)
    assert message.startswith(f"{lots.model.__name__}.{lots.field}: ")
    assert value not in message
