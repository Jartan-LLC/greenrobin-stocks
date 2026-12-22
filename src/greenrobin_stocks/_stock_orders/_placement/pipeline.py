"""Stages 2 to 6 of stock placement: the reads, the tick check, the body and the one POST.

A placement sends, in this order and nothing else: the account listing's pages, one instrument GET,
one quotes GET, and one POST to ``ORDERS_URL``. The tick check runs after the instrument read and
before the quote read. Nothing is caught: each provider's and the request path's exceptions reach
the caller as raised, and a POST Robinhood refuses or that fails raises after that one POST.

The body carries the ``ref_id`` the method resolved with ``check_ref_id`` before any request; no
stage draws another. The POST goes through ``post_with_ref_id``, so a failure of it that
``noting_outcome`` notes carries a note that the order may have been placed, naming that
``ref_id``, and holds it as ``ref_id``. A success reply to the POST is read with
``order_of_reply``: one that holds no order with an id raises ``UnexpectedResponseError``, since the
order may have been placed, with the same outcome ending its message and the same ``ref_id``.

The tax-lot sell calls :func:`prepare_order` for the matching sell's body, extends
it, and sends it with :func:`send_order`.
"""

from greenrobin_stocks._accounts import resolve_account
from greenrobin_stocks._core import ClientState, Routine
from greenrobin_stocks._market_data import instrument_for_symbol, quote_for_symbol
from greenrobin_stocks._request import IncompleteResponseError, JSONValue
from greenrobin_stocks._request.entries import PLACED_OUTCOME, post_with_ref_id
from greenrobin_stocks._stock_orders._history import ORDERS_URL, StockOrder, order_of_reply
from greenrobin_stocks._stock_orders._placement.bodies import (
    ORDER_FORM_VERSION,
    Reads,
    build_body,
)
from greenrobin_stocks._stock_orders._placement.checks import (
    OrderSpec,
    caller_prices,
    check_ticks,
)
from greenrobin_stocks._stock_orders._placement.increments import usable_tick


def prepare_order(
    state: ClientState,
    spec: OrderSpec,
    account_number: str | None,
    *,
    ref_id: str,
    order_form_version: int = ORDER_FORM_VERSION,
) -> Routine[dict[str, JSONValue]]:
    """Read what an order needs and build its body, sending no order.

    Args:
        state: The client's state.
        spec: The checked order.
        account_number: The account to act on, or ``None`` for the default account.
        ref_id: The order's ``ref_id``, already checked, which the body carries.
        order_form_version: The ``order_form_version`` the body sends, unless the order is
            a trailing stop or a by-dollar order.

    Returns:
        A new body for each call, which the caller may extend before sending it.

    Raises:
        TypeError: ``account_number`` isn't a ``str``; nothing is sent.
        ValueError: ``account_number`` isn't ASCII letters and digits, with nothing sent, or
            isn't one of the listed accounts, or matches two of them only when letter case is
            ignored; a caller price isn't a multiple of the instrument's tick; a trailing
            sell's stop price would be at or below zero; or a trailing stop's rounded stop
            price isn't below the last trade price for a sell or above it for a buy.
        DefaultAccountError: Without a number, Robinhood lists no account, or lists several and
            marks none or several as the default.
        UnknownSymbolError: Robinhood doesn't know the symbol.
        IncompleteResponseError: The instrument has no ``url`` or has a ``min_tick_size``
            not above zero, or the quote price the order is computed from is absent, zero or
            negative: a market buy's ask or a trailing stop's last trade price.
        UnreadableFieldError: A record holds a value its model can't read.
        RequestFailedError: A read failed.
    """
    account = yield from resolve_account(state, account_number)
    instrument = yield from instrument_for_symbol(state, spec.symbol)
    if instrument.url is None:
        raise IncompleteResponseError("url", subject=spec.symbol)
    tick = instrument.min_tick_size
    if tick is not None:
        # The tick is Robinhood's data, so one not above zero is refused as an absent one
        # would be, not with the ValueError a caller's price off the tick raises.
        if not usable_tick(tick):
            raise IncompleteResponseError("min_tick_size", subject=spec.symbol)
        check_ticks(caller_prices(spec), tick)
    quote = yield from quote_for_symbol(state, spec.symbol)
    reads = Reads(
        account_url=account.url,
        instrument_url=instrument.url,
        tick=tick,
        quote=quote,
        now=state.clock.now(),
    )
    return build_body(spec, reads, ref_id=ref_id, order_form_version=order_form_version)


def send_order(state: ClientState, body: dict[str, JSONValue]) -> Routine[StockOrder]:
    """Send one order body with one POST and read Robinhood's answer.

    Args:
        state: The client's state.
        body: The body to send, whose ``ref_id`` is a ``str``.

    Returns:
        The order Robinhood answered with.

    Raises:
        TypeError: ``body`` has no ``str`` ``ref_id``; nothing is sent.
        RequestFailedError: Robinhood refused the order or the POST failed. A failure that
            ``noting_outcome`` notes carries ``PLACED_OUTCOME`` naming the body's ``ref_id`` as
            its note, and that ``ref_id`` as its ``ref_id``.
        UnexpectedResponseError: The success reply can't be read as an order with an id.
            Robinhood may have placed the order: its message ends with that outcome, its
            ``ref_id`` is the body's, and ``body`` holds the reply.
    """
    # The id an error names is read from the body sent, so it can't differ from the one posted.
    ref_id = body.get("ref_id")
    if not isinstance(ref_id, str):
        raise TypeError("the order body's ref_id isn't a str")
    return (
        yield from post_with_ref_id(
            state,
            ORDERS_URL,
            json=body,
            ref_id=ref_id,
            outcome=PLACED_OUTCOME,
            reader=lambda answer, outcome: order_of_reply(answer, url=ORDERS_URL, outcome=outcome),
        )
    )


def place_order(
    state: ClientState, spec: OrderSpec, account_number: str | None, *, ref_id: str
) -> Routine[StockOrder]:
    """Place one checked order: :func:`prepare_order`, then :func:`send_order`.

    Args:
        state: The client's state.
        spec: The checked order.
        account_number: The account to act on, or ``None`` for the default account.
        ref_id: The order's ``ref_id``, already checked.

    Returns:
        The order Robinhood answered with.
    """
    body = yield from prepare_order(state, spec, account_number, ref_id=ref_id)
    return (yield from send_order(state, body))
