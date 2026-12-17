"""``OptionEvent`` is the option positions' own model, under its unchanged public name."""

import pickle

import pytest

import greenrobin_stocks
from greenrobin_stocks import _market_data, _options
from greenrobin_stocks._core.seam import defined_in
from greenrobin_stocks._market_data import _company
from greenrobin_stocks._models.base import build
from greenrobin_stocks._options import _positions
from tests.options.positions.fixtures import event

pytestmark = pytest.mark.unit


def test_the_positions_models_define_it():
    assert (
        defined_in(greenrobin_stocks.OptionEvent) == "greenrobin_stocks._options._positions.models"
    )


def test_the_options_slot_exports_it_and_market_data_doesnt():
    assert "OptionEvent" in _positions.__all__
    assert "OptionEvent" in _options.__all__
    assert "OptionEvent" not in _market_data.__all__
    assert "OptionEvent" not in _company.__all__


def test_the_root_name_is_the_positions_class():
    assert greenrobin_stocks.OptionEvent is _positions.OptionEvent


def test_a_built_event_survives_pickle():
    built = build(greenrobin_stocks.OptionEvent, event())

    restored = pickle.loads(pickle.dumps(built))  # noqa: S301 -- our own bytes

    # A model equals only itself, so the round trip compares what it holds.
    assert type(restored) is greenrobin_stocks.OptionEvent
    assert (restored.account, restored.type) == (event()["account"], "assignment")
    assert restored.raw == event()
