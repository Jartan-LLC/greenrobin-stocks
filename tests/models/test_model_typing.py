# pyright: reportUnnecessaryTypeIgnoreComment=true
"""AC-001-8: strict type checking sees each declared field's type with ``None``.

``make check`` runs pyright over this file. The rule enabled above makes an ignore that
suppresses nothing an error, so if pyright stopped reporting the mismatched annotation
below, it would fail on that ignore.
"""

from collections.abc import Mapping
from typing import Any, assert_type

import pytest

from greenrobin_stocks._models.base import Model, build, text_field
from tests.models.samples import SampleExecution, SampleOrder

pytestmark = pytest.mark.unit


class SampleMismatch(Model):
    symbol: int | None = text_field()  # pyright: ignore[reportAssignmentType]


PAYLOAD: dict[str, object] = {
    "symbol": "ABCD",
    "execution": {"symbol": "ABCD"},
    "executions": [{"side": "buy"}],
}


def test_build_returns_the_model_class_it_was_given():
    order = assert_type(build(SampleOrder, PAYLOAD), SampleOrder)

    assert type(order) is SampleOrder


def test_each_field_has_its_kinds_type_with_none():
    order = build(SampleOrder, PAYLOAD)

    symbol = assert_type(order.symbol, str | None)
    execution = assert_type(order.execution, SampleExecution | None)
    executions = assert_type(order.executions, list[SampleExecution] | None)
    raw = assert_type(order.raw, Mapping[str, Any])

    assert symbol == "ABCD"
    assert execution is not None
    assert execution.symbol == "ABCD"
    assert executions is not None
    assert [item.side for item in executions] == ["buy"]
    assert raw is PAYLOAD


def test_the_mismatched_annotation_still_reads_text_at_run_time():
    assert build(SampleMismatch, {"symbol": "ABCD"}).symbol == "ABCD"
