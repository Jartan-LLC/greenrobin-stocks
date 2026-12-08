"""Passing, failing and skipped sample cases, every one carrying planted values.

The passing cases return this module's own models, a list of them, a mapping keyed by
planted keys and a value read from another case. The failing cases are a real
``get_markets`` refused with a planted body, an assertion with a planted message and
compared value, and a planted field that can't be read. One passing case writes, logs and
warns planted text. One case is skipped by its ``skip_on`` class, and one reads an empty
source.
"""

import logging
import sys
import warnings
from decimal import Decimal
from typing import Final, cast

from greenrobin_stocks._market_data._markets.urls import MARKETS
from greenrobin_stocks._models.base import Model, build, number_field, text_field
from tests.conftest import HttpMock
from tests.integration.registry import CaseContext, ReadCase, Registry

PLANTED_SYMBOL: Final = "sym-Wq4Zr"
PLANTED_PRICE: Final = "7351.4682"
PLANTED_UNDECLARED: Final = "und-Lc9Ve"
PLANTED_KEY: Final = "key-Ty3Bn"
PLANTED_OTHER_KEY: Final = "key-Ga6Pu"
PLANTED_BODY: Final = "body-Ks2Hm"
PLANTED_MESSAGE: Final = "msg-Rd8Jx"
PLANTED_COMPARED: Final = "cmp-Fo5Ny"
PLANTED_UNREADABLE: Final = "bad-Xe7Qs"
PLANTED_NOISE: Final = "noise-Uv1Wa"
PLANTED: Final = (
    PLANTED_SYMBOL,
    PLANTED_PRICE,
    PLANTED_UNDECLARED,
    PLANTED_KEY,
    PLANTED_OTHER_KEY,
    PLANTED_BODY,
    PLANTED_MESSAGE,
    PLANTED_COMPARED,
    PLANTED_UNREADABLE,
    PLANTED_NOISE,
)

_LOGGER = logging.getLogger(__name__)


class SampleQuote(Model):
    """A model of this scenario's own."""

    symbol: str | None = text_field()
    price: Decimal | None = number_field()


class SampleUnavailableError(Exception):
    """Raised by the case its ``skip_on`` skips."""


def _quote(**payload: object) -> SampleQuote:
    return build(SampleQuote, {**payload, "undeclared": PLANTED_UNDECLARED})


def _model(_context: CaseContext) -> SampleQuote:
    return _quote(symbol=PLANTED_SYMBOL, price=PLANTED_PRICE)


def _list(_context: CaseContext) -> list[SampleQuote]:
    return [_quote(symbol=PLANTED_SYMBOL), _quote(price=PLANTED_PRICE)]


def _mapping(_context: CaseContext) -> dict[str, object]:
    return {PLANTED_KEY: _quote(price=PLANTED_PRICE), PLANTED_OTHER_KEY: [_quote(symbol="")]}


def _sourced(context: CaseContext) -> SampleQuote:
    return cast("list[SampleQuote]", context.source_value)[0]


def _markets(context: CaseContext) -> object:
    return context.client.get_markets()


def _assertion(_context: CaseContext) -> None:
    received = PLANTED_COMPARED
    assert received == PLANTED_SYMBOL, PLANTED_MESSAGE


def _unreadable(_context: CaseContext) -> SampleQuote:
    return _quote(price=PLANTED_UNREADABLE)


def _noisy(_context: CaseContext) -> list[SampleQuote]:
    sys.stdout.write(PLANTED_NOISE + "\n")
    sys.stderr.write(PLANTED_NOISE + "\n")
    _LOGGER.warning(PLANTED_NOISE)
    warnings.warn(PLANTED_NOISE, UserWarning, stacklevel=1)
    return [_quote(symbol=PLANTED_SYMBOL)]


def _unavailable(_context: CaseContext) -> None:
    raise SampleUnavailableError(PLANTED_MESSAGE)


def _empty(_context: CaseContext) -> list[SampleQuote]:
    return []


def _never(_context: CaseContext) -> None:
    raise AssertionError(PLANTED_MESSAGE)


REGISTRY: Final = Registry(
    (
        ReadCase("get_sample_model", _model),
        ReadCase("get_sample_list", _list),
        ReadCase("get_sample_mapping", _mapping),
        ReadCase("get_sample_sourced", _sourced, source="get_sample_list"),
        ReadCase("get_markets", _markets),
        ReadCase("get_sample_assertion", _assertion),
        ReadCase("get_sample_unreadable", _unreadable),
        ReadCase("get_sample_noisy", _noisy),
        ReadCase("get_sample_unavailable", _unavailable, skip_on=(SampleUnavailableError,)),
        ReadCase("get_sample_empty", _empty),
        ReadCase("get_sample_from_empty", _never, source="get_sample_empty"),
    ),
    (),
)


def replies(http: HttpMock) -> None:
    """Refuse the markets read with a planted body."""
    http.get(MARKETS, status=400, json={"detail": PLANTED_BODY})
