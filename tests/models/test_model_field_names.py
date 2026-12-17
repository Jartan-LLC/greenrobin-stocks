"""Every exported model names its fields in snake_case, and no source file suppresses N815.

A field reads a payload key of another name through its class's ``keys``, so a camelCase key
needs no camelCase attribute. ``StockHistoricalSeries.InstrumentID`` is the one field kept
under Robinhood's key: renaming it is a public change no item of this release makes.
"""

import inspect
import re
from pathlib import Path

import pytest

import greenrobin_stocks
from greenrobin_stocks._models.base import Model, declared_fields

pytestmark = pytest.mark.unit

SRC = Path(greenrobin_stocks.__file__).parent

# N-1's pattern for a method name, which a field name follows too.
SNAKE_CASE = re.compile(r"[a-z][a-z0-9]*(_[a-z0-9]+)*")

KEPT = {("StockHistoricalSeries", "InstrumentID")}


def exported_models() -> list[type[Model]]:
    exported = (getattr(greenrobin_stocks, name) for name in greenrobin_stocks.__all__)
    return [cls for cls in exported if inspect.isclass(cls) and issubclass(cls, Model)]


def test_the_exported_models_are_found():
    assert {model.__name__ for model in exported_models()} >= {
        "FuturesContract",
        "EventContractOrderLeg",
        "StockHistoricalSeries",
    }


def test_every_exported_models_field_is_snake_case_but_the_kept_one():
    named = {
        (model.__name__, field)
        for model in exported_models()
        for field in declared_fields(model)
        if not SNAKE_CASE.fullmatch(field)
    }

    assert named == KEPT


def test_no_exported_model_declares_a_field_named_raw():
    assert [model.__name__ for model in exported_models() if "raw" in declared_fields(model)] == []


def test_no_source_file_suppresses_n815():
    suppressing = [
        path.relative_to(SRC).as_posix()
        for path in sorted(SRC.rglob("*.py"))
        if "noqa: N815" in path.read_text(encoding="utf-8")
    ]

    assert suppressing == []
