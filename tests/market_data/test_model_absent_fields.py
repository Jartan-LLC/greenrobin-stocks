"""The market-data models whose docstrings say every field reads ``None`` for ``""`` and ``null``.

Each model is built from a payload that holds every declared key with the one value, so a
field kind that read either value as anything but ``None`` would fail its model here.
"""

import pytest

from greenrobin_stocks import (
    EarningsCall,
    EarningsEps,
    EarningsReport,
    EquityOptionsExtendedHours,
    IndexOptionsExtendedHours,
    Market,
    MarketHours,
    Mover,
    MoverPriceMovement,
    Pricebook,
    PricebookLevel,
    PricebookPrice,
)
from greenrobin_stocks._models.base import Model, build, declared_fields
from greenrobin_stocks._models.model import declared_keys

pytestmark = pytest.mark.unit

MODELS = [
    Market,
    MarketHours,
    IndexOptionsExtendedHours,
    EquityOptionsExtendedHours,
    Mover,
    MoverPriceMovement,
    PricebookPrice,
    PricebookLevel,
    Pricebook,
    EarningsEps,
    EarningsReport,
    EarningsCall,
]


@pytest.mark.parametrize("value", ["", None], ids=["empty", "null"])
@pytest.mark.parametrize("model", MODELS, ids=lambda model: model.__name__)
def test_every_declared_field_reads_none(model: type[Model], value: str | None):
    # GIVEN a payload holding every key the model reads, each sent as the value
    keys = declared_keys(model)
    assert keys, f"{model.__name__} declares no field"
    payload = dict.fromkeys(keys, value)

    # WHEN the model is built from it
    built = build(model, payload)

    # THEN every declared field reads None
    read = {name: getattr(built, name) for name in declared_fields(model)}
    assert read == dict.fromkeys(declared_fields(model))
