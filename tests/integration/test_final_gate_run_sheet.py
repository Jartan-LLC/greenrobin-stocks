"""The final-gate run sheet, offline: its steps against the tool's step table, and its content.

The tool reads nothing from the run sheet, so only its ``## Steps`` section is compared, up to
the next ``##`` heading: a section appended after it changes no step. The pick thresholds it
gives are compared with the constants that hold them, and each step's ``Expected answer:``
items with the outcome words its runner writes (:func:`outcome_disagreements`). The file is
read inside each test, never at import.
"""

import importlib
import re
import sys
from collections.abc import Mapping
from http import HTTPStatus
from pathlib import Path
from typing import Final

import pytest

from greenrobin_stocks import RequestRefusedError
from tests.integration.final_gate import (
    bank_link,
    crypto,
    crypto_trading_api,
    internal_transfer,
    option_reads,
    product_section,
    refresh_check,
    spread_prices,
    stock_section,
    watchlists,
    withdrawal,
)
from tests.integration.final_gate.command import parse_arguments
from tests.integration.final_gate.confirmation import NO_OPTIONS_LEVEL
from tests.integration.final_gate.internal_transfer import READ_BACK_SECONDS
from tests.integration.final_gate.option_section import XSP_INCOMPLETE
from tests.integration.final_gate.orders import CASH_SHORT, OUTSIDE_SESSION, XSP_HELD_BACK
from tests.integration.final_gate.output import (
    DECLINED,
    FILLED,
    HELD,
    NOT_SENT,
    PARKED,
    RAISED_BEFORE_SENDING,
    RESTED,
    body_keys,
    error_kind,
    failed,
    rejected,
    skipped,
)
from tests.integration.final_gate.picks import (
    COST_CAP,
    DAYS_OUT,
    MIN_BID,
    NO_USABLE_CONTRACT,
    OVER_CAP,
    SCHEDULE_COST_CAP,
)
from tests.integration.final_gate.safeguards import (
    NO_QUOTE,
    STOP_TICKS,
    TOO_NEAR,
)
from tests.integration.final_gate.spread_prices import (
    SCHEDULE_HELD_PRICE,
)
from tests.integration.final_gate.spread_section import CONTROL_NOT_RESTED
from tests.integration.final_gate.spreads import HOLD_SECONDS, STATE_WAIT_SECONDS
from tests.integration.final_gate.steps import (
    ACCOUNT_READS,
    CRYPTO_API_CANCEL,
    CRYPTO_API_COOKIES,
    CRYPTO_API_DUPLICATE,
    CRYPTO_API_LIMIT_BUY,
    CRYPTO_API_ORDER_STATES,
    CRYPTO_API_RAW_LIMIT_BUY,
    CRYPTO_API_STATE_FILTER,
    CRYPTO_API_STOPS,
    CRYPTO_LIMIT_BUY,
    CRYPTO_ROUND_TRIP,
    DEPOSIT,
    EQUITY_OPTION_BUY,
    EXTENDED_HOURS_LIMIT_BUY,
    FRACTIONAL_ROUND_TRIP,
    INDEX_CHAIN,
    INDEX_OPTION_STEPS,
    INTERNAL_TRANSFER,
    LIMIT_BUY,
    LIMIT_BUY_TRAILING_ZEROS,
    LIMIT_SELL,
    NO_CRYPTO_ACCOUNT_CHECK,
    OPTION_FINDER,
    OPTION_MARKET_DATA,
    OPTION_ORDER_FILTER,
    PENNY_ROUND_TRIP,
    PRODUCT_ORDER,
    REFRESH_AFTER_401,
    SPX_CONTROL_SPREAD,
    SPX_OFF_TICK_SPREAD,
    SPX_SCHEDULE_SPREAD,
    STEPS,
    STOP_LIMIT_BUY,
    STOP_LOSS_SELL,
    TAX_LOT_SELL,
    TRAILING_STOP_SELL,
    WATCHLIST_CREATE,
    WATCHLIST_DELETE,
    WATCHLIST_DUPLICATE,
    WATCHLIST_RENAME,
    WITHDRAWAL,
    XSP_BUY,
    XSP_CONTRACT_BUY,
    XSP_DEBIT_SPREAD,
    XSP_QUANTITY_BUY,
    XSP_STOP_LIMIT_BUY,
    Step,
)
from tests.integration.final_gate.transfer_day import INTERNAL_TRANSFERS_A_DAY
from tests.integration.report import NO_STATUS

pytestmark = pytest.mark.unit

RUN_SHEET = Path(__file__).with_name("final_gate_run_sheet.md")
STEPS_HEADING = "## Steps"
CRYPTO_GATES_HEADING = "## The crypto gates"
ITEM_PREFIX = "- "
NAME_END = " — "
NESTED_LABELS = ("Purpose:", "Safeguard:", "Session:", "Expected answer:")

NAMED_TERMS = (
    "#44",
    "#46",
    "#47",
    "#90",
    "tax-lot limit sell",
    "XSP buy limit",
    "product order",
    "$1 deposit",
    "account_id",
)

CRYPTO_GATES_IN_ORDER = (
    "crypto-section-alone run",
    "the owner opens the crypto account",
    "the full final gate",
)
"""The gates' order: #90's proof alone first, then the account, then the full gate."""

EXPECTED_LABEL = "  - Expected answer:"
NESTED_LABEL = "  - "
SPAN = re.compile(r"`([^`]+)`")
PLACEHOLDER = r"<[^<>]*>"
SEPARATOR = r"[\s,;:()\[\]]"
"""What a runner writes between its outcome words: commas, semicolons, colons, brackets, spaces."""

_REFUSAL: Final = RequestRefusedError(
    method="POST",
    url="https://api.robinhood.com/orders/",
    status=HTTPStatus.BAD_REQUEST.value,
    body={},
)
"""A sample refusal, through which the words the tool's composing helpers write are read."""
_KIND: Final = error_kind(_REFUSAL)

REJECTED: Final = rejected(_REFUSAL).removesuffix(f", {_KIND}")
FAILED: Final = failed(_REFUSAL).removesuffix(f", {_KIND}")
SKIPPED: Final = skipped(NO_QUOTE).words.removesuffix(f", {NO_QUOTE}")
STATUS: Final = _KIND.removeprefix(f"{RequestRefusedError.__name__}, ").removesuffix(
    f" {_REFUSAL.status}"
)
REFUSED: Final = rejected(_REFUSAL).removesuffix(f", {STATUS} {_REFUSAL.status}")
"""Robinhood's refusal, ``rejected, RequestRefusedError``, the answer of the steps that ask."""


def _body_keys_words() -> str:
    keys = body_keys({"key": None})
    assert keys is not None
    return keys.removesuffix(" key")


BODY_KEYS: Final = _body_keys_words()


def _skip(reason: str) -> str:
    return skipped(reason).words


SHARED_OUTCOMES: Final = (
    DECLINED.words,
    NOT_SENT,
    SKIPPED,
    REJECTED,
    FAILED,
    STATUS,
    NO_STATUS,
    _skip(OUTSIDE_SESSION),
    _skip(CASH_SHORT),
    _skip(NO_QUOTE),
    _skip(TOO_NEAR),
    _skip(OVER_CAP.format(cap=COST_CAP)),
    _skip(XSP_HELD_BACK),
    _skip(NO_USABLE_CONTRACT),
    _skip(XSP_INCOMPLETE),
    _skip(spread_prices.NO_TICK),
)
"""Outcome words many steps' runners write, from the order desk's checks and the tool's helpers.

The run sheet states each once for every step it fits, so a step's items may hold them and the
sheet as a whole must name each (:func:`test_the_run_sheet_names_every_shared_outcome`).
"""

_API_KEYS = (_skip(crypto_trading_api.NO_KEY_FILE), _skip(crypto_trading_api.KEY_FILE_NOT_LOADED))
_API_ORDER = (
    *_API_KEYS,
    _skip(crypto_trading_api.ORDER_NOT_SENT),
    _skip(crypto_trading_api.BUYING_POWER_SHORT),
)
_API_ON_RESTING = (*_API_KEYS, _skip(crypto_trading_api.NO_ORDER_RESTING))
_WATCHLIST_WRITE = (_skip(watchlists.NOT_CREATED), watchlists.MAY_HAVE_BEEN_MADE, FAILED)
_BANK_TRANSFER = (
    bank_link.ACCOUNT_MATCHES,
    bank_link.ACCOUNT_DIFFERS,
    bank_link.ACCOUNT_NOT_SHOWN,
    bank_link.NO_RECORD,
    bank_link.CHECK_HISTORY,
    bank_link.ANSWERED,
    RAISED_BEFORE_SENDING,
    REFUSED,
    _skip(bank_link.TRANSFER_NOT_SENT),
    _skip(bank_link.LINKS_NOT_READ),
    _skip(bank_link.NO_SINGLE_LINK),
    _skip(bank_link.NO_SINGLE_DEFAULT),
    _skip(bank_link.NO_DEFAULT_NUMBER),
)
_CONTROL_FIRST = (_skip(CONTROL_NOT_RESTED), REFUSED)

STEP_OUTCOMES: Final[Mapping[Step, tuple[str, ...]]] = {
    ACCOUNT_READS: (NO_OPTIONS_LEVEL,),
    REFRESH_AFTER_401: (
        refresh_check.RENEWED_ROTATED,
        refresh_check.RENEWED_KEPT,
        refresh_check.NOT_RENEWED,
        refresh_check.REFRESH_REFUSED,
        refresh_check.NO_CAUSE,
        BODY_KEYS,
        FAILED,
        _skip(refresh_check.NO_SESSION),
    ),
    LIMIT_BUY: (RESTED,),
    LIMIT_BUY_TRAILING_ZEROS: (RESTED, REFUSED),
    LIMIT_SELL: (RESTED, _skip(stock_section.NO_POSITION)),
    STOP_LOSS_SELL: (RESTED, _skip(stock_section.NO_POSITION)),
    STOP_LIMIT_BUY: (RESTED,),
    TRAILING_STOP_SELL: (RESTED, _skip(stock_section.NO_POSITION)),
    EXTENDED_HOURS_LIMIT_BUY: (RESTED,),
    TAX_LOT_SELL: (RESTED, _skip(stock_section.NO_LOT)),
    OPTION_MARKET_DATA: (FAILED,),
    OPTION_FINDER: (FAILED,),
    INDEX_CHAIN: (FAILED,),
    OPTION_ORDER_FILTER: (option_reads.FEWER_THAN_TWO,),
    EQUITY_OPTION_BUY: (RESTED,),
    PENNY_ROUND_TRIP: (FILLED, HELD.words),
    FRACTIONAL_ROUND_TRIP: (FILLED, HELD.words),
    NO_CRYPTO_ACCOUNT_CHECK: (
        RAISED_BEFORE_SENDING,
        crypto.NOT_APPLICABLE.words,
        _skip(crypto.ACCOUNT_NOT_READ),
    ),
    CRYPTO_LIMIT_BUY: (RESTED, PARKED.words, _skip(crypto.ACCOUNT_NOT_READ)),
    CRYPTO_ROUND_TRIP: (FILLED, PARKED.words, _skip(crypto.ACCOUNT_NOT_READ)),
    CRYPTO_API_LIMIT_BUY: _API_ORDER,
    CRYPTO_API_DUPLICATE: (*_API_ORDER, _skip(crypto_trading_api.NO_ORDER_RESTING)),
    CRYPTO_API_STATE_FILTER: (*_API_ON_RESTING, FAILED),
    CRYPTO_API_CANCEL: _API_ON_RESTING,
    **dict.fromkeys(CRYPTO_API_STOPS, _API_ORDER),
    CRYPTO_API_RAW_LIMIT_BUY: (*_API_ORDER, _skip(crypto_trading_api.NO_API_ACCOUNT_NUMBER)),
    CRYPTO_API_COOKIES: _API_KEYS,
    CRYPTO_API_ORDER_STATES: (*_API_KEYS, FAILED),
    WATCHLIST_CREATE: (watchlists.MAY_HAVE_BEEN_MADE, FAILED),
    WATCHLIST_DUPLICATE: (*_WATCHLIST_WRITE, watchlists.DUPLICATE_ACCEPTED, REFUSED),
    WATCHLIST_RENAME: _WATCHLIST_WRITE,
    WATCHLIST_DELETE: (*_WATCHLIST_WRITE, watchlists.NOT_FOUND),
    PRODUCT_ORDER: (
        _skip(product_section.NO_PRODUCT_STEP),
        RESTED,
        _skip(product_section.NOT_ENABLED),
        _skip(product_section.NO_CONTRACT),
    ),
    DEPOSIT: _BANK_TRANSFER,
    WITHDRAWAL: (
        *_BANK_TRANSFER,
        withdrawal.NOT_READ_BACK,
        withdrawal.NOT_FOUND,
        _skip(withdrawal.CASH_SHORT),
        _skip(withdrawal.CASH_NOT_READ),
    ),
    INTERNAL_TRANSFER: (
        internal_transfer.COMPLETED,
        internal_transfer.CHECK_HISTORY,
        REFUSED,
        BODY_KEYS,
        _skip(internal_transfer.TRANSFER_NOT_SENT),
        internal_transfer.NOT_SENT_AFTER_PRE_CREATE,
        internal_transfer.DECLINED_AFTER_PRE_CREATE.words,
    ),
    XSP_BUY: (),
    XSP_CONTRACT_BUY: (),
    XSP_QUANTITY_BUY: (REFUSED,),
    XSP_STOP_LIMIT_BUY: (),
    XSP_DEBIT_SPREAD: (),
    SPX_CONTROL_SPREAD: (_skip(spread_prices.ON_TICK_NONE),),
    SPX_OFF_TICK_SPREAD: (*_CONTROL_FIRST, _skip(spread_prices.OFF_TICK_NONE)),
    SPX_SCHEDULE_SPREAD: (
        *_CONTROL_FIRST,
        _skip(spread_prices.SCHEDULE_NONE),
        _skip(OVER_CAP.format(cap=SCHEDULE_COST_CAP)),
    ),
}
"""Each step's outcome words, as its runner writes them on its step line: tool constants, and
the tool's helpers' words around them, never outcome text typed here.

Words a runner passes through from elsewhere, such as an exception's class or a pick's reason,
are the run sheet's ``<...>`` placeholders. Stop causes, reason lines and screen notes aren't
step-line outcomes. Each fragment must appear in one of the step's ``Expected answer:`` items, or
in those of the step its passage defers to (:data:`DEFERS_TO`).
"""

DEFERS_TO: Final[Mapping[Step, Step]] = {
    CRYPTO_LIMIT_BUY: NO_CRYPTO_ACCOUNT_CHECK,
    CRYPTO_ROUND_TRIP: NO_CRYPTO_ACCOUNT_CHECK,
    **dict.fromkeys(
        (
            CRYPTO_API_DUPLICATE,
            CRYPTO_API_STATE_FILTER,
            CRYPTO_API_CANCEL,
            *CRYPTO_API_STOPS,
            CRYPTO_API_RAW_LIMIT_BUY,
            CRYPTO_API_COOKIES,
            CRYPTO_API_ORDER_STATES,
        ),
        CRYPTO_API_LIMIT_BUY,
    ),
    WATCHLIST_DUPLICATE: WATCHLIST_CREATE,
    WATCHLIST_RENAME: WATCHLIST_CREATE,
    WATCHLIST_DELETE: WATCHLIST_CREATE,
    WITHDRAWAL: DEPOSIT,
}
"""A step whose passage leaves some outcomes to another's, which states them for both: the
crypto steps to the no crypto account check's, the official API's to its limit buy's "for the
whole section", the watchlist writes to the create's and the withdrawal to the deposit's."""

_STOP_ITEM = "rested, cancel confirmed, reply <shape>; time in force answered: {}"
_XSP_REST = "option_section.OptionSection._xsp_rest"
_SPREAD_END = "spreads.after_cancel"
_HELD_STOCK = "stock_section.StockSection._held_stock"
_NO_POSITION_ITEM = (
    "skipped, no held position fits (<n> with a whole share available for sells, none kept)"
)
_API = "crypto_trading_api.CryptoTradingApiSection"

INLINE_OUTCOMES: Final[Mapping[tuple[Step, str], str]] = {
    (ACCOUNT_READS, "<type>, <options level>, <count> day trades"): "run._Run._read_account",
    (ACCOUNT_READS, "margin, option_level_3, 0 day trades"): "run._Run._read_account",
    (LIMIT_SELL, _NO_POSITION_ITEM): _HELD_STOCK,
    (STOP_LOSS_SELL, _NO_POSITION_ITEM): _HELD_STOCK,
    (TRAILING_STOP_SELL, _NO_POSITION_ITEM): _HELD_STOCK,
    (
        OPTION_MARKET_DATA,
        "<n> options in <b> market-data requests",
    ): "option_reads.market_data_batches",
    (OPTION_FINDER, "<n> options, 0 off the strike or type"): "option_reads.finder_by_strike",
    (INDEX_CHAIN, "XSP chain, <n> expiration dates"): "option_reads.index_chain",
    (
        OPTION_ORDER_FILTER,
        "blank: <n> orders of <k> accounts; two named: <n> orders of <k> accounts, <m> of other "
        "accounts; history: <n> orders",
    ): "option_reads.order_account_filter",
    (CRYPTO_API_LIMIT_BUY, "resting, time in force answered: <word>"): f"{_API}._limit_buy",
    (
        CRYPTO_API_STATE_FILTER,
        "open: lists it; partially_filled: doesn't list it; orders with its client order id: 1",
    ): f"{_API}._state_filter",
    (
        CRYPTO_API_CANCEL,
        "cancelled, reply application/json, status 200; read back canceled",
    ): f"{_API}._cancelled",
    **{
        (stop, _STOP_ITEM.format(stop.name.rsplit(" ", 1)[1])): f"{_API}._stop_loss"
        for stop in CRYPTO_API_STOPS
    },
    (
        CRYPTO_API_RAW_LIMIT_BUY,
        _STOP_ITEM.format(crypto_trading_api.RAW_TIME_IN_FORCE),
    ): f"{_API}._raw_limit_buy",
    (CRYPTO_API_COOKIES, "none set"): f"{_API}._cookie_check",
    (
        CRYPTO_API_ORDER_STATES,
        "canceled <n>, ...; outside the five known: none",
    ): "crypto_trading_api._count_states",
    (
        WATCHLIST_CREATE,
        "created, reply Watchlist, fields <names>; owner matches profile: yes",
    ): "watchlists.WatchlistSection._create",
    (
        WATCHLIST_CREATE,
        "sent, may have been made, UnreadableFieldError, no status, Watchlist: expected a JSON "
        "object",
    ): "watchlists.WatchlistSection._failure",
    (WATCHLIST_RENAME, "renamed, reply <shape>"): "watchlists.WatchlistSection._rename",
    (WATCHLIST_DELETE, "deleted, reply <shape>"): "watchlists.WatchlistSection._delete",
    (INTERNAL_TRANSFER, "sent, read back, state completed"): "internal_transfer._read_back",
    (XSP_BUY, "rested (state <word>), cancel confirmed"): _XSP_REST,
    (XSP_CONTRACT_BUY, "rested (state <word>), cancel confirmed"): _XSP_REST,
    (XSP_QUANTITY_BUY, "rested (state <word>), cancel confirmed"): _XSP_REST,
    (XSP_STOP_LIMIT_BUY, "rested (state <word>), cancel confirmed"): _XSP_REST,
    (
        XSP_DEBIT_SPREAD,
        "rested (state confirmed), cancel confirmed, price kept: <yes, no or unknown>",
    ): _SPREAD_END,
    (
        SPX_CONTROL_SPREAD,
        "rested (state confirmed), cancel confirmed, price kept: yes",
    ): _SPREAD_END,
    (
        SPX_OFF_TICK_SPREAD,
        "rested (state confirmed), cancel confirmed, price kept: yes",
    ): _SPREAD_END,
    (
        SPX_SCHEDULE_SPREAD,
        "rested (state confirmed), cancel confirmed, price kept: yes",
    ): _SPREAD_END,
}
"""Items whose outcome words a runner composes inline, keyed by step and item as the run sheet
writes it, each naming the tool function that composes them (``module.Class.function`` under
``final_gate``). An exempt item reworded, removed, or now accounted for by fragments is stale."""


def read_run_sheet() -> str:
    return RUN_SHEET.read_text(encoding="utf-8")


def section(text: str, heading: str) -> list[str]:
    """The lines under ``heading``, up to the next ``##`` heading or the end of the file."""
    lines = text.splitlines()
    start = lines.index(heading) + 1
    end = next(
        (index for index in range(start, len(lines)) if lines[index].startswith("## ")),
        len(lines),
    )
    return lines[start:end]


def step_items(text: str) -> list[tuple[str, list[str]]]:
    """Each top-level item of the Steps section: its name and the lines nested under it."""
    items: list[tuple[str, list[str]]] = []
    for line in section(text, STEPS_HEADING):
        if line.startswith(ITEM_PREFIX):
            name = line.removeprefix(ITEM_PREFIX).split(NAME_END, 1)[0]
            items.append((name, []))
        elif items and line.startswith(" "):
            items[-1][1].append(line)
    return items


def step_names(text: str) -> list[str]:
    return [name for name, _ in step_items(text)]


def names_term(text: str, term: str) -> bool:
    """Whether ``text`` holds ``term`` as a whole term, not inside a longer one."""
    return re.search(rf"(?<![\w-]){re.escape(term)}(?![\w-])", text) is not None


def expected_answer(text: str, step: Step) -> str:
    """The step's ``Expected answer:`` passage, its nested lines included, on one line."""
    nested = dict(step_items(text))[step.name]
    start = next(index for index, line in enumerate(nested) if line.startswith(EXPECTED_LABEL))
    end = next(
        (
            index
            for index in range(start + 1, len(nested))
            if nested[index].startswith(NESTED_LABEL)
        ),
        len(nested),
    )
    return " ".join(" ".join(nested[start:end]).split())


def _own_line(step: Step) -> re.Pattern[str]:
    return re.compile(rf"{re.escape(step.name)}(?: \([^()]*\))?: (?P<outcome>.+)")


def own_outcomes(step: Step, spans: list[str]) -> list[str]:
    """The outcomes of the spans that are the step's own line, ``<step>[ (<row>)]: <outcome>``."""
    own = _own_line(step)
    return [found["outcome"] for span in spans if (found := own.fullmatch(span))]


def items(text: str, step: Step) -> list[str]:
    """Each item of the step's passage: an own line's outcome, or a bare span as written."""
    own = _own_line(step)
    return [
        found["outcome"] if (found := own.fullmatch(span)) else span
        for span in SPAN.findall(expected_answer(text, step))
    ]


def accounted(outcome: str, fragments: tuple[str, ...]) -> bool:
    """Whether fragments, placeholders and separators alone make up the whole of ``outcome``."""
    words = "|".join(re.escape(fragment) for fragment in sorted(set(fragments), key=len)[::-1])
    token = rf"{PLACEHOLDER}|(?<!\w)(?:{words})(?!\w)" if words else PLACEHOLDER
    return re.fullmatch(rf"(?:{SEPARATOR}|{token})*", outcome) is not None


def holds(item: str, fragment: str) -> bool:
    """Whether ``fragment`` is in ``item``, each ``<...>`` placeholder standing for any text.

    The fragment must meet the item's own words, unless a placeholder is the whole item: one
    lying wholly inside a placeholder beside other words, such as ``rested`` inside ``rested
    (state <word>)``'s word, isn't found.
    """
    if re.fullmatch(PLACEHOLDER, item):
        return True
    literals = re.split(PLACEHOLDER, item)
    if any(fragment in literal for literal in literals):
        return True
    return any(
        re.fullmatch(_across(literals[first : last + 1]), fragment, re.DOTALL)
        for first in range(len(literals))
        for last in range(first + 1, len(literals))
    )


def _across(literals: list[str]) -> str:
    """A pattern for text that runs from the end of the first literal into the last one."""
    head, *inner, tail = literals
    ends = [re.escape(head[cut:]) for cut in range(len(head))]
    starts = [re.escape(tail[:cut]) for cut in range(1, len(tail) + 1)]
    middle = "".join(f".*{re.escape(literal)}" for literal in inner)
    head_or_none, tail_or_none = f"(?:{'|'.join([*ends, ''])})", f"(?:{'|'.join(['', *starts])})"
    if inner:
        return f"{head_or_none}{middle}.*{tail_or_none}"
    some_head, some_tail = f"(?:{'|'.join(ends) or '(?!)'})", f"(?:{'|'.join(starts) or '(?!)'})"
    return f"{some_head}.*{tail_or_none}|{head_or_none}.*{some_tail}"


def outcome_disagreements(text: str, step: Step) -> list[str]:
    """Say where the step's ``Expected answer:`` items and its runner's outcome words disagree.

    Args:
        text: The run sheet.
        step: The step whose passage is checked.

    Returns:
        One line per disagreement: a fragment of :data:`STEP_OUTCOMES` no item of the passage
        (or of the passage it defers to) holds; an own item whose outcome isn't wholly made of
        the step's fragments, :data:`SHARED_OUTCOMES`, placeholders and separators, unless
        :data:`INLINE_OUTCOMES` exempts it; and an exemption whose item is gone or no longer
        needs it.
    """
    spans = SPAN.findall(expected_answer(text, step))
    deferred = DEFERS_TO.get(step)
    searched = items(text, step) + ([] if deferred is None else items(text, deferred))
    found = [
        f"{step.name}: no item holds {fragment!r}"
        for fragment in STEP_OUTCOMES[step]
        if not any(holds(item, fragment) for item in searched)
    ]
    own = own_outcomes(step, spans)
    fragments = (*STEP_OUTCOMES[step], *SHARED_OUTCOMES)
    for outcome in own:
        exempt = (step, outcome) in INLINE_OUTCOMES
        if accounted(outcome, fragments) and exempt:
            found.append(f"{step.name}: stale exemption, fragments account for {outcome!r}")
        elif not accounted(outcome, fragments) and not exempt:
            found.append(f"{step.name}: no outcome of the step accounts for {outcome!r}")
    found.extend(
        f"{step.name}: stale exemption, no item reads {outcome!r}"
        for exempt_step, outcome in INLINE_OUTCOMES
        if exempt_step == step and outcome not in own
    )
    return found


def resolves(path: str) -> bool:
    """Whether ``module.name[.name]`` names an attribute of a ``final_gate`` module."""
    module, *names = path.split(".")
    found: object = importlib.import_module(f"tests.integration.final_gate.{module}")
    for name in names:
        if not hasattr(found, name):
            return False
        found = getattr(found, name)
    return callable(found)


def defined_options(capsys: pytest.CaptureFixture[str]) -> set[str]:
    """Every option ``parse_arguments`` defines, read from its help, ``--help`` apart."""
    with pytest.raises(SystemExit):
        parse_arguments(["--help"])
    return set(re.findall(r"--[a-z][a-z-]*", capsys.readouterr().out)) - {"--help"}


def test_the_steps_section_lists_the_tools_steps_by_name_in_its_order() -> None:
    assert step_names(read_run_sheet()) == [step.name for step in STEPS]


def test_the_transfers_sit_between_the_product_step_and_the_closing_xsp_orders() -> None:
    names = step_names(read_run_sheet())

    deposit = names.index(DEPOSIT.name)
    assert names[deposit - 1] == PRODUCT_ORDER.name
    assert names[deposit + 1] == WITHDRAWAL.name
    assert names[deposit + 2] == INTERNAL_TRANSFER.name
    assert names[deposit + 3] == XSP_BUY.name
    assert names[deposit + 3 :] == [step.name for step in STEPS if step in INDEX_OPTION_STEPS]


def test_a_section_appended_after_the_steps_changes_no_step() -> None:
    # GIVEN the run sheet with a later section whose top-level items aren't steps
    text = read_run_sheet()
    appended = f"{text}\n## A later section\n\n- not a step — appended later\n"

    # THEN the Steps section still gives the tool's steps, and only them
    assert step_names(appended) == step_names(text) == [step.name for step in STEPS]


@pytest.mark.parametrize("step", STEPS, ids=lambda step: step.name)
def test_each_step_has_its_purpose_safeguard_session_and_expected_answer(step: Step) -> None:
    nested = dict(step_items(read_run_sheet()))[step.name]

    for label in NESTED_LABELS:
        nested_line = rf"  - {re.escape(label)}(?: |$)"
        assert any(re.match(nested_line, line) for line in nested), label


def test_the_outcome_table_maps_every_step() -> None:
    assert set(STEP_OUTCOMES) == set(STEPS)


@pytest.mark.parametrize("step", STEPS, ids=lambda step: step.name)
def test_each_steps_expected_answer_agrees_with_its_runners_outcome_words(step: Step) -> None:
    assert outcome_disagreements(read_run_sheet(), step) == []


def test_the_run_sheet_names_every_shared_outcome() -> None:
    spans = SPAN.findall(" ".join(read_run_sheet().split()))

    assert [shared for shared in SHARED_OUTCOMES if not any(holds(s, shared) for s in spans)] == []


@pytest.mark.parametrize("path", sorted(set(INLINE_OUTCOMES.values())))
def test_each_exemption_names_the_tool_function_that_composes_its_words(path: str) -> None:
    assert resolves(path)


LIMIT_BUY_ITEM = f"`{LIMIT_BUY.name}: {RESTED}`"
XSP_BUY_ITEM = f"`{XSP_BUY.name}: rested (state <word>), cancel confirmed`"


def planted(old: str, new: str) -> str:
    """The run sheet with its one ``old`` replaced by ``new``."""
    text = read_run_sheet()
    assert text.count(old) == 1
    return text.replace(old, new)


def test_a_reworded_item_is_reported_both_ways() -> None:
    # GIVEN the limit buy's item reworded
    text = planted(LIMIT_BUY_ITEM, f"`{LIMIT_BUY.name}: rested, cancellation confirmed`")

    # THEN its fragment is missing, and its item holds words no fragment accounts for
    assert outcome_disagreements(text, LIMIT_BUY) == [
        f"limit buy: no item holds {RESTED!r}",
        "limit buy: no outcome of the step accounts for 'rested, cancellation confirmed'",
    ]


def test_an_item_naming_another_steps_fragment_is_reported() -> None:
    other = skipped(stock_section.NO_POSITION).words
    text = planted(LIMIT_BUY_ITEM, f"{LIMIT_BUY_ITEM}, or `{LIMIT_BUY.name}: {other}`")

    assert outcome_disagreements(text, LIMIT_BUY) == [
        f"limit buy: no outcome of the step accounts for {other!r}"
    ]


def test_an_item_with_fixed_text_beside_its_fragment_is_reported() -> None:
    text = planted(LIMIT_BUY_ITEM, f"`{LIMIT_BUY.name}: {RESTED}, then filled`")

    assert outcome_disagreements(text, LIMIT_BUY) == [
        f"limit buy: no outcome of the step accounts for {f'{RESTED}, then filled'!r}"
    ]


def test_a_fragment_found_through_a_placeholder_agrees() -> None:
    text = planted(LIMIT_BUY_ITEM, f"`{LIMIT_BUY.name}: <outcome>`")

    assert outcome_disagreements(text, LIMIT_BUY) == []


@pytest.mark.parametrize(
    ("span", "fragment", "found"),
    [
        ("skipped, <reason>", skipped(XSP_HELD_BACK).words, True),
        ("<word>, cancel confirmed", RESTED, True),
        ("rested, <how>", RESTED, True),
        ("a <b> c <d> e", "a x c y e", True),
        ("<outcome>", RESTED, True),
        ("a <b> c", "x y", False),
        ("rested (state <word>), cancel confirmed", RESTED, False),
        ("rested, cancelled", RESTED, False),
    ],
)
def test_a_placeholder_stands_for_any_text_when_a_fragment_is_looked_for(
    span: str, fragment: str, found: bool
) -> None:
    assert holds(span, fragment) is found


def test_an_exemption_whose_item_was_reworded_is_stale() -> None:
    text = planted(XSP_BUY_ITEM, f"`{XSP_BUY.name}: rested (state <word>), cancel sent`")

    assert outcome_disagreements(text, XSP_BUY) == [
        "XSP buy limit: no outcome of the step accounts for 'rested (state <word>), cancel sent'",
        "XSP buy limit: stale exemption, no item reads 'rested (state <word>), cancel confirmed'",
    ]


def test_an_exemption_whose_item_was_removed_is_stale() -> None:
    text = planted(XSP_BUY_ITEM, "an answer")

    assert outcome_disagreements(text, XSP_BUY) == [
        "XSP buy limit: stale exemption, no item reads 'rested (state <word>), cancel confirmed'",
    ]


def test_an_exemption_of_an_item_its_fragments_account_for_is_stale(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # GIVEN an exemption of the limit buy's item, which its fragment already accounts for
    exempting = {**INLINE_OUTCOMES, (LIMIT_BUY, RESTED): "stock_section.StockSection._limit_buy"}
    monkeypatch.setattr(sys.modules[__name__], "INLINE_OUTCOMES", exempting)

    assert outcome_disagreements(read_run_sheet(), LIMIT_BUY) == [
        f"limit buy: stale exemption, fragments account for {RESTED!r}"
    ]


@pytest.mark.parametrize(
    "threshold",
    [
        f"at least {DAYS_OUT} days out (`DAYS_OUT`)",
        f"at least ${MIN_BID} (`MIN_BID`)",
        f"at most ${COST_CAP} (`COST_CAP`)",
        f"at least {STOP_TICKS} ticks above the ask (`STOP_TICKS`)",
        f"at most ${SCHEDULE_COST_CAP.normalize():f} (`SCHEDULE_COST_CAP`)",
        f"at least ${2 * SCHEDULE_HELD_PRICE}, twice ${SCHEDULE_HELD_PRICE}",
    ],
)
def test_the_run_sheet_gives_each_pick_threshold_as_its_constant_holds_it(threshold: str) -> None:
    assert threshold in " ".join(read_run_sheet().split())


def test_the_run_sheet_gives_the_other_option_orders_cash_as_the_cost_cap() -> None:
    text = " ".join(read_run_sheet().split())

    (figure,) = re.findall(
        r"option orders other than the SPX debit spread at \$3\.05 each cost at most \$(\d+)", text
    )

    assert int(figure) == COST_CAP


def test_the_run_sheet_asks_for_a_few_dollars_more_settled_than_the_schedule_cap() -> None:
    figures = re.findall(r"about \$(\d+) settled", " ".join(read_run_sheet().split()))

    assert figures
    assert all(SCHEDULE_COST_CAP < int(about) <= SCHEDULE_COST_CAP + 10 for about in figures)


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("STATE_WAIT_SECONDS", STATE_WAIT_SECONDS),
        ("HOLD_SECONDS", HOLD_SECONDS),
        ("INTERNAL_TRANSFERS_A_DAY", INTERNAL_TRANSFERS_A_DAY),
        ("READ_BACK_SECONDS", READ_BACK_SECONDS),
    ],
)
def test_the_run_sheet_gives_each_wait_and_limit_it_names_as_its_constant_holds_it(
    name: str, value: int
) -> None:
    named = re.findall(rf"(\d+) [a-z ]+ \(`{name}`\)", " ".join(read_run_sheet().split()))

    assert named
    assert set(named) == {str(value)}


def test_the_spreads_screen_note_gives_the_hold_as_its_constant_holds_it() -> None:
    assert f"held for {HOLD_SECONDS} seconds after it rests" in read_run_sheet()


@pytest.mark.parametrize("term", NAMED_TERMS)
def test_the_run_sheet_names_the_fixed_issues_the_step_labels_and_account_id(
    term: str,
) -> None:
    assert names_term(read_run_sheet(), term)


def test_the_run_sheet_names_every_option_the_command_defines(
    capsys: pytest.CaptureFixture[str],
) -> None:
    options = defined_options(capsys)
    text = read_run_sheet()

    assert "--only" in options
    assert [option for option in sorted(options) if not names_term(text, option)] == []


def test_the_crypto_gates_section_orders_the_gates_and_says_when_90_is_still_owed() -> None:
    # Wrapped prose: one space between words, whatever the line breaks and indents.
    gates = " ".join(" ".join(section(read_run_sheet(), CRYPTO_GATES_HEADING)).split())

    positions = [gates.find(gate) for gate in CRYPTO_GATES_IN_ORDER]
    assert -1 not in positions, positions
    assert positions == sorted(positions)
    assert "--only crypto" in gates
    assert "still owed" in gates
