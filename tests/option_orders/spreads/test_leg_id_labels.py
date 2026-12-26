"""A spread leg's refused ``option_id`` is named by the leg's position, on both clients.

A ``_by_id`` single leg keeps the plain ``option_id`` label. Every refusal here is a stage-1
check, so nothing is sent.
"""

from typing import Any, TypeAlias

import pytest

from greenrobin_stocks import Client
from tests.conftest import HttpMock
from tests.option_orders.placement.support import CALL_BY_NAME, ID_METHODS
from tests.option_orders.spreads.support import METHODS, Call, exactly, id_leg

pytestmark = pytest.mark.unit

# A refused id: (the id, the exception, the message after the label).
Refusal: TypeAlias = tuple[object, type[Exception], str]

REFUSED_IDS = [
    pytest.param((None, TypeError, " must be a str, not NoneType"), id="none"),
    pytest.param(
        (
            "nope",
            ValueError,
            " must be an instrument id, 8-4-4-4-12 hexadecimal digits; the value isn't shown",
        ),
        id="nope",
    ),
]


def place_spread(client: Client, call: Call, legs: list[dict[str, object]]) -> Any:
    name, leading, keywords = call
    return getattr(client, name)(*leading, spread=legs, **keywords)


@pytest.mark.parametrize("call", METHODS, ids=[name for name, _, _ in METHODS])
@pytest.mark.parametrize("refusal", REFUSED_IDS)
def test_a_second_legs_refused_id_is_named_by_its_position(
    client: Client, http: HttpMock, call: Call, refusal: Refusal
):
    option_id, error, tail = refusal
    legs = [id_leg(), id_leg(option_id, action="sell")]

    with pytest.raises(error, match=exactly(f"spread[1].option_id{tail}")) as raised:
        place_spread(client, call, legs)

    assert type(raised.value) is error
    assert http.calls == []


@pytest.mark.parametrize("name", ID_METHODS)
@pytest.mark.parametrize("refusal", REFUSED_IDS)
def test_a_by_id_single_legs_refused_id_is_still_named_option_id(
    client: Client, http: HttpMock, name: str, refusal: Refusal
):
    option_id, error, tail = refusal
    _, leading, keywords = CALL_BY_NAME[name]

    with pytest.raises(error, match=exactly(f"option_id{tail}")) as raised:
        getattr(client, name)(option_id, *leading[1:], **keywords)

    assert type(raised.value) is error
    assert http.calls == []
