"""The final-gate tool's step table: every step it runs, in the order it runs them.

Each step's name is the one its step line uses and the run sheet lists. The account reads come
first, then the refresh after a real 401, so a refused refresh stops the run before any order; then
the resting stock orders (the limit buy's price written once more with trailing zeros among them),
the tax-lot sell, the read-only option checks, the equity option, the stock round trips, the crypto
section (the no-crypto-account check, #90, or the crypto orders once a crypto account exists), the
official Crypto Trading API's orders and reads on the owner's key file, a v2 limit buy through the
raw POST among them, the watchlist writes (a temporary list created, a duplicate of its name tried,
the list renamed and deleted), the product orders, the $1 deposit, the $1 withdrawal and the $1
internal transfer to a second account of the login. The XSP orders are last, the buy limit by option
id first, so its expected rejection costs no other order; the buy limit with the quantity ``"1.0"``
follows the order it repeats, taking Robinhood's refusal as its answer. The SPX debit spreads close
the run: the on-tick control, then, on the same two legs, the spread whose net price is off every
tick, then the spread at $3.05, on the multi-leg tick and off the legs', on two legs of its own.
They belong to the XSP part, so the XSP buy limit's rejection ends them too. A step's session is the
market session its order needs to rest or fill. Resting stock orders need none: they are sent good
for the day, the library's default, and one placed outside regular hours waits for the next open.
The extended-hours limit needs the extended session, the option orders and the stock round trips
need regular hours, and the read-only checks, the refresh, the crypto steps, the official API's
steps and the watchlist writes need none.
"""

import enum
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Final

from greenrobin_stocks._crypto_trading_api.order_vocabulary import TIMES_IN_FORCE
from tests.integration.final_gate.safeguards import (
    Session,
)

POLL_SECONDS: Final = 2
"""How long the run waits between two reads of what it waits on, at every wait."""


class Section(enum.Enum):
    """The part of the run a step belongs to."""

    READS = "reads"
    SESSION = "session"
    RESTING = "resting"
    TAX_LOT = "tax lot"
    OPTION_READS = "option reads"
    OPTION = "option"
    ROUND_TRIPS = "round trips"
    CRYPTO = "crypto"
    CRYPTO_TRADING_API = "crypto trading API"
    WATCHLISTS = "watchlists"
    PRODUCT = "product"
    TRANSFERS = "transfers"
    INDEX_OPTIONS = "index options"
    """XSP's orders and the debit spreads, on XSP and SPX: index options."""


class GateSection(enum.Enum):
    """A section a run can be told to run; ``--only`` takes its value.

    The read-only checks are :attr:`READS`, which every run goes through. :attr:`SESSION` and
    :attr:`WATCHLISTS` place no order: they renew the session after a real 401 and write a
    temporary watchlist.
    """

    READS = "reads"
    STOCK_ORDERS = "stock-orders"
    OPTION_ORDERS = "option-orders"
    CRYPTO = "crypto"
    CRYPTO_TRADING_API = "crypto-trading-api"
    TRANSFERS = "transfers"
    PRODUCTS = "products"
    SESSION = "session"
    WATCHLISTS = "watchlists"


GATE_SECTIONS: Final[Mapping[Section, GateSection]] = {
    Section.READS: GateSection.READS,
    Section.SESSION: GateSection.SESSION,
    Section.RESTING: GateSection.STOCK_ORDERS,
    Section.TAX_LOT: GateSection.STOCK_ORDERS,
    Section.OPTION_READS: GateSection.READS,
    Section.OPTION: GateSection.OPTION_ORDERS,
    Section.ROUND_TRIPS: GateSection.STOCK_ORDERS,
    Section.CRYPTO: GateSection.CRYPTO,
    Section.CRYPTO_TRADING_API: GateSection.CRYPTO_TRADING_API,
    Section.WATCHLISTS: GateSection.WATCHLISTS,
    Section.PRODUCT: GateSection.PRODUCTS,
    Section.TRANSFERS: GateSection.TRANSFERS,
    Section.INDEX_OPTIONS: GateSection.OPTION_ORDERS,
}
"""The selectable section of each part of the run."""


@dataclass(frozen=True)
class Step:
    """One step of the run.

    Attributes:
        name: The name its step line and the run sheet use.
        section: The part of the run it belongs to.
        session: The market session its order needs.
    """

    name: str
    section: Section
    session: Session


ACCOUNT_READS: Final = Step("account reads", Section.READS, Session.NONE)
CONFIRMATION: Final = Step("confirmation", Section.READS, Session.NONE)
"""The one screen the owner approves after the account reads, before any order; not a row of
:data:`STEPS`, which lists the steps with a step line."""
REFRESH_AFTER_401: Final = Step("refresh after a real 401", Section.SESSION, Session.NONE)
LIMIT_BUY: Final = Step("limit buy", Section.RESTING, Session.NONE)
LIMIT_BUY_TRAILING_ZEROS: Final = Step(
    "limit buy with trailing zeros", Section.RESTING, Session.NONE
)
LIMIT_SELL: Final = Step("limit sell", Section.RESTING, Session.NONE)
STOP_LOSS_SELL: Final = Step("stop-loss sell", Section.RESTING, Session.NONE)
STOP_LIMIT_BUY: Final = Step("stop-limit buy", Section.RESTING, Session.NONE)
TRAILING_STOP_SELL: Final = Step("trailing-stop sell", Section.RESTING, Session.NONE)
EXTENDED_HOURS_LIMIT_BUY: Final = Step(
    "extended-hours limit buy", Section.RESTING, Session.EXTENDED
)
TAX_LOT_SELL: Final = Step("tax-lot limit sell", Section.TAX_LOT, Session.NONE)
OPTION_MARKET_DATA: Final = Step("option market data batches", Section.OPTION_READS, Session.NONE)
OPTION_FINDER: Final = Step("option finder by strike and type", Section.OPTION_READS, Session.NONE)
INDEX_CHAIN: Final = Step("index chain", Section.OPTION_READS, Session.NONE)
OPTION_ORDER_FILTER: Final = Step(
    "option orders account filter", Section.OPTION_READS, Session.NONE
)
EQUITY_OPTION_BUY: Final = Step("equity option limit buy", Section.OPTION, Session.REGULAR)
PENNY_ROUND_TRIP: Final = Step("penny round trip", Section.ROUND_TRIPS, Session.REGULAR)
FRACTIONAL_ROUND_TRIP: Final = Step("fractional round trip", Section.ROUND_TRIPS, Session.REGULAR)
# The live proof of issue #90's fix: without a crypto account, a crypto order raises before
# anything is sent.
NO_CRYPTO_ACCOUNT_CHECK: Final = Step("no crypto account check", Section.CRYPTO, Session.NONE)
CRYPTO_LIMIT_BUY: Final = Step("crypto limit buy", Section.CRYPTO, Session.NONE)
CRYPTO_ROUND_TRIP: Final = Step("crypto round trip", Section.CRYPTO, Session.NONE)
CRYPTO_API_LIMIT_BUY: Final = Step("crypto API limit buy", Section.CRYPTO_TRADING_API, Session.NONE)
CRYPTO_API_DUPLICATE: Final = Step(
    "crypto API duplicate client order id", Section.CRYPTO_TRADING_API, Session.NONE
)
CRYPTO_API_STATE_FILTER: Final = Step(
    "crypto API state filter reads", Section.CRYPTO_TRADING_API, Session.NONE
)
CRYPTO_API_CANCEL: Final = Step("crypto API cancel", Section.CRYPTO_TRADING_API, Session.NONE)
CRYPTO_API_STOPS: Final = tuple(
    Step(f"crypto API stop-loss buy {time_in_force}", Section.CRYPTO_TRADING_API, Session.NONE)
    for time_in_force in TIMES_IN_FORCE
)
"""One stop-loss buy per time in force the library takes, in its order."""
CRYPTO_API_RAW_LIMIT_BUY: Final = Step(
    "crypto API raw v2 limit buy", Section.CRYPTO_TRADING_API, Session.NONE
)
CRYPTO_API_COOKIES: Final = Step("crypto API cookies", Section.CRYPTO_TRADING_API, Session.NONE)
CRYPTO_API_ORDER_STATES: Final = Step(
    "crypto API order states", Section.CRYPTO_TRADING_API, Session.NONE
)
WATCHLIST_CREATE: Final = Step("watchlist create", Section.WATCHLISTS, Session.NONE)
WATCHLIST_DUPLICATE: Final = Step("watchlist duplicate create", Section.WATCHLISTS, Session.NONE)
WATCHLIST_RENAME: Final = Step("watchlist rename", Section.WATCHLISTS, Session.NONE)
WATCHLIST_DELETE: Final = Step("watchlist delete", Section.WATCHLISTS, Session.NONE)
PRODUCT_ORDER: Final = Step("product order", Section.PRODUCT, Session.NONE)
DEPOSIT: Final = Step("$1 deposit", Section.TRANSFERS, Session.NONE)
WITHDRAWAL: Final = Step("$1 withdrawal", Section.TRANSFERS, Session.NONE)
INTERNAL_TRANSFER: Final = Step("$1 internal transfer", Section.TRANSFERS, Session.NONE)
XSP_BUY: Final = Step("XSP buy limit", Section.INDEX_OPTIONS, Session.REGULAR)
XSP_CONTRACT_BUY: Final = Step("XSP buy limit by contract", Section.INDEX_OPTIONS, Session.REGULAR)
XSP_QUANTITY_BUY: Final = Step(
    "XSP buy limit with quantity 1.0", Section.INDEX_OPTIONS, Session.REGULAR
)
XSP_STOP_LIMIT_BUY: Final = Step("XSP stop-limit buy", Section.INDEX_OPTIONS, Session.REGULAR)
XSP_DEBIT_SPREAD: Final = Step("XSP debit spread", Section.INDEX_OPTIONS, Session.REGULAR)
SPX_CONTROL_SPREAD: Final = Step(
    "SPX debit spread on the tick", Section.INDEX_OPTIONS, Session.REGULAR
)
SPX_OFF_TICK_SPREAD: Final = Step(
    "SPX debit spread off the tick", Section.INDEX_OPTIONS, Session.REGULAR
)
SPX_SCHEDULE_SPREAD: Final = Step(
    "SPX debit spread at $3.05", Section.INDEX_OPTIONS, Session.REGULAR
)

STEPS: Final[tuple[Step, ...]] = (
    ACCOUNT_READS,
    REFRESH_AFTER_401,
    LIMIT_BUY,
    LIMIT_BUY_TRAILING_ZEROS,
    LIMIT_SELL,
    STOP_LOSS_SELL,
    STOP_LIMIT_BUY,
    TRAILING_STOP_SELL,
    EXTENDED_HOURS_LIMIT_BUY,
    TAX_LOT_SELL,
    OPTION_MARKET_DATA,
    OPTION_FINDER,
    INDEX_CHAIN,
    OPTION_ORDER_FILTER,
    EQUITY_OPTION_BUY,
    PENNY_ROUND_TRIP,
    FRACTIONAL_ROUND_TRIP,
    NO_CRYPTO_ACCOUNT_CHECK,
    CRYPTO_LIMIT_BUY,
    CRYPTO_ROUND_TRIP,
    CRYPTO_API_LIMIT_BUY,
    CRYPTO_API_DUPLICATE,
    CRYPTO_API_STATE_FILTER,
    CRYPTO_API_CANCEL,
    *CRYPTO_API_STOPS,
    CRYPTO_API_RAW_LIMIT_BUY,
    CRYPTO_API_COOKIES,
    CRYPTO_API_ORDER_STATES,
    WATCHLIST_CREATE,
    WATCHLIST_DUPLICATE,
    WATCHLIST_RENAME,
    WATCHLIST_DELETE,
    PRODUCT_ORDER,
    DEPOSIT,
    WITHDRAWAL,
    INTERNAL_TRANSFER,
    XSP_BUY,
    XSP_CONTRACT_BUY,
    XSP_QUANTITY_BUY,
    XSP_STOP_LIMIT_BUY,
    XSP_DEBIT_SPREAD,
    SPX_CONTROL_SPREAD,
    SPX_OFF_TICK_SPREAD,
    SPX_SCHEDULE_SPREAD,
)
"""Every step, in run order; the run sheet lists the same names in the same order."""
