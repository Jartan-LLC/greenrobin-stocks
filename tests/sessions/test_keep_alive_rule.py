"""The keep-alive rule on its own: the age setting's check and the due test.

No client is built: each case calls ``check_keep_alive_age`` or ``keep_alive_due`` directly.
The last case reads ``keepalive.py`` with ``ast``. The refused values here are the ones
``test_keep_alive`` passes to both constructors.
"""

import ast
import sys
from dataclasses import replace
from pathlib import Path

import pytest

import greenrobin_stocks._sessions.keepalive as keepalive_module
from greenrobin_stocks._sessions.keepalive import keep_alive_due
from greenrobin_stocks._sessions.settings import check_keep_alive_age
from tests.sessions.support import NOT_A_NUMBER, NOT_POSITIVE_OR_FINITE, saved_record

pytestmark = pytest.mark.unit

ACCEPTED = [(86400, 86400.0), (1, 1.0), (0.5, 0.5), (3600.5, 3600.5)]
RULE = "keep_alive_age must be a positive number of seconds, or None to turn the keep-alive off"

ISSUED_AT = 1_700_000_000.0
AGE = 3600.0


def test_none_turns_the_keep_alive_off() -> None:
    assert check_keep_alive_age(None) is None


@pytest.mark.parametrize(("value", "seconds"), ACCEPTED, ids=[repr(v) for v, _ in ACCEPTED])
def test_a_positive_finite_number_is_kept_as_a_float(value: float, seconds: float) -> None:
    age = check_keep_alive_age(value)

    assert type(age) is float
    assert age == seconds


@pytest.mark.parametrize("value", NOT_POSITIVE_OR_FINITE, ids=repr)
def test_zero_a_negative_or_a_non_finite_age_raises_value_error_naming_the_setting(
    value: object,
) -> None:
    with pytest.raises(ValueError, match=r"^keep_alive_age must be a positive number of seconds"):
        check_keep_alive_age(value)


@pytest.mark.parametrize("value", NOT_POSITIVE_OR_FINITE, ids=repr)
def test_zero_a_negative_or_a_non_finite_age_is_echoed(value: object) -> None:
    with pytest.raises(ValueError, match=r"^keep_alive_age ") as excinfo:
        check_keep_alive_age(value)

    assert str(excinfo.value) == f"{RULE}, not {value!r}"


def test_an_int_too_large_for_a_float_raises_value_error_naming_the_setting() -> None:
    with pytest.raises(ValueError, match=r"^keep_alive_age ") as excinfo:
        check_keep_alive_age(10**400)

    assert str(excinfo.value) == f"{RULE}, not an int too large for a float"


@pytest.mark.parametrize("value", NOT_A_NUMBER, ids=repr)
def test_another_type_raises_type_error_naming_the_setting_and_the_type(value: object) -> None:
    with pytest.raises(TypeError, match=r"^keep_alive_age must be a positive number") as excinfo:
        check_keep_alive_age(value)

    assert type(value).__name__ in str(excinfo.value)


def test_the_messages_say_what_to_pass() -> None:
    with pytest.raises(ValueError, match="or None to turn the keep-alive off"):
        check_keep_alive_age(-5)
    with pytest.raises(TypeError, match="or None to turn the keep-alive off"):
        check_keep_alive_age("x")


# keep_alive_due's table: every condition, then the boundary


def test_a_record_with_an_issue_time_and_both_tokens_is_due_once_past_the_age() -> None:
    record = saved_record(issued_at=ISSUED_AT)

    assert keep_alive_due(record, AGE, ISSUED_AT + AGE + 1)


@pytest.mark.parametrize(
    ("offset", "due"),
    [(-1.0, False), (0.0, True), (1.0, True)],
    ids=["one-before", "at", "one-after"],
)
def test_the_age_is_due_at_or_past_issued_at_plus_age(offset: float, due: bool) -> None:
    record = saved_record(issued_at=ISSUED_AT)

    assert keep_alive_due(record, AGE, ISSUED_AT + AGE + offset) is due


def test_no_age_is_never_due() -> None:
    assert not keep_alive_due(saved_record(issued_at=ISSUED_AT), None, ISSUED_AT + 10**9)


def test_a_record_of_unknown_age_is_never_due() -> None:
    assert not keep_alive_due(saved_record(issued_at=None), AGE, ISSUED_AT + 10**9)


@pytest.mark.parametrize("token", [None, ""], ids=["absent", "empty"])
@pytest.mark.parametrize("field", ["refresh_token", "device_token"])
def test_a_record_without_a_refresh_or_device_token_is_never_due(
    field: str, token: str | None
) -> None:
    record = replace(saved_record(issued_at=ISSUED_AT), **{field: token})

    assert not keep_alive_due(record, AGE, ISSUED_AT + 10**9)


# The rule imports only the stdlib and the slot's record module


def test_keepalive_py_imports_only_the_stdlib_and_the_record_module() -> None:
    tree = ast.parse(Path(keepalive_module.__file__).read_text(encoding="utf-8"))
    imported = {
        node.module for node in ast.walk(tree) if isinstance(node, ast.ImportFrom) and node.module
    } | {
        alias.name
        for node in ast.walk(tree)
        if isinstance(node, ast.Import)
        for alias in node.names
    }

    package = {module for module in imported if module.split(".")[0] == "greenrobin_stocks"}
    stdlib = imported - package
    assert package == {"greenrobin_stocks._sessions.record"}
    assert {module.split(".")[0] for module in stdlib} <= sys.stdlib_module_names
