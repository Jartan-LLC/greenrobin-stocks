"""The conversion exception: its class, its message, what it leaves out, and its export."""

import copy
import inspect
import pickle
import traceback
from collections.abc import Callable

import pytest

import greenrobin_stocks
import greenrobin_stocks._models
import greenrobin_stocks._models.base
from greenrobin_stocks import GreenrobinStocksError, UnreadableFieldError
from greenrobin_stocks._models.base import Model, build, id_field, model_field, text_field
from greenrobin_stocks._models.model import FieldKind, kind_field, read_field
from tests.examples.error_handling import is_member
from tests.models.samples import SampleOrder
from tests.support import ANSWER_CLAUSE

pytestmark = pytest.mark.unit

MARKER = "SAMPLE-MARKER-7f3a"


def raised_by(model: type[Model], payload: object) -> UnreadableFieldError:
    with pytest.raises(UnreadableFieldError) as info:
        build(model, payload)
    return info.value


# One class on the library base, built by keyword only


def test_the_exception_derives_from_the_library_base_only():
    assert UnreadableFieldError.__bases__ == (GreenrobinStocksError,)
    parameters = list(inspect.signature(UnreadableFieldError).parameters.values())
    assert parameters
    assert all(one.kind is inspect.Parameter.KEYWORD_ONLY for one in parameters)
    assert UnreadableFieldError.__name__.endswith("Error")


def test_a_positional_message_raises_type_error():
    with pytest.raises(TypeError):
        UnreadableFieldError("SampleOrder.symbol: expected a string")  # pyright: ignore[reportCallIssue]


def test_the_message_names_the_model_the_field_and_the_expected_kind():
    exc = raised_by(SampleOrder, {"symbol": 5})

    assert str(exc) == f"SampleOrder.symbol: expected a string; {ANSWER_CLAUSE}"
    assert exc.args == (str(exc),)


# Inside a nested model or a list element, the path from the outer model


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
    assert str(raised_by(SampleOrder, payload)) == f"{message}; {ANSWER_CLAUSE}"


# The model and the path, by attribute name, as the message names them


class SampleKeyedExecution(Model, keys={"order_side": "orderSide"}):
    order_side: str | None = text_field()


class SampleKeyedOrder(Model, keys={"order_id": "orderId", "fill": "Fill"}):
    order_id: str | None = id_field()
    fill: SampleKeyedExecution | None = model_field(SampleKeyedExecution)


def read_raised(model: type[Model], payload: object, *names: str) -> UnreadableFieldError:
    with pytest.raises(UnreadableFieldError) as info:
        read_field(model, payload, *names)
    return info.value


@pytest.mark.parametrize(
    ("raise_it", "model", "path", "message"),
    [
        pytest.param(
            lambda: raised_by(SampleOrder, {"symbol": 5}),
            "SampleOrder",
            "symbol",
            "SampleOrder.symbol: expected a string",
            id="top-level",
        ),
        pytest.param(
            lambda: raised_by(SampleOrder, {"execution": {"symbol": 5}}),
            "SampleOrder",
            "execution.symbol",
            "SampleOrder.execution.symbol: expected a string",
            id="nested",
        ),
        pytest.param(
            lambda: raised_by(SampleOrder, {"executions": [{"symbol": "ABCD"}, {"symbol": 5}]}),
            "SampleOrder",
            "executions[1].symbol",
            "SampleOrder.executions[1].symbol: expected a string",
            id="list-item-field",
        ),
        pytest.param(
            lambda: raised_by(SampleOrder, {"executions": [{"symbol": "ABCD"}, 5]}),
            "SampleOrder",
            "executions[1]",
            "SampleOrder.executions[1]: expected a JSON object",
            id="list-item-not-an-object",
        ),
        pytest.param(
            lambda: raised_by(SampleOrder, {"execution": 5}),
            "SampleOrder",
            "execution",
            "SampleOrder.execution: expected a JSON object",
            id="nested-not-an-object",
        ),
        pytest.param(
            lambda: raised_by(SampleOrder, [5]),
            "SampleOrder",
            None,
            "SampleOrder: expected a JSON object",
            id="payload-not-an-object",
        ),
        pytest.param(
            lambda: raised_by(SampleOrder, {"executions": 5}),
            "SampleOrder",
            "executions",
            "SampleOrder.executions: expected a list of JSON objects",
            id="list-field-not-a-list",
        ),
        pytest.param(
            lambda: raised_by(SampleKeyedOrder, {"orderId": 5}),
            "SampleKeyedOrder",
            "order_id",
            "SampleKeyedOrder.order_id: expected a hyphenated UUID",
            id="keyed-field",
        ),
        pytest.param(
            lambda: raised_by(SampleKeyedOrder, {"Fill": {"orderSide": 5}}),
            "SampleKeyedOrder",
            "fill.order_side",
            "SampleKeyedOrder.fill.order_side: expected a string",
            id="keyed-nested-field",
        ),
        pytest.param(
            lambda: read_raised(SampleOrder, 5, "execution", "symbol"),
            "SampleOrder",
            None,
            "SampleOrder: expected a JSON object",
            id="read-field-payload",
        ),
        pytest.param(
            lambda: read_raised(SampleOrder, {"execution": [5]}, "execution", "symbol"),
            "SampleOrder",
            "execution",
            "SampleOrder.execution: expected a JSON object",
            id="read-field-step",
        ),
        pytest.param(
            lambda: read_raised(SampleOrder, {"execution": {"symbol": 5}}, "execution", "symbol"),
            "SampleOrder",
            "execution.symbol",
            "SampleOrder.execution.symbol: expected a string",
            id="read-field-value",
        ),
        pytest.param(
            lambda: read_raised(SampleKeyedOrder, {"Fill": 5}, "fill", "order_side"),
            "SampleKeyedOrder",
            "fill",
            "SampleKeyedOrder.fill: expected a JSON object",
            id="read-field-keyed-step",
        ),
        pytest.param(
            lambda: read_raised(SampleKeyedOrder, {"Fill": {"orderSide": 5}}, "fill", "order_side"),
            "SampleKeyedOrder",
            "fill.order_side",
            "SampleKeyedOrder.fill.order_side: expected a string",
            id="read-field-keyed-value",
        ),
    ],
)
def test_the_error_holds_the_model_and_the_path_its_message_names(
    raise_it: Callable[[], UnreadableFieldError], model: str, path: str | None, message: str
):
    exc = raise_it()

    assert (exc.model, exc.path, str(exc)) == (model, path, f"{message}; {ANSWER_CLAUSE}")
    assert exc.args == (f"{message}; {ANSWER_CLAUSE}",)


# Pickling and copying keep the message, the model and the path


def pickled(exc: UnreadableFieldError) -> UnreadableFieldError:
    return pickle.loads(pickle.dumps(exc))  # noqa: S301 -- the test's own bytes


@pytest.mark.parametrize(
    "payload", [{"executions": [{}, {"symbol": 5}]}, "not an object"], ids=["path", "no-path"]
)
@pytest.mark.parametrize(
    "duplicate",
    [pickled, copy.copy, copy.deepcopy],
    ids=["pickle", "copy", "deepcopy"],
)
def test_a_pickled_or_copied_error_keeps_its_model_and_path(
    payload: object, duplicate: Callable[[UnreadableFieldError], UnreadableFieldError]
):
    exc = raised_by(SampleOrder, payload)

    again = duplicate(exc)

    assert type(again) is UnreadableFieldError
    assert again is not exc
    assert (str(again), again.args) == (str(exc), exc.args)
    assert (again.model, again.path) == (exc.model, exc.path)


# The class documents both attributes


def test_the_docstring_documents_the_model_and_the_path():
    doc = inspect.cleandoc(UnreadableFieldError.__doc__ or "")

    assert "\nAttributes:\n" in doc
    assert is_member(UnreadableFieldError, "model")
    assert is_member(UnreadableFieldError, "path")


# No payload value and no caught exception reaches the exception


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
    assert MARKER not in exc.model
    assert MARKER not in (exc.path or "")
    assert MARKER not in repr(vars(exc))
    assert exc.__cause__ is None
    assert exc.__context__ is None


def test_a_conversion_error_is_named_by_its_kind_and_not_chained():
    exc = raised_by(SampleLeaky, {"code": MARKER})

    assert str(exc) == f"SampleLeaky.code: expected a sample code; {ANSWER_CLAUSE}"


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


# One exception, for the first unreadable field in declaration order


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


# One class, from the package, the slot and the base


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
