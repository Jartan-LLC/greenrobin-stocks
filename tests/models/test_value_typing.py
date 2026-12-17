# pyright: reportUnnecessaryTypeIgnoreComment=true
"""Strict type checking sees each value kind's type with ``None``.

``make check`` runs pyright over this file. The rule enabled above makes an ignore that
suppresses nothing an error, so if pyright stopped reporting the conversion whose result
type differs from its annotation below, it would fail on that ignore.
"""

import datetime
from decimal import Decimal
from fractions import Fraction
from typing import assert_type

import pytest

from greenrobin_stocks._models.base import Model, build, converted_field
from tests.models.value_fields_support import ID, SampleOrder, SampleOrderState, parse_ratio

pytestmark = pytest.mark.unit


class SampleMismatch(Model):
    ratio: Decimal | None = converted_field(parse_ratio, "a ratio")  # pyright: ignore[reportAssignmentType]


PAYLOAD: dict[str, object] = {
    "id": ID,
    "state": "filled",
    "cancelled": True,
    "date": "2026-11-16",
    "created_at": "2026-11-16T14:30:00Z",
    "ratio": "3/4",
}


def test_each_value_field_has_its_kinds_type_with_none():
    order = build(SampleOrder, PAYLOAD)

    id_ = assert_type(order.id, str | None)
    state = assert_type(order.state, SampleOrderState | None)
    cancelled = assert_type(order.cancelled, bool | None)
    date = assert_type(order.date, datetime.date | None)
    created_at = assert_type(order.created_at, datetime.datetime | None)
    ratio = assert_type(order.ratio, Fraction | None)

    assert id_ == ID
    assert state is SampleOrderState.FILLED
    assert cancelled is True
    assert date == datetime.date(2026, 11, 16)
    assert created_at == datetime.datetime(2026, 11, 16, 14, 30, tzinfo=datetime.UTC)
    assert ratio == Fraction(3, 4)


def test_the_mismatched_conversion_still_reads_its_result_at_run_time():
    assert build(SampleMismatch, {"ratio": "3/4"}).ratio == Fraction(3, 4)
