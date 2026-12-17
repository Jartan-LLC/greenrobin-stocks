"""The stock order steps: the resting orders, the sells of a held share and the round trips.

Each resting order is priced far from the stock's quote, read just before it, on the
increment the library accepts, and placed through the order desk, which takes its safeguards,
rests it and cancels it. A sell takes the first held position whose instrument is tradable and
whose quote has a bid and an ask. A round trip buys at the market and sells back what filled,
and runs only while the account's day trades leave room for it.

Each step's price and cost come from one pricing half, which its runner calls where it prices
the step, after its session check and before its cash check and its send, and its planner calls
for the confirmation screen (:meth:`StockSection.planners`).
"""

from collections.abc import Callable, Mapping
from decimal import Decimal
from typing import Final, NamedTuple

from greenrobin_stocks import (
    Client,
    StockInstrument,
    StockPosition,
    TaxLot,
    TaxLotToSell,
    UnknownSymbolError,
)
from tests.integration.final_gate.attempt import attempt
from tests.integration.final_gate.confirmation import Figures, Plan, Unplanned, plan_of
from tests.integration.final_gate.orders import (
    OnRefusal,
    OrderDesk,
    OrderKind,
    Skip,
)
from tests.integration.final_gate.output import (
    HELD,
    Outcome,
    error_kind,
)
from tests.integration.final_gate.safeguards import (
    NO_QUOTE,
    STOCK_QUANTITY_STEP,
    TRAIL_PERCENT,
    FittingPosition,
    PriceSide,
    Quote,
    fitting_lot,
    fitting_positions,
    most_by_dollar,
    most_limit,
    most_market_buy,
    stock_price,
    tradable_stock,
    with_trailing_zeros,
)
from tests.integration.final_gate.steps import (
    EXTENDED_HOURS_LIMIT_BUY,
    FRACTIONAL_ROUND_TRIP,
    LIMIT_BUY,
    LIMIT_BUY_TRAILING_ZEROS,
    LIMIT_SELL,
    PENNY_ROUND_TRIP,
    STOP_LIMIT_BUY,
    STOP_LOSS_SELL,
    TAX_LOT_SELL,
    TRAILING_STOP_SELL,
    Step,
)

NO_POSITION: Final = "no held position fits"
NO_LOT: Final = "no open lot (the chosen-lot sell of #73 stays proven offline)"
_ONE: Final = Decimal(1)
_ROUND_TRIPS: Final = (PENNY_ROUND_TRIP, FRACTIONAL_ROUND_TRIP)
_SIDES: Final[Mapping[Step, PriceSide]] = {
    LIMIT_BUY: PriceSide.BELOW,
    LIMIT_BUY_TRAILING_ZEROS: PriceSide.BELOW,
    LIMIT_SELL: PriceSide.ABOVE,
    STOP_LOSS_SELL: PriceSide.BELOW,
    STOP_LIMIT_BUY: PriceSide.ABOVE,
    EXTENDED_HOURS_LIMIT_BUY: PriceSide.BELOW,
    TAX_LOT_SELL: PriceSide.ABOVE,
}
"""The side of the quote each priced step's price is set far from, for its runner and planner."""


class HeldStock(NamedTuple):
    """A held stock a sell step sells: its symbol, its quote and its price tick."""

    symbol: str
    quote: Quote
    tick: Decimal | None


class Sale(NamedTuple):
    """What a sell step sends: the held stock's symbol and the price set far from its quote."""

    symbol: str
    price: Decimal


class LotSale(NamedTuple):
    """What the tax-lot sell sends: the held stock's symbol, its open lot and the price."""

    symbol: str
    lot: TaxLot
    price: Decimal


class StockSection:
    """The stock order steps, each placed on the gate account through the order desk."""

    def __init__(  # noqa: PLR0913 -- the desk, the client, and the run's values the steps send
        self,
        desk: OrderDesk,
        *,
        client: Client,
        number: str,
        stock: str,
        fractional: str,
        trips_allowed: int,
    ) -> None:
        """Place on ``desk`` through ``client``, on the gate account ``number``.

        Args:
            desk: The run's order desk.
            client: The run's client, every non-GET request through the gate.
            number: The gate account's number, which every order and read takes.
            stock: The symbol the resting orders and the penny round trip trade.
            fractional: The symbol the fractional round trip trades.
            trips_allowed: How many round trips the account's day trades leave room for.
        """
        self._desk = desk
        self._client = client
        self._number = number
        self._stock = stock
        self._fractional = fractional
        self._trips_allowed = trips_allowed
        self._passed_over: set[str] = set()
        self._stock_orders = OrderKind(client.cancel_stock_order, client.get_stock_order_info)

    def runners(self) -> dict[Step, Callable[[Step], Outcome]]:
        """Each step's runner."""
        return {
            LIMIT_BUY: self._limit_buy,
            LIMIT_BUY_TRAILING_ZEROS: self._limit_buy_trailing_zeros,
            LIMIT_SELL: self._limit_sell,
            STOP_LOSS_SELL: self._stop_loss_sell,
            STOP_LIMIT_BUY: self._stop_limit_buy,
            TRAILING_STOP_SELL: self._trailing_stop_sell,
            EXTENDED_HOURS_LIMIT_BUY: self._extended_hours_buy,
            TAX_LOT_SELL: self._tax_lot_sell,
            PENNY_ROUND_TRIP: self._penny_round_trip,
            FRACTIONAL_ROUND_TRIP: self._fractional_round_trip,
        }

    def planners(self) -> dict[Step, Callable[[Step], Plan]]:
        """Each step's planner, for the confirmation screen.

        A planner calls the pricing half its step's runner calls, on reads made now, and leaves
        the checks of the run's state (the session, the settled cash) to the step.
        """
        return {
            LIMIT_BUY: self._plan_buy,
            LIMIT_BUY_TRAILING_ZEROS: self._plan_buy,
            LIMIT_SELL: self._plan_sell,
            STOP_LOSS_SELL: self._plan_sell,
            STOP_LIMIT_BUY: self._plan_buy,
            TRAILING_STOP_SELL: self._plan_trailing_stop_sell,
            EXTENDED_HOURS_LIMIT_BUY: self._plan_buy,
            TAX_LOT_SELL: self._plan_tax_lot_sell,
            PENNY_ROUND_TRIP: self._plan_round_trip,
            FRACTIONAL_ROUND_TRIP: self._plan_round_trip,
        }

    def _plan_buy(self, step: Step) -> Plan:
        return plan_of(step, lambda: self._buy_figures(step))

    def _plan_sell(self, step: Step) -> Plan:
        return plan_of(step, lambda: (self._sell_figures(step).price, None))

    def _plan_trailing_stop_sell(self, step: Step) -> Plan:
        def figures() -> Figures:
            # The order carries no price, its trail following the market from the send; the
            # held share it sells is read as its runner reads it.
            self._held_stock()
            return None, None

        return plan_of(step, figures)

    def _plan_tax_lot_sell(self, step: Step) -> Plan:
        return plan_of(step, lambda: (self._lot_figures(step).price, None))

    def _plan_round_trip(self, step: Step) -> Plan:
        if self._held_back(step):
            return Unplanned(step, HELD.words)
        cost = self._penny_cost if step is PENNY_ROUND_TRIP else self._fractional_cost
        return plan_of(step, lambda: (None, cost()))

    def _limit_buy(self, step: Step) -> Outcome:
        return self._far_limit_buy(step, lambda price: price)

    def _limit_buy_trailing_zeros(self, step: Step) -> Outcome:
        return self._far_limit_buy(step, with_trailing_zeros, on_refusal=OnRefusal.IS_ANSWER)

    def _far_limit_buy(
        self,
        step: Step,
        written: Callable[[Decimal], Decimal | str],
        *,
        on_refusal: OnRefusal = OnRefusal.STOPS,
    ) -> Outcome:
        symbol = self._stock
        price, most = self._buy_figures(step)
        self._desk.check_cash(most)
        sent = written(price)
        return self._desk.rest_order(
            step,
            most,
            lambda: self._client.order_buy_limit(symbol, 1, sent, account_number=self._number),
            self._stock_orders,
            on_refusal=on_refusal,
        )

    def _limit_sell(self, step: Step) -> Outcome:
        symbol, price = self._sell_figures(step)
        return self._desk.rest_order(
            step,
            None,
            lambda: self._client.order_sell_limit(symbol, 1, price, account_number=self._number),
            self._stock_orders,
        )

    def _stop_loss_sell(self, step: Step) -> Outcome:
        symbol, price = self._sell_figures(step)
        return self._desk.rest_order(
            step,
            None,
            lambda: self._client.order_sell_stop_loss(
                symbol, 1, price, account_number=self._number
            ),
            self._stock_orders,
        )

    def _stop_limit_buy(self, step: Step) -> Outcome:
        symbol = self._stock
        price, most = self._buy_figures(step)
        self._desk.check_cash(most)
        return self._desk.rest_order(
            step,
            most,
            lambda: self._client.order_buy_stop_limit(
                symbol, 1, price, price, account_number=self._number
            ),
            self._stock_orders,
        )

    def _trailing_stop_sell(self, step: Step) -> Outcome:
        symbol = self._held_stock().symbol
        return self._desk.rest_order(
            step,
            None,
            lambda: self._client.order_sell_trailing_stop(
                symbol, 1, TRAIL_PERCENT, trail_type="percentage", account_number=self._number
            ),
            self._stock_orders,
        )

    def _extended_hours_buy(self, step: Step) -> Outcome:
        symbol = self._stock
        self._desk.check_session(step)
        price, most = self._buy_figures(step)
        self._desk.check_cash(most)
        return self._desk.rest_order(
            step,
            most,
            lambda: self._client.order_buy_limit(
                symbol, 1, price, account_number=self._number, market_hours="extended_hours"
            ),
            self._stock_orders,
        )

    def _tax_lot_sell(self, step: Step) -> Outcome:
        symbol, lot, price = self._lot_figures(step)
        chosen: list[TaxLotToSell] = [
            {"open_lot_id": lot.open_lot_id or "", "quantity": lot.quantity_available or 0}
        ]
        return self._desk.rest_order(
            step,
            None,
            lambda: self._client.order_sell_tax_lot(
                symbol, chosen, limit_price=price, account_number=self._number
            ),
            self._stock_orders,
        )

    def _buy_figures(self, step: Step) -> tuple[Decimal, Decimal]:
        """A resting buy's pricing half: its price far from the stock's quote, and its cost."""
        price = self._far_stock_price(_SIDES[step], self._stock)
        return price, most_limit(price, _ONE)

    def _sell_figures(self, step: Step) -> Sale:
        """A resting sell's pricing half: the held stock it sells and its price."""
        symbol, quote, tick = self._held_stock()
        return Sale(symbol, self._far_price(_SIDES[step], quote, tick))

    def _lot_figures(self, step: Step) -> LotSale:
        """The tax-lot sell's pricing half: the held stock, its open lot and its price."""
        symbol, lot, quote, tick = self._open_lot()
        return LotSale(symbol, lot, self._far_price(_SIDES[step], quote, tick))

    def _open_lot(self) -> tuple[str, TaxLot, Quote, Decimal | None]:
        for held in fitting_positions(self._positions()):
            sellable = self._sellable(held)
            if sellable is None:
                continue
            symbol, quote, tick = sellable
            lot = fitting_lot(self._lots(symbol), held.available)
            if lot is not None:
                return symbol, lot, quote, tick
        raise Skip(NO_LOT)

    def _lots(self, symbol: str) -> list[TaxLot]:
        return self._desk.skip_unless_read(
            lambda: self._client.get_tax_lots(symbol, account_number=self._number), "tax lots"
        )

    def _held_back(self, step: Step) -> bool:
        return _ROUND_TRIPS.index(step) >= self._trips_allowed

    def _penny_round_trip(self, step: Step) -> Outcome:
        if self._held_back(step):
            return HELD
        symbol = self._stock
        self._desk.check_session(step)
        most = self._penny_cost()
        self._desk.check_cash(most)
        return self._desk.round_trip(
            step,
            most,
            lambda: self._client.order_buy_market(symbol, 1, account_number=self._number),
            lambda quantity: self._client.order_sell_market(
                symbol, quantity, account_number=self._number
            ),
            self._client.get_stock_order_info,
        )

    def _fractional_round_trip(self, step: Step) -> Outcome:
        if self._held_back(step):
            return HELD
        symbol = self._fractional
        self._desk.check_session(step)
        most = self._fractional_cost()
        self._desk.check_cash(most)
        return self._desk.round_trip(
            step,
            most,
            lambda: self._client.order_buy_fractional_by_price(
                symbol, 1, account_number=self._number
            ),
            lambda quantity: self._client.order_sell_fractional_by_quantity(
                symbol, quantity, account_number=self._number
            ),
            self._client.get_stock_order_info,
        )

    def _penny_cost(self) -> Decimal:
        """The penny round trip's pricing half: the most its market buy may cost."""
        quote, tick = self._stock_quote(self._stock)
        if quote.ask is None:
            raise Skip(NO_QUOTE)
        return most_market_buy(quote.ask, _ONE, tick)

    def _fractional_cost(self) -> Decimal:
        """The fractional round trip's pricing half: the most its dollar buy may cost.

        Robinhood sizes the dollar-based buy from its $1 when it executes, rounding the quantity
        to 6 places in a direction no live fill has settled, so the cost keeps one quantity step
        at the ask over the $1: a bound that holds whichever way it rounds.
        """
        quote, _ = self._stock_quote(self._fractional)
        if quote.ask is None:
            raise Skip(NO_QUOTE)
        return most_by_dollar(_ONE, STOCK_QUANTITY_STEP, quote.ask)

    def _stock_quote(self, symbol: str) -> tuple[Quote, Decimal | None]:
        found = self._desk.skip_unless_read(
            lambda: self._client.get_instruments_by_symbols(symbol), "stock instrument"
        )
        instrument = found[0] if found else None
        if not isinstance(instrument, StockInstrument):
            raise Skip(NO_QUOTE)
        quote = self._desk.skip_unless_read(
            lambda: self._client.get_stock_quote_by_symbol(symbol), "stock quote"
        )
        # A stock order's body carries both, so the library raises before sending without one.
        if quote.bid_price is None or quote.ask_price is None:
            raise Skip(NO_QUOTE)
        return Quote(quote.bid_price, quote.ask_price), instrument.min_tick_size

    def _far_stock_price(self, side: PriceSide, symbol: str) -> Decimal:
        quote, tick = self._stock_quote(symbol)
        return self._far_price(side, quote, tick)

    def _far_price(self, side: PriceSide, quote: Quote, tick: Decimal | None) -> Decimal:
        price = stock_price(side, quote, tick)
        if isinstance(price, str):
            raise Skip(price)
        self._desk.check_far(side, price, quote)
        return price

    def _positions(self) -> list[StockPosition]:
        return self._desk.skip_unless_read(
            lambda: self._client.get_open_stock_positions(account_number=self._number),
            "positions",
        )

    def _held_stock(self) -> HeldStock:
        """The first held position a sell keeps: its symbol, its quote read now, its tick."""
        fitting = list(fitting_positions(self._positions()))
        for held in fitting:
            sellable = self._sellable(held)
            if sellable is not None:
                return sellable
        raise Skip(
            f"{NO_POSITION} ({len(fitting)} with a whole share available for sells, none kept)"
        )

    def _sellable(self, held: FittingPosition) -> HeldStock | None:
        """The position's symbol, quote and tick when a sell keeps it; ``None`` to pass it over.

        A position is passed over for what its reads show of it; a read that fails for any
        other reason skips the step.
        """
        symbol = held.symbol
        found = self._tradable(symbol)
        if found is None:
            return None
        quote = self._held_quote(symbol)
        if quote is None or quote.bid is None or quote.ask is None:
            return None
        return HeldStock(symbol, quote, found.min_tick_size)

    def _tradable(self, symbol: str) -> StockInstrument | None:
        """The symbol's instrument when it is ``tradable``; ``None`` to pass the position over.

        A failed read skips the step.
        """
        # Only a symbol passed over by its instrument is remembered, so a delisted position
        # isn't looked up again at every sell; a tradable one is looked up in each step, as its
        # quote is read.
        if symbol in self._passed_over:
            return None
        found = self._desk.skip_unless_read(
            lambda: self._client.get_instruments_by_symbols(symbol), "stock instrument"
        )
        instrument = tradable_stock(found[0] if found else None)
        if instrument is None:
            self._passed_over.add(symbol)
        return instrument

    def _held_quote(self, symbol: str) -> Quote | None:
        """The symbol's quote; ``None`` to pass the position over when its symbol is unknown.

        Any other failed read skips the step.
        """

        def unread(exc: Exception) -> None:
            if not isinstance(exc, UnknownSymbolError):
                raise Skip(f"stock quote not read, {error_kind(exc)}") from None

        quote = attempt(lambda: self._client.get_stock_quote_by_symbol(symbol), unread)
        return None if quote is None else Quote(quote.bid_price, quote.ask_price)
