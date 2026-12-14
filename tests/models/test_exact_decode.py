"""The answer decode's exact twins, read by the number and count kinds on sample models.

Each answer is an ``httpx2.Response`` built from raw bytes and read with ``json_result``
inside an explicitly opened decode scope, as a driver opens one for a client call; no test
here makes a request.
"""

import datetime
import decimal
import enum
import json
import math
from collections.abc import Callable, Iterator
from decimal import Decimal
from pathlib import Path
from typing import Any

import httpx2
import pytest

from greenrobin_stocks._core.decode_scope import decode_scope, twin_of
from greenrobin_stocks._models.base import (
    Model,
    UnreadableFieldError,
    boolean_field,
    build,
    count_field,
    date_field,
    id_field,
    number_field,
    state_field,
    text_field,
    timestamp_field,
)
from greenrobin_stocks._request import judge
from greenrobin_stocks._request.errors import RequestRefusedError, UnexpectedResponseError
from greenrobin_stocks._request.judge import json_result

pytestmark = pytest.mark.unit

URL = "https://api.example.test/things/"
LONG = "0.123456789012345678901"
TESTS = Path(__file__).parent.parent


class SampleNumbers(Model):
    price: Decimal | None = number_field()
    volume: int | None = count_field()


class SampleState(enum.Enum):
    OPEN = "open"


def answer(body: str | bytes, status: int = 200) -> httpx2.Response:
    content = body.encode() if isinstance(body, str) else body
    return httpx2.Response(status, content=content, headers={"Content-Type": "application/json"})


def decoded(body: str | bytes) -> Any:
    return json_result(answer(body), method="GET", url=URL, empty_ok=False)


def read(body: str) -> SampleNumbers:
    """Decode ``body`` and build the sample from it, as a routine inside a call does."""
    return build(SampleNumbers, decoded(body))


def leaves(value: object) -> Iterator[object]:
    """Every leaf of a decoded JSON value."""
    pending = [value]
    while pending:
        item = pending.pop()
        if isinstance(item, dict):
            pending.extend(item.values())  # pyright: ignore[reportUnknownArgumentType, reportUnknownMemberType]
        elif isinstance(item, list):
            pending.extend(item)  # pyright: ignore[reportUnknownArgumentType]
        else:
            yield item


@pytest.fixture
def scope() -> Iterator[None]:
    with decode_scope():
        yield


# More than 15 significant digits, the returned value kept plain


@pytest.mark.usefixtures("scope")
def test_a_long_number_reads_every_digit_while_the_decoded_leaves_stay_floats():
    value = decoded(f'{{"price": {LONG}, "volume": 12345678901234567890.0}}')

    sample = build(SampleNumbers, value)

    assert sample.price == Decimal(LONG)
    assert str(sample.price) == LONG
    assert sample.volume == 12345678901234567890
    assert type(value["price"]) is float
    assert type(value["volume"]) is float
    assert sample.raw == value


@pytest.mark.usefixtures("scope")
def test_a_refused_answers_body_holds_plain_floats():
    with pytest.raises(RequestRefusedError, match="400") as caught:
        json_result(
            answer(f'{{"detail": [{LONG}, 2, "x"]}}', status=400),
            method="GET",
            url=URL,
            empty_ok=False,
        )

    body = caught.value.body
    assert body == {"detail": [float(LONG), 2, "x"]}
    assert [type(leaf) for leaf in leaves(body)] == [str, int, float]


# E-1: a JSON number in a field of another kind


class SampleText(Model):
    value: str | None = text_field()


class SampleId(Model):
    value: str | None = id_field()


class SampleDate(Model):
    value: datetime.date | None = date_field()


class SampleTimestamp(Model):
    value: datetime.datetime | None = timestamp_field()


class SampleStates(Model):
    value: SampleState | None = state_field(SampleState)


class SampleBoolean(Model):
    value: bool | None = boolean_field()


@pytest.mark.usefixtures("scope")
@pytest.mark.parametrize(
    "model",
    [SampleText, SampleId, SampleDate, SampleTimestamp, SampleStates, SampleBoolean],
)
def test_a_json_number_in_a_field_of_another_kind_is_unreadable(model: type[Model]):
    with pytest.raises(UnreadableFieldError, match=rf"^{model.__name__}\.value: expected "):
        build(model, decoded(f'{{"value": {LONG}}}'))


# E-2, E-2b, E-3: refused numbers


@pytest.mark.usefixtures("scope")
@pytest.mark.parametrize("number", ["1E+1001", "1E-2000", "-1E+1001", "1E+99999999999999999999"])
@pytest.mark.parametrize(
    ("field", "expected"), [("price", "a decimal number"), ("volume", "a whole number")]
)
def test_a_json_number_past_the_exponent_bound_is_unreadable(
    number: str, field: str, expected: str
):
    with pytest.raises(
        UnreadableFieldError, match=rf"^SampleNumbers\.{field}: expected {expected}$"
    ):
        read(f'{{"{field}": {number}}}')


@pytest.mark.usefixtures("scope")
def test_a_number_past_decimals_range_leaves_the_callers_flags_clear_and_the_leaf_a_float():
    decimal.getcontext().clear_flags()

    value = decoded('{"price": 1E+99999999999999999999}')

    assert not decimal.getcontext().flags[decimal.InvalidOperation]
    assert type(value["price"]) is float
    assert value["price"] == float("inf")
    with pytest.raises(
        UnreadableFieldError, match=r"^SampleNumbers\.price: expected a decimal number$"
    ):
        build(SampleNumbers, value)
    assert not decimal.getcontext().flags[decimal.InvalidOperation]


@pytest.mark.usefixtures("scope")
def test_a_fraction_in_a_count_field_is_unreadable():
    with pytest.raises(
        UnreadableFieldError, match=r"^SampleNumbers\.volume: expected a whole number$"
    ):
        read('{"volume": 1.5}')


# E-4 to E-7: numbers read


@pytest.mark.usefixtures("scope")
def test_a_number_past_a_float_but_inside_the_bound_reads_exactly():
    value = decoded('{"price": 1e400}')

    assert build(SampleNumbers, value).price == Decimal("1E+400")
    assert type(value["price"]) is float
    assert value["price"] == float("inf")


@pytest.mark.usefixtures("scope")
@pytest.mark.parametrize("literal", ["NaN", "Infinity", "-Infinity"])
def test_the_non_finite_literals_stay_unpaired_and_unreadable(literal: str):
    value = decoded(f'{{"price": {literal}}}')

    assert type(value["price"]) is float
    assert twin_of(value["price"]) is None
    with pytest.raises(
        UnreadableFieldError, match=r"^SampleNumbers\.price: expected a decimal number$"
    ):
        build(SampleNumbers, value)


@pytest.mark.usefixtures("scope")
def test_trailing_zeros_are_kept():
    price = read('{"price": 1.50}').price

    assert str(price) == "1.50"
    assert price == Decimal("1.5")


@pytest.mark.usefixtures("scope")
def test_integers_of_any_size_read_exactly_from_one_decode(monkeypatch: pytest.MonkeyPatch):
    def second_decode(content: bytes) -> object:
        pytest.fail(f"a body with no float was decoded again: {content!r}")

    monkeypatch.setattr(judge, "_exact_tree", second_decode)
    big = 10**40 + 1

    sample = read(f'{{"price": -{big}, "volume": {big}, "other": [1, true, null, "2.5"]}}')

    assert sample.price == Decimal(-big)
    assert sample.volume == big


# E-8: the two decodes agree


def fixture_bodies() -> list[Any]:
    bodies: list[Any] = []
    for path in sorted(TESTS.rglob("*.json")):
        content = path.read_bytes()
        try:
            json.loads(content)
        except ValueError:
            continue
        bodies.append(pytest.param(content, id=str(path.relative_to(TESTS))))
    return bodies


@pytest.mark.usefixtures("scope")
@pytest.mark.parametrize("content", fixture_bodies())
def test_the_two_decodes_of_each_fixture_agree_and_pair_every_finite_float(content: bytes):
    value = decoded(content)

    assert value == json.loads(content)
    for leaf in leaves(value):
        if type(leaf) is float and math.isfinite(leaf):
            twin = twin_of(leaf)
            assert twin is not None
            assert float(twin) == leaf


@pytest.mark.usefixtures("scope")
@pytest.mark.parametrize(
    "exact",
    [
        pytest.param({"price": Decimal("1.5"), "extra": 1}, id="another-key"),
        pytest.param({"price": [Decimal("1.5")]}, id="another-shape"),
        pytest.param({"price": Decimal("1.5"), "name": "other"}, id="another-leaf"),
    ],
)
def test_a_disagreeing_exact_decode_is_a_library_defect(
    monkeypatch: pytest.MonkeyPatch, exact: object
):
    def other_tree(_: bytes) -> object:
        return exact

    monkeypatch.setattr(judge, "_exact_tree", other_tree)

    with pytest.raises(RuntimeError, match=r"^the two decodes of one answer disagree$") as caught:
        decoded('{"price": 1.5, "name": "same"}')

    assert not isinstance(caught.value, UnexpectedResponseError)


# E-10: the deepest nesting


def nested(depth: int) -> str:
    return "[" * depth + LONG + "]" * depth


def innermost(value: Any, depth: int) -> Any:
    for _ in range(depth):
        value = value[0]
    return value


def deepest_decoded() -> int:
    """The deepest nesting of ``LONG`` that ``json_result`` decodes, from this test's depth."""
    low, high = 1, 1_000_000
    while low < high:
        middle = (low + high + 1) // 2
        try:
            decoded(nested(middle))
        except UnexpectedResponseError:
            high = middle - 1
        else:
            low = middle
    return low


@pytest.mark.usefixtures("scope")
def test_a_float_nested_near_the_decoders_limit_is_still_paired():
    depth = deepest_decoded() - 20

    leaf = innermost(decoded(nested(depth)), depth)

    assert twin_of(leaf) == Decimal(LONG)


@pytest.mark.usefixtures("scope")
def test_an_exact_decode_past_the_recursion_limit_leaves_the_answer_unpaired(
    monkeypatch: pytest.MonkeyPatch,
):
    def too_deep(_: str) -> Decimal:
        raise RecursionError

    monkeypatch.setattr(judge, "_exact_float", too_deep)

    value = decoded(f'{{"price": {LONG}}}')

    assert twin_of(value["price"]) is None
    assert build(SampleNumbers, value).price == Decimal(repr(float(LONG)))


# E-11: outside a client call


@pytest.mark.parametrize(
    "source",
    [
        pytest.param(lambda: {"price": float(LONG)}, id="literal"),
        pytest.param(lambda: decoded(f'{{"price": {LONG}}}'), id="json_result"),
    ],
)
def test_a_float_outside_a_scope_reads_by_its_repr(source: Callable[[], Any]):
    value = source()

    assert twin_of(value["price"]) is None
    assert build(SampleNumbers, value).price == Decimal("0.12345678901234568")
