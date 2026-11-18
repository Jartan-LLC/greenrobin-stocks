"""The drift check's offline scenario: answers of every shape, each carrying planted values.

Its models are this scenario's own. The passing cases return one model, a list of models, a
mapping keyed by planted keys, a composite holding models, an empty list and a count; their
payloads carry planted values in declared fields, in fields the models don't declare (objects
and lists among them) and in nested models. One case is skipped by its ``skip_on`` class, a
real ``get_markets`` is refused with a planted body, and one case raises
``FullLoginRequiredError`` from a planted refusal. The child runs select among them with
``PASS_RUN``, ``FAIL_RUN`` and ``STOP_RUN``, each passed after the drift plugin's selection.
"""

from dataclasses import dataclass
from decimal import Decimal
from typing import Final, NoReturn

from greenrobin_stocks import FullLoginRequiredError, RequestRefusedError
from greenrobin_stocks._market_data._markets.urls import MARKETS
from greenrobin_stocks._models.base import (
    Model,
    build,
    model_field,
    model_list_field,
    number_field,
    text_field,
)
from tests.conftest import HttpMock
from tests.integration.registry import CaseContext, ReadCase, Registry

PLANTED_LABEL: Final = "lbl-Xq3Rv"
PLANTED_PRICE: Final = "6293.5170"
PLANTED_NAME: Final = "nam-Kd8Wp"
PLANTED_KIND: Final = "knd-Tz2Lh"
PLANTED_PROMO: Final = "prm-Gc5Ny"
PLANTED_BADGE: Final = "bdg-Ow7Ej"
PLANTED_TAG: Final = "tag-Vb1Sm"
PLANTED_GRADE: Final = "grd-Mu4Qa"
PLANTED_FLAVOUR: Final = "flv-Ir9Dk"
PLANTED_MEMO: Final = "mem-Hl6Zx"
PLANTED_KEY: Final = "key-Ef3Rc"
PLANTED_OTHER_KEY: Final = "key-Wn8Bt"
PLANTED_BODY: Final = "body-Jp2Yv"
PLANTED_MESSAGE: Final = "msg-Sa7Gu"
PLANTED: Final = (
    PLANTED_LABEL,
    PLANTED_PRICE,
    PLANTED_NAME,
    PLANTED_KIND,
    PLANTED_PROMO,
    PLANTED_BADGE,
    PLANTED_TAG,
    PLANTED_GRADE,
    PLANTED_FLAVOUR,
    PLANTED_MEMO,
    PLANTED_KEY,
    PLANTED_OTHER_KEY,
    PLANTED_BODY,
    PLANTED_MESSAGE,
)

ROW_METHOD: Final = "get_drift_row"
ROWS_METHOD: Final = "get_drift_rows"
BY_KEY_METHOD: Final = "get_drift_by_key"
PAIR_METHOD: Final = "get_drift_pair"
EMPTY_METHOD: Final = "get_drift_empty"
COUNT_METHOD: Final = "get_drift_count"
SKIPPED_METHOD: Final = "get_drift_skipped"
FAILING_METHOD: Final = "get_markets"
STOP_METHOD: Final = "get_drift_stop"

PASS_RUN: Final = ("-v", "-k", f"not {FAILING_METHOD} and not {STOP_METHOD}")
FAIL_RUN: Final = ("-k", f"not {STOP_METHOD}")
STOP_RUN: Final = ("-k", f"{PAIR_METHOD} or {STOP_METHOD}")


class DriftLeaf(Model):
    """A nested model of this scenario's own."""

    name: str | None = text_field()
    kind: str | None = text_field()


class DriftRow(Model):
    """A model of this scenario's own, with a nested model and a list of models."""

    label: str | None = text_field()
    price: Decimal | None = number_field()
    leaf: DriftLeaf | None = model_field(DriftLeaf)
    leaves: list[DriftLeaf] | None = model_list_field(DriftLeaf)


@dataclass(frozen=True)
class DriftPair:
    """A composite: a non-model dataclass holding models."""

    row: DriftRow
    leaf: DriftLeaf


class DriftSkipError(Exception):
    """Raised by the case its ``skip_on`` skips."""


def _row(_context: CaseContext) -> DriftRow:
    # promo is undeclared and holds an object; price is sent null; leaves is absent.
    return build(
        DriftRow,
        {
            "label": PLANTED_LABEL,
            "price": None,
            "leaf": {"name": PLANTED_NAME, "kind": PLANTED_KIND, "badge": PLANTED_BADGE},
            "promo": {"code": PLANTED_PROMO},
        },
    )


def _rows(_context: CaseContext) -> list[DriftRow]:
    # label is in one item only, price only as "", leaf in none; tags is an undeclared list.
    return [
        build(
            DriftRow,
            {
                "label": PLANTED_LABEL,
                "price": "",
                "leaves": [{"name": PLANTED_NAME, "grade": PLANTED_GRADE}, {"kind": PLANTED_KIND}],
                "tags": [PLANTED_TAG],
            },
        ),
        build(DriftRow, {"leaves": []}),
    ]


def _by_key(_context: CaseContext) -> dict[str, object]:
    return {
        PLANTED_KEY: build(DriftLeaf, {"name": PLANTED_NAME, "kind": PLANTED_KIND}),
        PLANTED_OTHER_KEY: [build(DriftLeaf, {"name": PLANTED_NAME, "flavour": PLANTED_FLAVOUR})],
    }


def _pair(_context: CaseContext) -> DriftPair:
    leaf = {"name": PLANTED_NAME, "kind": PLANTED_KIND}
    row = {
        "label": PLANTED_LABEL,
        "price": PLANTED_PRICE,
        "leaf": leaf,
        "leaves": [leaf],
        "memo": PLANTED_MEMO,
    }
    return DriftPair(build(DriftRow, row), build(DriftLeaf, {"name": PLANTED_NAME}))


def _empty(_context: CaseContext) -> list[DriftRow]:
    return []


def _count(_context: CaseContext) -> int:
    return 3


def _skipped(_context: CaseContext) -> NoReturn:
    raise DriftSkipError(PLANTED_MESSAGE)


def _markets(context: CaseContext) -> object:
    return context.client.get_markets()


def _stop(_context: CaseContext) -> NoReturn:
    cause = RequestRefusedError(
        method="GET",
        url=MARKETS,
        status=401,
        body={"detail": PLANTED_BODY},
        detail=PLANTED_MESSAGE,
    )
    raise FullLoginRequiredError(PLANTED_MESSAGE) from cause


REGISTRY: Final = Registry(
    (
        ReadCase(ROW_METHOD, _row),
        ReadCase(ROWS_METHOD, _rows),
        ReadCase(BY_KEY_METHOD, _by_key),
        ReadCase(PAIR_METHOD, _pair),
        ReadCase(EMPTY_METHOD, _empty),
        ReadCase(COUNT_METHOD, _count),
        ReadCase(SKIPPED_METHOD, _skipped, skip_on=(DriftSkipError,)),
        ReadCase(FAILING_METHOD, _markets),
        ReadCase(STOP_METHOD, _stop),
    ),
    (),
)


def replies(http: HttpMock) -> None:
    """Refuse the markets read with a planted body."""
    http.get(MARKETS, status=400, json={"detail": PLANTED_BODY})
