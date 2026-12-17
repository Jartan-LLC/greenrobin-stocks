"""A sample order model and its value fields, shared by the value-field tests."""

import datetime
import enum
from fractions import Fraction

from greenrobin_stocks._models.base import (
    boolean_field,
    converted_field,
    date_field,
    id_field,
    state_field,
    timestamp_field,
)
from tests.models import samples


class SampleOrderState(enum.Enum):
    FILLED = "filled"
    CANCELLED = "cancelled"


def parse_ratio(value: str) -> Fraction:
    """A sample area conversion; ``Fraction``'s own error quotes the value it rejects."""
    return Fraction(value)


class SampleOrder(samples.SampleOrder):
    id: str | None = id_field()
    state: SampleOrderState | None = state_field(SampleOrderState)
    cancelled: bool | None = boolean_field()
    date: datetime.date | None = date_field()
    created_at: datetime.datetime | None = timestamp_field()
    ratio: Fraction | None = converted_field(parse_ratio, "a ratio such as 3/4")


ID = "0f8fad5b-d9cb-469f-a165-70867728950e"
