"""The legs' options: every leg's lookup checks before any leg's request, then the requests.

:func:`resolve_spread_legs` runs in two passes. The first creates each leg's lookup and
advances it to its first effect, which runs the lookup's own input checks and performs
nothing: a refusal of any leg's ``expiration_date``, ``strike`` or ``option_id`` raises
before any leg's request, the first refused leg's in leg order. The second performs each
leg's requests in leg order, forwarding what the driver sends back, throws in and closes
exactly as ``yield from`` does. Whatever leaves the resolver, every lookup it created and
didn't finish is closed, so none is left suspended.

The first pass primes the legs in reverse order. Advancing a lookup to its first effect
sets the request path's context variables before the effect (the send gate the ``httpx2``
record filter reads), and each is reset when its routine resumes. The second pass resumes
the legs in leg order, so priming them in reverse makes every reset undo the most recent
set, as nested ``yield from`` would: each send runs with its own gate, and the caller's
context is left as it was found.
"""

from collections.abc import Sequence
from typing import cast

from greenrobin_stocks._core import ClientState, Effect, Routine
from greenrobin_stocks._market_data import IncompleteResponseError
from greenrobin_stocks._option_orders._placement import find_option
from greenrobin_stocks._option_orders._spreads.legs import SpreadLeg, repeated_option
from greenrobin_stocks._options import OptionInstrument


def resolve_spread_legs(
    state: ClientState, legs: Sequence[SpreadLeg]
) -> Routine[list[OptionInstrument]]:
    """Find each leg's option, checking every leg's lookup before any leg's request.

    Args:
        state: The client's state.
        legs: The checked legs, in order.

    Returns:
        One found option per leg, in leg order.

    Raises:
        TypeError: A leg's lookup refuses an input's type; nothing is sent.
        ValueError: A leg's lookup refuses an input; nothing is sent.
        OptionNotFoundError: A leg's lookup raises it; every lookup error passes unchanged
            and stops the later legs' requests.
    """
    routines: list[Routine[OptionInstrument]] = []
    held: list[tuple[Effect | None, OptionInstrument | None]] = []
    try:
        routines = [find_option(state, leg.target) for leg in legs]
        held = _prime_in_reverse(routines)
        found: list[OptionInstrument] = []
        for routine, (effect, option) in zip(routines, held, strict=True):
            if effect is None:
                found.append(cast("OptionInstrument", option))
            else:
                found.append((yield from _complete(routine, effect)))
        return found
    finally:
        # In leg order, the reverse of priming. Closing a finished routine does nothing; an
        # unfinished one runs its cleanup.
        for routine in routines:
            routine.close()


def _prime_in_reverse(
    routines: Sequence[Routine[OptionInstrument]],
) -> list[tuple[Effect | None, OptionInstrument | None]]:
    """Prime every routine, last first, then raise the first refusal in leg order, if any."""
    held: list[tuple[Effect | None, OptionInstrument | None]] = [(None, None)] * len(routines)
    refusal: Exception | None = None
    for position in reversed(range(len(routines))):
        try:
            held[position] = _prime(routines[position])
        except Exception as exc:
            refusal = exc
    if refusal is not None:
        raise refusal
    return held


def _prime(routine: Routine[OptionInstrument]) -> tuple[Effect | None, OptionInstrument | None]:
    """Advance ``routine`` to its first effect, or to its result when it has none."""
    try:
        return next(routine), None
    except StopIteration as stop:
        return None, cast("OptionInstrument", stop.value)


def _complete(routine: Routine[OptionInstrument], effect: Effect) -> Routine[OptionInstrument]:
    """Run a primed ``routine`` from its held ``effect``, as ``yield from`` would."""
    while True:
        answer: object = None
        failure: BaseException | None = None
        try:
            answer = yield effect
        except GeneratorExit:
            routine.close()
            raise
        except BaseException as exc:
            failure = exc
        try:
            effect = routine.send(answer) if failure is None else routine.throw(failure)
        except StopIteration as stop:
            return cast("OptionInstrument", stop.value)


def check_distinct_options(legs: Sequence[SpreadLeg], options: Sequence[OptionInstrument]) -> None:
    """Refuse two legs whose lookups found the same option.

    Args:
        legs: The checked legs, in order.
        options: The option found for each leg, in leg order.

    Raises:
        IncompleteResponseError: A found option has no ``id``.
        ValueError: Two legs found the same option; the first such pair is named.
    """
    seen: dict[str, int] = {}
    for leg, option in zip(legs, options, strict=True):
        if option.id is None:
            raise IncompleteResponseError("id")
        key = option.id.lower()
        if key in seen:
            raise repeated_option(seen[key], leg.index)
        seen[key] = leg.index


def found_option_urls(options: Sequence[OptionInstrument]) -> list[str]:
    """Read each found option's ``url``, the leg's ``option`` in the order body.

    Args:
        options: The option found for each leg, in leg order.

    Returns:
        Each option's ``url``, in leg order.

    Raises:
        IncompleteResponseError: A found option has no ``url``.
    """
    urls: list[str] = []
    for option in options:
        if option.url is None:
            raise IncompleteResponseError("url")
        urls.append(option.url)
    return urls
