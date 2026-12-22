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
follows the order it repeats, taking Robinhood's refusal as its answer. The debit spreads close the
run, after every single-leg XSP order: SPX's on-tick control, then SPX's spread at 3.03, off every
tick, which the library refuses before sending, so it places nothing, then the XSP spread, then
SPX's spread at $3.05, on the multi-leg tick and off the legs', on the off-tick spread's two legs.
The off-tick spread and the spread at $3.05 are checked for more than ``COST_CAP``, and no
single-leg order, whose refusal stops the run, follows either. The spreads belong to the XSP part,
so the XSP buy limit's rejection ends them too. A step's session is the market session its order
needs to rest or fill. Resting stock orders need none: they are sent good for the day, the
library's default, and one placed outside regular hours waits for the next open.
The extended-hours limit needs the extended session, the option orders and the stock round trips
need regular hours, and the read-only checks, the refresh, the crypto steps, the official API's
steps and the watchlist writes need none.
"""

import enum
from dataclasses import dataclass
from typing import Final

from greenrobin_stocks._crypto_trading_api.order_vocabulary import TIMES_IN_FORCE
from tests.integration.final_gate.safeguards import (
    Session,
)

POLL_SECONDS: Final = 2
"""How long the run waits between two reads of what it waits on, at every wait."""


class GateSection(enum.Enum):
    """A section a run can be told to run; ``--only`` takes its value.

    The read-only checks, the account reads and the option checks, are :attr:`READS`, which
    every run goes through. :attr:`STOCK_ORDERS` holds the resting orders, the tax-lot sell and
    the stock round trips; :attr:`OPTION_ORDERS` the equity option and the index options
    (:data:`INDEX_OPTION_STEPS`). :attr:`SESSION` and :attr:`WATCHLISTS` place no order: they
    renew the session after a real 401 and write a temporary watchlist.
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


@dataclass(frozen=True)
class Step:
    """One step of the run.

    Attributes:
        name: The name its step line and the run sheet use.
        section: The section it belongs to, which ``--only`` names to run it.
        session: The market session its order needs.
    """

    name: str
    section: GateSection
    session: Session


ACCOUNT_READS: Final = Step("account reads", GateSection.READS, Session.NONE)
CONFIRMATION: Final = Step("confirmation", GateSection.READS, Session.NONE)
"""The one screen the owner approves after the account reads, before any order; not a row of
:data:`STEPS`, which lists the steps with a step line."""
REFRESH_AFTER_401: Final = Step("refresh after a real 401", GateSection.SESSION, Session.NONE)
LIMIT_BUY: Final = Step("limit buy", GateSection.STOCK_ORDERS, Session.NONE)
LIMIT_BUY_TRAILING_ZEROS: Final = Step(
    "limit buy with trailing zeros", GateSection.STOCK_ORDERS, Session.NONE
)
LIMIT_SELL: Final = Step("limit sell", GateSection.STOCK_ORDERS, Session.NONE)
STOP_LOSS_SELL: Final = Step("stop-loss sell", GateSection.STOCK_ORDERS, Session.NONE)
STOP_LIMIT_BUY: Final = Step("stop-limit buy", GateSection.STOCK_ORDERS, Session.NONE)
TRAILING_STOP_SELL: Final = Step("trailing-stop sell", GateSection.STOCK_ORDERS, Session.NONE)
EXTENDED_HOURS_LIMIT_BUY: Final = Step(
    "extended-hours limit buy", GateSection.STOCK_ORDERS, Session.EXTENDED
)
TAX_LOT_SELL: Final = Step("tax-lot limit sell", GateSection.STOCK_ORDERS, Session.NONE)
OPTION_MARKET_DATA: Final = Step("option market data batches", GateSection.READS, Session.NONE)
OPTION_FINDER: Final = Step("option finder by strike and type", GateSection.READS, Session.NONE)
INDEX_CHAIN: Final = Step("index chain", GateSection.READS, Session.NONE)
OPTION_ORDER_FILTER: Final = Step("option orders account filter", GateSection.READS, Session.NONE)
EQUITY_OPTION_BUY: Final = Step(
    "equity option limit buy", GateSection.OPTION_ORDERS, Session.REGULAR
)
PENNY_ROUND_TRIP: Final = Step("penny round trip", GateSection.STOCK_ORDERS, Session.REGULAR)
FRACTIONAL_ROUND_TRIP: Final = Step(
    "fractional round trip", GateSection.STOCK_ORDERS, Session.REGULAR
)
# The live proof of issue #90's fix: without a crypto account, a crypto order raises before
# anything is sent.
NO_CRYPTO_ACCOUNT_CHECK: Final = Step("no crypto account check", GateSection.CRYPTO, Session.NONE)
CRYPTO_LIMIT_BUY: Final = Step("crypto limit buy", GateSection.CRYPTO, Session.NONE)
CRYPTO_ROUND_TRIP: Final = Step("crypto round trip", GateSection.CRYPTO, Session.NONE)
CRYPTO_API_LIMIT_BUY: Final = Step(
    "crypto API limit buy", GateSection.CRYPTO_TRADING_API, Session.NONE
)
CRYPTO_API_DUPLICATE: Final = Step(
    "crypto API duplicate client order id", GateSection.CRYPTO_TRADING_API, Session.NONE
)
CRYPTO_API_STATE_FILTER: Final = Step(
    "crypto API state filter reads", GateSection.CRYPTO_TRADING_API, Session.NONE
)
CRYPTO_API_CANCEL: Final = Step("crypto API cancel", GateSection.CRYPTO_TRADING_API, Session.NONE)
CRYPTO_API_STOPS: Final = tuple(
    Step(f"crypto API stop-loss buy {time_in_force}", GateSection.CRYPTO_TRADING_API, Session.NONE)
    for time_in_force in TIMES_IN_FORCE
)
"""One stop-loss buy per time in force the library takes, in its order."""
CRYPTO_API_RAW_LIMIT_BUY: Final = Step(
    "crypto API raw v2 limit buy", GateSection.CRYPTO_TRADING_API, Session.NONE
)
CRYPTO_API_COOKIES: Final = Step("crypto API cookies", GateSection.CRYPTO_TRADING_API, Session.NONE)
CRYPTO_API_ORDER_STATES: Final = Step(
    "crypto API order states", GateSection.CRYPTO_TRADING_API, Session.NONE
)
WATCHLIST_CREATE: Final = Step("watchlist create", GateSection.WATCHLISTS, Session.NONE)
WATCHLIST_DUPLICATE: Final = Step(
    "watchlist duplicate create", GateSection.WATCHLISTS, Session.NONE
)
WATCHLIST_RENAME: Final = Step("watchlist rename", GateSection.WATCHLISTS, Session.NONE)
WATCHLIST_DELETE: Final = Step("watchlist delete", GateSection.WATCHLISTS, Session.NONE)
PRODUCT_ORDER: Final = Step("product order", GateSection.PRODUCTS, Session.NONE)
DEPOSIT: Final = Step("$1 deposit", GateSection.TRANSFERS, Session.NONE)
WITHDRAWAL: Final = Step("$1 withdrawal", GateSection.TRANSFERS, Session.NONE)
INTERNAL_TRANSFER: Final = Step("$1 internal transfer", GateSection.TRANSFERS, Session.NONE)
XSP_BUY: Final = Step("XSP buy limit", GateSection.OPTION_ORDERS, Session.REGULAR)
XSP_CONTRACT_BUY: Final = Step(
    "XSP buy limit by contract", GateSection.OPTION_ORDERS, Session.REGULAR
)
XSP_QUANTITY_BUY: Final = Step(
    "XSP buy limit with quantity 1.0", GateSection.OPTION_ORDERS, Session.REGULAR
)
XSP_STOP_LIMIT_BUY: Final = Step("XSP stop-limit buy", GateSection.OPTION_ORDERS, Session.REGULAR)
XSP_DEBIT_SPREAD: Final = Step("XSP debit spread", GateSection.OPTION_ORDERS, Session.REGULAR)
SPX_CONTROL_SPREAD: Final = Step(
    "SPX debit spread on the tick", GateSection.OPTION_ORDERS, Session.REGULAR
)
SPX_OFF_TICK_SPREAD: Final = Step(
    "SPX debit spread off the tick", GateSection.OPTION_ORDERS, Session.REGULAR
)
SPX_SCHEDULE_SPREAD: Final = Step(
    "SPX debit spread at $3.05", GateSection.OPTION_ORDERS, Session.REGULAR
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
    SPX_CONTROL_SPREAD,
    SPX_OFF_TICK_SPREAD,
    XSP_DEBIT_SPREAD,
    SPX_SCHEDULE_SPREAD,
)
"""Every step, in run order; the run sheet lists the same names in the same order."""

OPTION_READ_STEPS: Final[tuple[Step, ...]] = (
    OPTION_MARKET_DATA,
    OPTION_FINDER,
    INDEX_CHAIN,
    OPTION_ORDER_FILTER,
)
"""The read-only option checks, in run order; they belong to :attr:`GateSection.READS`."""

INDEX_OPTION_STEPS: Final[tuple[Step, ...]] = (
    XSP_BUY,
    XSP_CONTRACT_BUY,
    XSP_QUANTITY_BUY,
    XSP_STOP_LIMIT_BUY,
    SPX_CONTROL_SPREAD,
    SPX_OFF_TICK_SPREAD,
    XSP_DEBIT_SPREAD,
    SPX_SCHEDULE_SPREAD,
)
"""XSP's orders and the debit spreads, on XSP and SPX, in run order: the index options of
:attr:`GateSection.OPTION_ORDERS`."""
