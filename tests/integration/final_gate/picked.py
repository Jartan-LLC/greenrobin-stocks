"""The final-gate run's picks, as one value: every instrument the chosen sections send.

The run picks once, after the account reads (``run._Run._pick``), and hands this value to the
confirmation screen and to the sections it builds. A section is built from the value's fields, so
it can't be built before the picks exist. The rules each pick follows are ``picks.py``'s.
"""

from collections.abc import Mapping
from dataclasses import dataclass

from greenrobin_stocks import OptionInstrument, OptionTickSchedule
from tests.integration.final_gate.picks import Pick
from tests.integration.final_gate.spreads import SpreadLegs


@dataclass(frozen=True, kw_only=True)
class Picks:
    """The instrument of each role, as the run picked or was given it.

    Attributes:
        stock: The stock of the resting orders and the penny round trip.
        fractional: The stock of the fractional round trip.
        pair: The crypto pair's asset code.
        option: The equity option; picked as none when the option orders don't run.
        xsp_pick: The XSP option, which the read-only option checks need on every run.
        xsp: The XSP option's instrument, or ``None`` when no contract met the rule.
        spread_legs: The bought and sold legs of each spread, by the legs it sends; empty
            unless the option orders run on an account that takes spreads.
        multilegs: The chain's multi-leg tick schedule each spread's legs are priced on, by
            the legs it sends; a legs entry without one has no schedule.
        shown: The picks the confirmation screen lists, in its order.
    """

    stock: str
    fractional: str
    pair: str
    option: Pick
    xsp_pick: Pick
    xsp: OptionInstrument | None
    spread_legs: Mapping[SpreadLegs, tuple[Pick, Pick]]
    multilegs: Mapping[SpreadLegs, OptionTickSchedule | None]
    shown: tuple[Pick, ...]
