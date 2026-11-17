"""The conversion exception: its class, its message, what it leaves out, and its export."""

import inspect
import traceback

import pytest

import greenrobin_stocks
import greenrobin_stocks._models
import greenrobin_stocks._models.base
from greenrobin_stocks import GreenrobinStocksError, UnreadableFieldError
from greenrobin_stocks._models.base import Model, build
from greenrobin_stocks._models.model import FieldKind, kind_field
from tests.models.samples import SampleOrder

pytestmark = pytest.mark.unit

MARKER = "SAMPLE-MARKER-7f3a"


def raised_by(model: type[Model], payload: object) -> UnreadableFieldError:
    with pytest.raises(UnreadableFieldError) as info:
        build(model, payload)
    return info.value


# AC-001-6 and ERROR-CLASS: one class on the library base, raised with its message only


def test_the_exception_derives_from_the_library_base_only():
    assert UnreadableFieldError.__bases__ == (GreenrobinStocksError,)
    assert "__init__" not in vars(UnreadableFieldError)
    assert UnreadableFieldError.__name__.endswith("Error")


def test_the_message_names_the_model_the_field_and_the_expected_kind():
    exc = raised_by(SampleOrder, {"symbol": 5})

    assert str(exc) == "SampleOrder.symbol: expected a string"
    assert exc.args == (str(exc),)


# AC-001-6b: inside a nested model or a list element, the path from the outer model


@pytest.mark.parametrize(
    ("payload", "message"),
    [
        ({"execution": {"symbol": 5}}, "SampleOrder.execution.symbol: expected a string"),
        (
            {"executions": [{"symbol": "ABCD"}, {"symbol": 5}]},
            "SampleOrder.executions[1].symbol: expected a string",
        ),
    ],
)
def test_a_nested_failure_gives_the_path_from_the_outer_model(
    payload: dict[str, object], message: str
):
    assert str(raised_by(SampleOrder, payload)) == message


# AC-001-6c: no payload value and no caught exception reaches the exception


def leaky(value: object) -> object:
    """A sample conversion whose own error quotes the value it rejects."""
    msg = f"can't read {value!r}"
    raise ValueError(msg)


class SampleLeaky(Model):
    code: str | None = kind_field(FieldKind("a sample code", leaky))


def formatted(exc: BaseException) -> str:
    return "".join(traceback.format_exception(exc))


@pytest.mark.parametrize(
    ("model", "payload"),
    [
        (SampleOrder, {"symbol": [MARKER]}),
        (SampleOrder, {"symbol": {MARKER: 1}}),
        (SampleOrder, {"symbol": {"key": MARKER}}),
        (SampleOrder, {"execution": {"symbol": [MARKER]}}),
        (SampleOrder, {"executions": [MARKER]}),
        (SampleLeaky, {"code": MARKER}),
    ],
    ids=["list-element", "object-key", "object-value", "nested", "list", "conversion-error"],
)
def test_the_value_appears_nowhere_in_the_exception(model: type[Model], payload: object):
    exc = raised_by(model, payload)

    assert MARKER not in str(exc)
    assert MARKER not in repr(exc.args)
    assert MARKER not in formatted(exc)
    assert exc.__cause__ is None
    assert exc.__context__ is None


def test_a_conversion_error_is_named_by_its_kind_and_not_chained():
    exc = raised_by(SampleLeaky, {"code": MARKER})

    assert str(exc) == "SampleLeaky.code: expected a sample code"


class SampleCallerError(Exception):
    """An error the caller's own code is handling when it builds a model."""


def test_built_inside_a_handler_the_context_is_the_callers_error():
    try:
        raise SampleCallerError
    except SampleCallerError:
        exc = raised_by(SampleLeaky, {"code": MARKER})

    assert isinstance(exc.__context__, SampleCallerError)
    assert exc.__cause__ is None
    assert MARKER not in formatted(exc)


# AC-001-6d: one exception, for the first unreadable field in declaration order


@pytest.mark.parametrize(
    ("payload", "message"),
    [
        ({"side": 6, "symbol": 5}, "SampleOrder.symbol: expected a string"),
        ({"executions": 5, "execution": {"side": 5}}, "SampleOrder.execution.side: expected"),
        ({"execution": [], "side": 5}, "SampleOrder.side: expected"),
    ],
)
def test_two_unreadable_fields_raise_once_for_the_first_declared(
    payload: dict[str, object], message: str
):
    assert str(raised_by(SampleOrder, payload)).startswith(message)


# ERROR-EXPORT: one class, from the package, the slot and the base


def test_the_exception_is_exported_from_the_package_and_the_slot():
    assert "UnreadableFieldError" in greenrobin_stocks.__all__
    assert "UnreadableFieldError" in greenrobin_stocks._models.__all__
    assert greenrobin_stocks.UnreadableFieldError is UnreadableFieldError
    assert greenrobin_stocks._models.base.UnreadableFieldError is UnreadableFieldError
    assert type(raised_by(SampleOrder, {"symbol": 5})) is UnreadableFieldError


def test_a_caller_imports_it_from_the_package():
    namespace: dict[str, object] = {}

    exec("from greenrobin_stocks import UnreadableFieldError", namespace)  # noqa: S102 -- the from form a caller writes

    assert namespace["UnreadableFieldError"] is UnreadableFieldError


# AC-001-9: the docstring says what the message names and that the value is left out


def test_the_docstring_says_the_message_names_the_field_and_leaves_out_the_value():
    doc = " ".join((inspect.getdoc(UnreadableFieldError) or "").split())

    assert "names the model, the path to the field and the kind of value expected" in doc
    assert "leaves out the value" in doc
    assert "account data" in doc
