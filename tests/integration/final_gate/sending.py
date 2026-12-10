"""The one way the final gate sends a request that places an order or moves money.

``send_once`` arms the approval gate for the request, lets it out on its own typed approval and
never resends it, a 401's resend included, and gives the call's answer or :class:`NotSent`.
:attr:`NotSent.may_have_been_taken` is the one rule for whether Robinhood may hold a request
that failed: the order desk, the official API's orders and the transfers each word their line
from it.
"""

from collections.abc import Callable
from dataclasses import dataclass
from typing import TypeVar

import httpx2

from greenrobin_stocks import FullLoginRequiredError
from tests.integration.final_gate.gate import Armed, Declined, Gate, window_approved
from tests.integration.final_gate.output import Screen
from tests.integration.final_gate.refusals import (
    sent_nothing,
)

_T = TypeVar("_T")


@dataclass(frozen=True)
class NotSent:
    """A call that gave no answer: the owner declined a screen, or the call raised.

    Attributes:
        window: The approval window, or ``None`` when the step raised before it opened.
        error: What the call raised; ``None`` when the owner declined.
    """

    window: Armed | None
    error: Exception | None

    @property
    def may_have_been_taken(self) -> bool:
        """Whether Robinhood may hold the request: approved, and not known to have changed nothing.

        ``refusals.sent_nothing`` says which failures are known to have changed nothing: a
        refusal, or a send that never connected.
        """
        if self.error is None or not window_approved(self.window):
            return False
        return not sent_nothing(self.error)


def send_once(  # noqa: PLR0913 -- the gate, the request's screen and call, and its window's terms
    gate: Gate,
    screen: Screen,
    call: Callable[[], _T],
    *,
    on_approve: Callable[[], None],
    approvals: int = 1,
    restamp: Callable[[httpx2.Request], None] | None = None,
    on_interrupt: Callable[[Armed | None], None] | None = None,
) -> _T | NotSent:
    """Make a call once, each of its requests on its own typed approval and never resent.

    Args:
        gate: The approval gate.
        screen: What each approval screen shows.
        call: The call.
        on_approve: Runs at each approval, before its request is let out.
        approvals: How many distinct requests the call sends.
        restamp: Signs an approved request again just after its approval, or ``None``.
        on_interrupt: Runs with the window when anything but an ``Exception`` interrupts the
            call, such as a Ctrl-C, before it is raised again.

    Returns:
        The call's answer, or :class:`NotSent` when the owner declined or the call raised.

    Raises:
        FullLoginRequiredError: The session can't be renewed; the run stops on it.
    """
    window: Armed | None = None
    try:
        # From the typed approval on, the request may go out whatever happens next. One
        # approval lets one request out: a 401's resend would be a second.
        with gate.armed(
            screen, resend=False, approvals=approvals, on_approve=on_approve, restamp=restamp
        ) as window:
            return call()
    except Declined:
        return NotSent(window, None)
    except FullLoginRequiredError:
        raise
    except Exception as exc:
        return NotSent(window, exc)
    except BaseException:
        if on_interrupt is not None:
            on_interrupt(window)
        raise
