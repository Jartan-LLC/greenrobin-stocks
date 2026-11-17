# pyright: reportUnnecessaryTypeIgnoreComment=true
"""AC-002-5: strict type checking sees a number field as ``Decimal | None`` and a count as
``int | None``.

``make check`` runs pyright over this file. The rule enabled above makes an ignore that
suppresses nothing an error, so if pyright stopped reporting the mismatched annotation
below, it would fail on that ignore.
"""

from decimal import Decimal
from typing import assert_type

import pytest

from greenrobin_stocks._models.base import Model, build, count_field, number_field

pytestmark = pytest.mark.unit


class SampleQuantities(Model):
    price: Decimal | None = number_field()
    volume: int | None = count_field()


class SampleMismatch(Model):
    price: int | None = number_field()  # pyright: ignore[reportAssignmentType]


def test_a_number_is_typed_decimal_and_a_count_int_with_none():
    quantities = build(SampleQuantities, {"price": "1.50", "volume": "3.000000"})

    price = assert_type(quantities.price, Decimal | None)
    volume = assert_type(quantities.volume, int | None)

    assert price == Decimal("1.50")
    assert volume == 3


def test_the_mismatched_annotation_still_reads_a_decimal_at_run_time():
    assert build(SampleMismatch, {"price": "1.50"}).price == Decimal("1.50")
