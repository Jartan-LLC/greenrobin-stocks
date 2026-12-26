"""How ``build`` reports a field kind's failure: a refusal of the value as unreadable data,
any other exception, a defect in the kind, as raised. No test here makes a request.
"""

import decimal
import enum
import re
import traceback

import pytest

from greenrobin_stocks._models.base import (
    Model,
    UnreadableFieldError,
    build,
    converted_field,
    model_field,
    state_field,
    text_field,
)
from greenrobin_stocks._models.model import FieldKind, kind_field
from tests.support import ANSWER_CLAUSE

pytestmark = pytest.mark.unit

MARKER = "SAMPLE-MARKER-6a2e"


class _Raises:
    """What ``read_sample`` raises; each test sets it."""

    error: Exception = RuntimeError("no error set for this test")


def read_sample(value: object) -> object:
    raise _Raises.error


class KindSample(Model):
    code: object | None = kind_field(FieldKind("a sample code", read_sample))


class ConvertedSample(Model):
    code: object | None = converted_field(read_sample, "a sample code")


class HoldsKindSample(Model):
    sample: KindSample | None = model_field(KindSample)


class HoldsConvertedSample(Model):
    sample: ConvertedSample | None = model_field(ConvertedSample)


# Each sample model, with the message ``build`` gives for a value its kind refuses.
SAMPLES = [
    pytest.param(KindSample, "KindSample.code: expected a sample code", id="FieldKind"),
    pytest.param(
        ConvertedSample,
        "ConvertedSample.code: expected a sample code",
        id="converted_field",
    ),
]

HOLDERS = [
    pytest.param(HoldsKindSample, id="FieldKind"),
    pytest.param(HoldsConvertedSample, id="converted_field"),
]

DEFECTS = [KeyError, AttributeError, RuntimeError]

REFUSALS = [
    TypeError,
    ValueError,
    OverflowError,
    decimal.InvalidOperation,
    ZeroDivisionError,
]


def assert_unreadable(error: UnreadableFieldError, expected: str) -> None:
    """``error`` names the field only, then the report clause: no value, no chained exception."""
    assert str(error) == f"{expected}; {ANSWER_CLAUSE}"
    assert error.__cause__ is None
    assert error.__context__ is None
    assert MARKER not in "".join(traceback.format_exception(error))


def exact(message: str) -> str:
    """The pattern of exactly ``message`` and the report clause an unreadable field ends with."""
    return f"^{re.escape(f'{message}; {ANSWER_CLAUSE}')}$"


# A defect in a kind leaves build as raised


@pytest.mark.parametrize("defect_type", DEFECTS)
@pytest.mark.parametrize(("model", "refused"), SAMPLES)
def test_a_kind_defect_leaves_build_as_raised(
    monkeypatch: pytest.MonkeyPatch, model: type[Model], refused: str, defect_type: type[Exception]
):
    defect = defect_type(MARKER)
    monkeypatch.setattr(_Raises, "error", defect)

    with pytest.raises(defect_type, match=MARKER) as info:
        build(model, {"code": "x"})

    assert info.value is defect


@pytest.mark.parametrize("defect_type", DEFECTS)
@pytest.mark.parametrize("holder", HOLDERS)
def test_a_kind_defect_in_a_nested_model_leaves_build_as_raised(
    monkeypatch: pytest.MonkeyPatch, holder: type[Model], defect_type: type[Exception]
):
    defect = defect_type(MARKER)
    monkeypatch.setattr(_Raises, "error", defect)

    with pytest.raises(defect_type, match=MARKER) as info:
        build(holder, {"sample": {"code": "x"}})

    assert info.value is defect


# A kind refusing the value gives UnreadableFieldError naming the field


@pytest.mark.parametrize("refusal_type", REFUSALS)
@pytest.mark.parametrize(("model", "refused"), SAMPLES)
def test_a_refused_value_raises_unreadable_naming_the_field(
    monkeypatch: pytest.MonkeyPatch, model: type[Model], refused: str, refusal_type: type[Exception]
):
    monkeypatch.setattr(_Raises, "error", refusal_type(MARKER))

    with pytest.raises(UnreadableFieldError, match=exact(refused)) as info:
        build(model, {"code": "x"})

    assert_unreadable(info.value, refused)


class Inner(Model):
    symbol: str | None = text_field()


def read_inner(value: object) -> Inner:
    return build(Inner, value)


class Wrapping(Model):
    inner: Inner | None = converted_field(read_inner, "an inner record")


def test_a_nested_build_failure_raises_unreadable_naming_the_outer_field():
    expected = "Wrapping.inner: expected an inner record"

    with pytest.raises(UnreadableFieldError, match=exact(expected)) as info:
        build(Wrapping, {"inner": {"symbol": [MARKER]}})

    assert_unreadable(info.value, expected)


# An unknown state is a refusal, not a defect


class SampleState(enum.Enum):
    OPEN = "open"


class Stateful(Model):
    state: SampleState | None = state_field(SampleState)


def test_an_unknown_state_raises_unreadable_naming_the_field():
    expected = "Stateful.state: expected one of the SampleState values"

    with pytest.raises(UnreadableFieldError, match=exact(expected)) as info:
        build(Stateful, {"state": MARKER})

    assert_unreadable(info.value, expected)
