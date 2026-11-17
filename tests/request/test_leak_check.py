"""The leak check's own tests: each place it inspects fails on a planted value, clean passes.

The check is imported by its absolute name, as a test outside this epic's files would.
"""

import asyncio
import logging
import subprocess
import sys
from collections.abc import Callable, Iterator
from pathlib import Path

import httpx2
import pytest

from tests.request.leak_check import leak_check
from tests.request.support import logging_state

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[2]
VALUE = "lk-Zq4Vb8"
CLEAN = "nothing planted here"
QUIET = "tests.request.quiet"


class SyntheticError(Exception):
    """Raised by the cases."""


class Holder:
    """An object whose ``str`` and ``repr`` differ."""

    def __init__(self, shown: str, hidden: str) -> None:
        self._shown = shown
        self._hidden = hidden

    def __str__(self) -> str:
        return self._shown

    def __repr__(self) -> str:
        return f"Holder({self._hidden})"


@pytest.fixture
def quiet() -> Iterator[logging.Logger]:
    """A logger that doesn't propagate and has no handler of its own."""
    logger = logging.getLogger(QUIET)
    logger.propagate = False
    yield logger
    logger.propagate = True


@pytest.fixture
def warning_only() -> Iterator[None]:
    """``httpx2`` and ``tests.request`` set to WARNING, as a caller might."""
    names = ("httpx2", "tests.request")
    saved = [logging.getLogger(name).level for name in names]
    for name in names:
        logging.getLogger(name).setLevel(logging.WARNING)
    yield
    for name, level in zip(names, saved, strict=True):
        logging.getLogger(name).setLevel(level)


def failure(action: Callable[[], object], *expected: str) -> str:
    """Run ``action`` inside a check planting ``VALUE``; return the failure, naming ``expected``."""
    with pytest.raises(AssertionError) as raised, leak_check(VALUE):
        action()
    message = str(raised.value)
    assert repr(VALUE) in message
    for text in expected:
        assert text in message, message
    return message


def passes(action: Callable[[], object]) -> None:
    with leak_check(VALUE):
        action()


# AC-002-1: imported by its absolute name, in a sync and an async test, and from a subprocess


def test_a_clean_block_passes_and_a_planted_one_fails_in_a_sync_test():
    passes(lambda: logging.getLogger("tests.request").warning("clean %s", CLEAN))
    failure(lambda: logging.getLogger("tests.request").warning("leak %s", VALUE), "tests.request")


def test_the_check_captures_records_from_two_tasks_in_an_async_test():
    async def log(text: str) -> None:
        await asyncio.sleep(0)
        logging.getLogger("tests.request.task").info("from a task: %s", text)

    async def both(first: str, second: str) -> None:
        await asyncio.gather(log(first), log(second))

    with leak_check(VALUE) as check:
        asyncio.run(both(CLEAN, "also clean"))
    assert sorted(r.getMessage() for r in check.records if r.name == "tests.request.task") == [
        "from a task: also clean",
        f"from a task: {CLEAN}",
    ]

    with pytest.raises(AssertionError, match=r"tests\.request\.task"), leak_check(VALUE):
        asyncio.run(both(CLEAN, VALUE))


def test_a_subprocess_imports_the_check_without_the_library():
    code = (
        "import sys\n"
        f"sys.path.insert(0, {str(ROOT)!r})\n"
        "from tests.request.leak_check import leak_check\n"
        "print(sorted(m for m in sys.modules if m.split('.')[0] == 'greenrobin_stocks'))\n"
    )

    done = subprocess.run(  # noqa: S603 -- this interpreter, fixed code
        [sys.executable, "-I", "-c", code], capture_output=True, text=True, check=True, cwd=ROOT
    )

    assert done.stdout.strip() == "[]"


# AC-002-1b, AC-002-1e: every logger, every level, every part of a record


def test_a_value_in_the_message_fails_naming_logger_level_and_part():
    template = f"leak {VALUE}"  # a message with no arguments, as a caller might write one
    failure(
        lambda: logging.getLogger("tests.request").debug(template),
        "record of tests.request at DEBUG message",
    )


def test_a_value_in_an_argument_str_only_fails():
    holder = Holder(VALUE, "clean")
    failure(
        lambda: logging.getLogger("tests.request").info("held %s", holder),
        "argument 0 str",
    )


def test_a_value_in_an_argument_repr_only_fails():
    holder = Holder("clean", VALUE)
    message = failure(
        lambda: logging.getLogger("tests.request").info("held %s", holder),
        "argument 0 repr",
    )
    assert "formatted text" not in message


def test_a_value_in_a_mapping_argument_fails_naming_its_key():
    failure(
        lambda: logging.getLogger("tests.request").info("%(token)s", {"token": VALUE}),
        "argument token str",
    )


def test_a_value_in_a_logged_traceback_fails():
    def log() -> None:
        try:
            raise SyntheticError(VALUE)
        except SyntheticError:
            logging.getLogger("tests.request").exception("failed")

    message = failure(log, "record of tests.request at ERROR formatted text")
    assert "ERROR message" not in message


def lkzq4vb8stack() -> None:
    logging.getLogger("tests.request").info("here", stack_info=True)


def test_a_value_in_the_stack_info_fails():
    # The stack names each frame's function, so this one's name is the planted value.
    with pytest.raises(AssertionError) as raised, leak_check(lkzq4vb8stack.__name__):
        lkzq4vb8stack()

    assert "'lkzq4vb8stack' in record of tests.request at INFO formatted text" in str(raised.value)
    assert "INFO message" not in str(raised.value)


def test_a_debug_record_on_a_logger_set_to_warning_fails(warning_only: None):
    failure(lambda: logging.getLogger("tests.request").debug("%s", VALUE), "at DEBUG")


def test_a_record_of_a_non_propagating_logger_fails(quiet: logging.Logger):
    failure(lambda: quiet.debug("%s", VALUE), f"record of {QUIET} at DEBUG")


def test_an_httpx2_record_with_httpx2_at_warning_fails(warning_only: None):
    url = httpx2.URL(f"https://api.example.com/accounts/{VALUE}/")
    failure(
        lambda: logging.getLogger("httpx2").info("HTTP Request: %s %s", "GET", url),
        "record of httpx2 at INFO argument 1",
    )


def test_a_record_with_logging_disabled_before_the_check_fails():
    logging.disable(logging.CRITICAL)
    try:
        failure(lambda: logging.getLogger("tests.request").critical("%s", VALUE), "at CRITICAL")
        assert logging.root.manager.disable == logging.CRITICAL
    finally:
        logging.disable(logging.NOTSET)


@pytest.mark.parametrize(
    "emit",
    [
        lambda: logging.getLogger("tests.request").debug("clean %s", CLEAN),
        lambda: logging.getLogger("httpx2").info("HTTP Request: %s %s", "GET", httpx2.URL(CLEAN)),
    ],
    ids=["library-style", "httpx2-style"],
)
def test_the_same_records_without_the_value_pass(emit: Callable[[], None]):
    passes(emit)


# AC-002-1c: exceptions, their args and their chains


def raise_(exc: BaseException) -> Callable[[], None]:
    def action() -> None:
        raise exc

    return action


def test_a_value_in_a_leaving_exceptions_str_fails_naming_class_and_place():
    failure(raise_(SyntheticError(VALUE)), "SyntheticError (raised) str")


def test_a_value_in_an_args_item_repr_fails():
    failure(raise_(SyntheticError("clean", Holder("clean", VALUE))), "args[1] repr")


def test_a_value_in_a_cause_fails_naming_its_place():
    def action() -> None:
        try:
            raise ValueError(VALUE)
        except ValueError as exc:
            raise SyntheticError(CLEAN) from exc

    failure(action, "ValueError (cause of raised) str")


def test_a_value_in_a_context_hidden_by_from_none_fails():
    def action() -> None:
        try:
            raise ValueError(VALUE)
        except ValueError:
            raise SyntheticError(CLEAN) from None

    failure(action, "ValueError (context of raised) str")


def test_a_value_in_an_inspected_exception_fails():
    with pytest.raises(AssertionError, match="SyntheticError"), leak_check(VALUE) as check:
        check.inspect(SyntheticError(VALUE))


def test_a_value_in_an_inspected_objects_repr_fails():
    with pytest.raises(AssertionError, match="Holder repr"), leak_check(VALUE) as check:
        check.inspect(Holder("clean", VALUE))


def test_a_chain_that_loops_is_inspected_once_each():
    first, second = SyntheticError(CLEAN), ValueError(CLEAN)
    first.__context__, second.__context__ = second, first

    with leak_check(VALUE) as check:
        check.inspect(first)


def test_a_clean_leaving_exception_propagates_as_the_same_object():
    error = SyntheticError(CLEAN)
    cause = ValueError(CLEAN)

    def action() -> None:
        try:
            raise cause
        except ValueError as exc:
            raise error from exc

    with pytest.raises(SyntheticError) as raised, leak_check(VALUE):
        action()

    assert raised.value is error
    assert raised.value.__cause__ is cause
    assert raised.value.__context__ is cause
    assert raised.value.__traceback__ is not None


def test_a_leaving_built_in_value_error_is_inspected():
    def refuse() -> None:
        raise ValueError(f"quantity {VALUE} refused")

    failure(refuse, "ValueError (raised) str")
    with pytest.raises(ValueError, match="refused"), leak_check(VALUE):
        raise ValueError(f"quantity {CLEAN} refused")


# AC-002-1d: a check that inspected nothing fails


def test_an_empty_block_fails_saying_it_inspected_nothing():
    with pytest.raises(AssertionError, match="inspected nothing"), leak_check(VALUE):
        pass


def test_a_block_whose_only_action_is_inspecting_a_clean_object_passes():
    with leak_check(VALUE) as check:
        check.inspect(CLEAN)


def test_the_planted_values_are_checked_at_the_call():
    with pytest.raises(ValueError, match="at least one"):
        leak_check()
    with pytest.raises(ValueError, match="non-empty"):
        leak_check(VALUE, "")


def test_the_records_stay_readable_after_the_block():
    with leak_check(VALUE) as check:
        logging.getLogger("tests.request").debug("one %s", CLEAN)
        logging.getLogger("httpx2").info("two")

    assert [(r.name, r.levelname, r.getMessage()) for r in check.records] == [
        ("tests.request", "DEBUG", f"one {CLEAN}"),
        ("httpx2", "INFO", "two"),
    ]


# AC-002-1f: the logging state is as before, after a pass, a failure and a leaving exception


def test_the_logging_state_is_restored_whatever_the_block_does(
    quiet: logging.Logger, warning_only: None
):
    logging.disable(logging.INFO)
    try:
        before = logging_state()

        passes(lambda: quiet.debug("clean"))
        assert logging_state() == before

        failure(lambda: quiet.debug("%s", VALUE))
        assert logging_state() == before

        with pytest.raises(SyntheticError), leak_check(VALUE):
            raise SyntheticError(CLEAN)
        assert logging_state() == before

        with pytest.raises(AssertionError), leak_check(VALUE):
            raise SyntheticError(VALUE)
        assert logging_state() == before
    finally:
        logging.disable(logging.NOTSET)
