"""The final-gate tool's failure handler that lets a lost session through.

A ``FullLoginRequiredError`` must stop the run, which then prints the setup command and the
orders still open: a broad handler that caught it would turn a lost session into a skip, an
empty read or a stop with the wrong cause. A read or call whose failure the tool turns into a
value, a skip or a stop goes through :func:`attempt`. An approval window's ``try`` keeps its own
``except FullLoginRequiredError: raise``, since it holds the window and other handlers that must
see the error in order; ``test_final_gate_handlers.py`` holds every handler to the rule.
"""

from collections.abc import Callable
from typing import TypeVar

from greenrobin_stocks import FullLoginRequiredError

_T = TypeVar("_T")
_U = TypeVar("_U")


def attempt(call: Callable[[], _T], failed: Callable[[Exception], _U]) -> _T | _U:
    """Give ``call()``, or ``failed(exc)`` when it raises anything but a lost session.

    Args:
        call: The read or call.
        failed: What a failure gives instead; it may raise, as a skip or a stop does.

    Returns:
        What ``call`` returned, or what ``failed`` made of its failure.

    Raises:
        FullLoginRequiredError: The session can't be renewed; it passes through untouched.
    """
    try:
        return call()
    except FullLoginRequiredError:
        raise
    except Exception as exc:
        return failed(exc)
