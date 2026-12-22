<!-- markdownlint-disable-next-line MD041 -->
This page lists what greenrobin-stocks doesn't do and what is not yet proven against Robinhood.
The [notice](project:index.md#disclaimer) on the landing page covers affiliation, Robinhood's
private API and the risk of account restriction.

## No sandbox

greenrobin-stocks has no sandbox or paper-trading mode. Every order it places is a real order on
your Robinhood account, and a filled order is a real trade. Try a new script with small orders
you are willing to have filled.

## Quote streams don't reconnect

The library never reconnects a quote stream. A stream that raises has ended: subscribe again.
[`stream_quotes`](project:#greenrobin_stocks.Client.stream_quotes) lists what it raises.

## Transfers between accounts move only cash, between individual accounts

[`transfer_funds_between_accounts`](project:#greenrobin_stocks.Client.transfer_funds_between_accounts)
moves cash between the login's own accounts:

- It moves cash only. Moving shares between your accounts is a known gap; the Robinhood app does
  it.
- Only accounts whose `brokerage_account_type` is `"individual"` are accepted; any other type,
  retirement accounts among them, is refused, and IRA contributions and distributions aren't
  supported.

No call checks a transfer in advance, and the library checks no cash, cutoff or daily limit.

## Bank deposits and withdrawals use only the default account

[`deposit_funds_to_robinhood_account`](project:#greenrobin_stocks.Client.deposit_funds_to_robinhood_account)
and
[`withdraw_funds_to_bank_account`](project:#greenrobin_stocks.Client.withdraw_funds_to_bank_account)
take `account_number`, but accept only the login's default account: any other listed account
raises `ValueError` before anything is sent. In four live $1 deposits and withdrawals on
2026-12-01 and 2026-12-08, two of them naming another account, Robinhood recorded all four against
the default account. Which account the money moves through isn't verified:
[Bank deposits and withdrawals](#bank-deposits-and-withdrawals) under Not yet proven says what
that leaves open. To move cash to another of your accounts, use
[`transfer_funds_between_accounts`](project:#greenrobin_stocks.Client.transfer_funds_between_accounts).

## Fractional sells worth under $1

Robinhood refuses a fractional stock sell worth under $1 at the bid, its $1 fractional minimum,
so a fractional remainder worth under $1 can't be sold on its own by quantity. The library doesn't
check this:
[`order_sell_fractional_by_quantity`](project:#greenrobin_stocks.Client.order_sell_fractional_by_quantity)
and [`order_sell_market`](project:#greenrobin_stocks.Client.order_sell_market) send the order, and
Robinhood's refusal raises [`RequestRefusedError`](project:#greenrobin_stocks.RequestRefusedError).
In a live check on 2026-12-16, a sell of 0.087147 shares worth $0.99 at the bid was refused.

## Not yet proven against Robinhood

Each item below says what the library does until a live check settles it.

### Response fields

The models' fields come from the answers read for four accounts of one login, so a field other
accounts receive may be missing from a model. Every model keeps the payload it was read from,
unchanged, in its [`.raw`](project:#greenrobin_stocks.StockQuote.raw), so such a field is still
reachable there.

These [`StockInstrument`](project:#greenrobin_stocks.StockInstrument) fields were read only outside
market hours: `account_type_tradabilities`, `affiliate`, `affiliate_tradability`,
`all_day_tradability`, `bloomberg_unique`, `car_required`, `country`,
`default_preset_percent_limit`, `extended_hours_fractional_tradability`, `fractional_tradability`,
`high_risk_maintenance_ratio`, `ipo_access_supports_dsp`, `is_high_investment_risk`,
`is_high_risk_for_social`, `is_spac`, `is_test`, `issuer_type`, `low_risk_maintenance_ratio`,
`notional_estimated_quantity_decimals`, `reserved_buying_power_percent_immediate`,
`reserved_buying_power_percent_queued`, `rhs_tradability`, `short_selling_tradability`,
`tax_security_type` and `tradeable`. If Robinhood sends one of them in another form during market
hours, reading that instrument raises `UnreadableFieldError`.

[`MarketHours`](project:#greenrobin_stocks.MarketHours)'s `fx_next_open_hours` was read only in the
New York Stock Exchange's hours for one weekday and the next, before the exchange opened. If
Robinhood sends it in another form for another market, a weekend or a holiday, or while the
exchange is open, reading those hours raises `UnreadableFieldError`.

These [`OptionInstrument`](project:#greenrobin_stocks.OptionInstrument) fields were read only from
active options of one stock, all expiring on the same day: `formatted_strike_price`,
`long_strategy_code`, `original_expiration_date` and `short_strategy_code`. If an option in another
state, such as an expired one, sends one of them in another form, reading that option raises
`UnreadableFieldError`.

These models' answers hold further keys that no field declares and this page doesn't name; they are
only in `.raw`, their types unchecked: `BankTransfer`, `CryptoAccount`, `CryptoCurrencyPair`,
`CryptoPosition`, `Dividend`, `NotificationDevice`, `OptionChain`, `OptionOrder`,
`PortfolioHistoricalSeries`, `Referral`, `ReferralReward`, `StockInstrument`, `StockOrder`,
`UnifiedTransfer`, `UserProfile` and `Watchlist`.

A key that came back null in every live read, or that the model's own read has not sent, is only
in `.raw`, and its model's class docstring names it.

These keys were set on a single record in the live reads, too few to settle their types, so they are
only in `.raw`: [`AccountMarginBalance`](project:#greenrobin_stocks.AccountMarginBalance)'s
`day_trade_buying_power`, `day_trade_buying_power_held_for_orders`, `day_trade_ratio`,
`day_trades_protection`, `gold_equity_requirement`, `intraday_leverage_enabled`, `leverage_enabled`,
`margin_limit`, `overnight_buying_power`, `overnight_buying_power_held_for_orders`,
`overnight_ratio`, `pending_debit_card_debits`, `short_cash`, `short_cash_held`,
`short_unsettled_credit`, `short_unsettled_debit`, `start_of_day_dtbp`,
`start_of_day_overnight_buying_power` and `unallocated_margin_cash`,
[`ClosedTaxLot`](project:#greenrobin_stocks.ClosedTaxLot)'s `close_date`, `close_fee`,
`close_lot_id`, `close_order_uuid`, `close_tran_type`, `fees`, `is_gk_sync`, `open_fee`,
`realized_gain_loss` and `tax_gain_loss`,
[`CryptoCurrencyPair`](project:#greenrobin_stocks.CryptoCurrencyPair)'s `quote_fee`, and
[`StockOrder`](project:#greenrobin_stocks.StockOrder)'s `last_trail_price_updated_at`.
[`CryptoOrder`](project:#greenrobin_stocks.CryptoOrder)'s `entered_amount` is only in `.raw` for
the same reason: the two records it was set on may be one order read twice.

These keys hold an object, or a list of objects, whose keys the live reads didn't record by name, so
they are only in `.raw`: [`Account`](project:#greenrobin_stocks.Account)'s `instant_eligibility`,
[`BankAccount`](project:#greenrobin_stocks.BankAccount)'s `available_payment_rails`,
[`CryptoCurrencyPair`](project:#greenrobin_stocks.CryptoCurrencyPair)'s
`tradability_by_account_type`, [`CryptoOrder`](project:#greenrobin_stocks.CryptoOrder)'s
`book_gain_loss`,
[`PortfolioHistoricalSeries`](project:#greenrobin_stocks.PortfolioHistoricalSeries)'s
`default_display` and `overlays`, and [`StockOrder`](project:#greenrobin_stocks.StockOrder)'s
`last_trail_price`.

### Transfers between accounts

`transfer_funds_between_accounts` sends the same requests as the two transfers between accounts
made so far through Robinhood's API. The second, a $1 transfer on 2026-12-08, was sent and read
back, its state `completed`. Robinhood has answered none of them with a failure yet, so each
failure raises by the library's rule rather than a recorded answer, a refusal over the account's
cash, the cutoff or the daily limit included. The
[error guide](project:error-handling.md#when-an-order-may-have-been-placed) says which failures
mean the transfer may have been made. Also unknown:

- What approving a request for approval in the Robinhood app does to the transfer that asked for
  it.
- What a create reply holding a transfer id and a follow-up for the app means. The method returns
  it, and its docstring says to find the transfer's record and check its `state`.
- Whether a `transfer/pre_create/` request without a `transfer/create/` leaves a record.

### Bank deposits and withdrawals

It isn't verified whether Robinhood moves a bank deposit's or withdrawal's money through the
default account or through the account the bank link belongs to: the link's record names none of
the listed accounts, and the Robinhood app doesn't show which brokerage account a linked bank
account belongs to. With a link that belongs to another account, an IRA included, the money may
move into or out of that account, which the library's checks don't cover. Until a live check
settles it, the library refuses a transfer naming any account but the default before sending it,
and names the default account in each transfer it sends.

### Portfolio history

Robinhood's portfolio performance chart, which
[`get_historical_portfolio`](project:#greenrobin_stocks.Client.get_historical_portfolio) reads,
was read on the accounts of one login: the default account on every span, and other accounts on
`day` and `week`. One other account's `day` chart matched its own profile, not the default
account's. The rest answered `week` with the same span list and a history, but their data wasn't
compared with their profiles. An account with no history may get an answer without one; the
call then raises
[`UnexpectedResponseError`](project:#greenrobin_stocks.UnexpectedResponseError).

In the reads so far, a point's `dollar_value_for_return.amount` matched its
`dollar_value.amount` minus a figure that stayed the same, to the cent, across the points of
each span read (a different figure for each span): every span of the default account and the
other account's `day`. On `day`, that figure matched the account's `equity_previous_close`,
not its `adjusted_equity_previous_close`. Whether a bank deposit, a withdrawal or a transfer
between accounts inside a span changes that figure is unknown.

The last point's `dollar_value.amount` matched, to the cent, the default account's `equity` in
the regular session and, on `day` only, the `extended_hours_equity` of both accounts read just
after the close (16:01 and 16:16 New York time). Pre-market, the evening and weekends weren't
compared. On every span of the default account, each point's
`dollar_value_for_rate_of_return.amount` matched its `dollar_value.amount` to the cent. Whether
the amounts include event-contract positions is unknown.

### A 404 from three methods

No live run has seen Robinhood answer
[`get_historical_portfolio`](project:#greenrobin_stocks.Client.get_historical_portfolio),
[`export_completed_stock_orders`](project:#greenrobin_stocks.Client.export_completed_stock_orders)
or [`unlink_bank_account`](project:#greenrobin_stocks.Client.unlink_bank_account) with a 404, so
what one means for these methods is unchecked. Such an answer raises
[`RequestRefusedError`](project:#greenrobin_stocks.RequestRefusedError), as any status outside 200
to 299 does: a `RequestFailedError`, which each method's Raises section lists.

### Reads of several accounts

A read of several accounts is sent:

- for stock orders, in requests of up to 12 accounts;
- for documents and option events, once, kept to the accounts asked for;
- for every other family, once per account.

Each request except the documents and option-event reads has its records checked against the
accounts it named: a record of any other account raises `UnexpectedResponseError`, so a request
Robinhood answers with another account's records fails rather than returning them, or returning
them twice. Within one stock order request, an account whose orders are missing from the answer
can't be told apart from one with no orders.

Not yet confirmed:

- Whether Robinhood's option-order, option-position and dividend reads route several accounts in
  one request; the library reads them one account at a time.
- Whether Robinhood's events read covers every account, and the form of an event's `account`: no
  option event has been read from a live login yet. If the read covers only the default account,
  another account's events are missing from the result, with no error. An event whose `account`
  isn't an account URL raises `UnexpectedResponseError`.
- `get_tax_lots` given an IRA that doesn't hold the stock: if Robinhood refuses that read, the
  whole call raises. Pass only the accounts that hold the stock to avoid it.

A number the account listing doesn't hold is refused, even if Robinhood still keeps records for
it, such as a closed account's.

### Prices at or below $0.01

Which increments Robinhood accepts for these prices is unknown. Until a live check shows
otherwise, a price there takes at most 4 decimal places, the rule for every price below $1; a
price with more is refused with `ValueError`, never rounded
([`order_buy_limit`](project:#greenrobin_stocks.Client.order_buy_limit) states the rule).

### Option spread prices

A spread's net price must be a positive whole number of cents. At every net price it must also
be a multiple of the chain's multi-leg tick, not of its legs' ticks: one rule, confirmed by live
checks in both bands ([#151](https://github.com/Jartan-LLC/greenrobin-stocks/issues/151)). Below
$3.00, a live check on 2026-12-21 sent a debit spread on a chain whose options tick in 0.05 there
and whose multi-leg tick is 0.01, priced on the multi-leg tick and off the legs' tick, and
Robinhood accepted it at the POST, where it refuses an off-tick price. The paragraph below gives the rule as
the 2026-12-17 check confirmed it at or above $3.00; it holds below $3.00 too, the chain reads and
the `ValueError` included.

At or above $3.00 Robinhood holds the net price to the chain's multi-leg tick, the one its
`min_ticks_multileg` gives at that price. A live check on 2026-12-17 confirmed it: of two SPX
debit spreads on the same legs, one at 3.03 was refused with "Price does not satisfy the min tick
value", and one at 3.05, on the chain's 0.05 multi-leg tick and off the legs' 0.10 tick, rested
with its price kept. The net price must be a multiple of the multi-leg tick of each chain the legs
sit on, so an SPX spread whose legs are all SPXW options is held to SPXW's tick alone. A chain
whose `min_ticks_multileg` gives no tick at that price is left out, and with none giving one,
whole cents is the whole rule. The library refuses an off-tick price with `ValueError` after
reading the chains and before the account read, so no order is sent.

### Option spread orders

As of December 2026, Robinhood's
[support article on options Level 3](https://robinhood.com/us/en/support/articles/advanced-options-strategies/)
puts spreads, straddles and strangles at Level 3, and makes Level 3 available in margin accounts,
not in cash accounts or Robinhood Retirement.
[`order_option_spread`](project:#greenrobin_stocks.Client.order_option_spread) sends a spread as
given, whatever the account's level. `load_account_profile(account_number=...)` gives the account's
options level as `effective_option_level` (`"option_level_3"` at Level 3) and its kind as `type`
(`"margin"` for a margin account).

Robinhood accepted an SPX debit spread in a live check on 2026-12-17: it rested with its price
kept ("Option spread prices" above gives the check). One sent earlier came from a cash account at
options Level 2 and was refused with status 400 and the detail "Something Went
Wrong". That detail doesn't tell a refusal of the account's level from a fault in the order sent.
A refusal raises [`RequestRefusedError`](project:#greenrobin_stocks.RequestRefusedError) after the
POST.

### A close on an option that isn't active

Whether Robinhood accepts an order that closes a position on an option whose `state` isn't
`"active"`, or whose `tradability` isn't `"tradable"`, is unknown. The library sends such a close
when the order names the option by its id, and a close by contract on an active option whatever
its `tradability`. A close by contract on an option that isn't active raises
`OptionNotFoundError` and sends no order: the contract search finds active options only.

### Stock and option orders

None of these [`StockOrder`](project:#greenrobin_stocks.StockOrder) fields has been read from an
open order: `account_number_rhs`, `has_ipo_access_custom_price_limit`,
`ipo_access_cancellation_reason`, `is_editable`, `is_ipo_access_order`,
`is_ipo_access_price_finalized`, `is_primary_account`, `is_visible_to_user`, `last_update_version`,
`order_form_type`, `order_form_version`, `override_day_trade_checks`, `override_dtbp_checks`,
`placed_agent`, `response_category`, `tax_lot_selection_type`, `user_cancel_request_state` and
`user_uuid`. If an open order sends one of them in another form, reading that order raises
`UnreadableFieldError`.

None of these [`OptionOrder`](project:#greenrobin_stocks.OptionOrder) fields, nor
[`OptionOrderLeg`](project:#greenrobin_stocks.OptionOrderLeg)'s `long_strategy_code` and
`short_strategy_code`, has been read from an open order: `account_number_rhs`,
`average_net_premium_paid`, `client_ask_at_submission`, `client_bid_at_submission`, `contract_fees`,
`derived_state`, `estimated_total_net_amount`, `estimated_total_net_amount_direction`,
`form_source`, `gold_savings`, `is_replaceable`, `market_hours`, `placed_agent`, `pro_trader_fees`,
`strategy` and `trade_value_multiplier`. If an open order sends one of them in another form, reading
that order raises `UnreadableFieldError`.

### Crypto orders

On 2026-12-08 a crypto limit buy rested and was cancelled, the cancel confirmed, and a $1 crypto
round trip filled. Raising [`NoCryptoAccountError`](project:#greenrobin_stocks.NoCryptoAccountError)
for a login with no crypto account ([#90](https://github.com/Jartan-LLC/greenrobin-stocks/issues/90))
was proven on 2026-12-01. Refusing a price or quantity off the pair's increment
([#70](https://github.com/Jartan-LLC/greenrobin-stocks/issues/70)) is not yet proven against
Robinhood.

[`MultipleProductAccountsError`](project:#greenrobin_stocks.MultipleProductAccountsError), raised
for a login with several crypto accounts, has been tested only against mocked answers: no login
with more than one has been read.

A crypto order's `fees` is only in `.raw`: the shape of a fee is unknown, since every order read
in live checks carried an empty list.

These [`CryptoOrder`](project:#greenrobin_stocks.CryptoOrder) fields, and every field of
[`CryptoOrderExecution`](project:#greenrobin_stocks.CryptoOrderExecution), were typed from
filled and cancelled orders: `canceled_at`,
`canceled_quantity`, `currency_code`, `derived_state`, `entered_price`, `executions`,
`funding_source_id`, `initiator_type`, `is_quantity_variable`, `is_visible_to_user`,
`monetization_model`, `net_rounded_estimated_notional`, `net_rounded_executed_notional`,
`placed_agent`, `rounded_estimated_notional_with_estimated_fee`, `rounded_executed_notional`,
`rounded_executed_notional_with_fee`, `speculative`, `state_group` and
`total_executed_notional`. An open limit order was read through `CryptoOrder` without an error on
2026-12-08, but which of these fields it carried wasn't recorded. If an open order sends one of
them in another form, reading that order raises `UnreadableFieldError`.

Robinhood keeps the orders placed through the official Crypto Trading API in the same order
history as the other crypto orders, so
[`get_all_crypto_orders`](project:#greenrobin_stocks.Client.get_all_crypto_orders) lists them.
[`cancel_all_crypto_orders`](project:#greenrobin_stocks.Client.cancel_all_crypto_orders) tries
to cancel the open ones too; whether Robinhood accepts that cancel is unknown.

### Futures and event contracts

The futures contract, quote, account, position and order reads passed a live run on 2026-12-08,
with no position or order open. The event-contract reads, and
[`cancel_futures_order`](project:#greenrobin_stocks.Client.cancel_futures_order), which acts on a
real order, have been tested mostly against mocked answers.

[`MultipleProductAccountsError`](project:#greenrobin_stocks.MultipleProductAccountsError), raised
for a login with several futures or event-contract accounts, has been tested only against mocked
answers: no login with more than one has been read.

After `cancel_futures_order`, read the order back with
[`get_all_futures_orders`](project:#greenrobin_stocks.Client.get_all_futures_orders) and check its
state in `.raw["orderState"]` before cancelling again:
[`FuturesOrder`](project:#greenrobin_stocks.FuturesOrder) models only the order's id. A cancel
that returns `None` tells you only that Robinhood accepted the request, and one that raises
`UnexpectedResponseError` because its answer isn't an order may have been accepted.

### Quote streams

[`stream_quotes`](project:#greenrobin_stocks.Client.stream_quotes) streamed 472 quote updates
from Robinhood in the live tests on 2026-12-01 and 2026-12-08. Those runs recorded counts and
field names only. These are unknown:

- How many symbols one subscription may take; the library sets no limit.
- How large Robinhood's messages for a large subscription get; a message over 1 MiB ends the
  stream as `oversized`.
- Whether Robinhood sends a quote field as `Infinity`, or a fractional `bidSize` or `askSize`;
  either raises `UnreadableFieldError` and ends the stream.
- Whether Robinhood sends a `bidTime` or `askTime` of 0, which reads as 1970-01-01 00:00:00 UTC.
- Whether Robinhood ends a stream while your code spends a minute or more on one update; the
  library sends its keepalive only while the loop waits for the next one.

### The official Crypto Trading API

The `crypto_api` methods, their keys, reads and orders, were checked live on 2026-12-04 for the
holdings, and on 2026-12-01 for the account, the trading pairs, the prices and the library's v1
placement, a filled market round trip included. Robinhood's v2 order list, by-id read and cancel of
an order placed through v1 were first checked by calls made directly, not through this library. On
2026-12-08 a live run checked, through the library's own methods: stop-loss buys with each of the
times in force `gtc`, `gfd`, `gfw` and `gfm`, each of which rested and was cancelled, the cancel
confirmed; the order list's `state` filter for `open` and `partially_filled`; the refusal of a second
order with a `client_order_id` already used; and the states of 15 orders. The rest has been tested
only against Robinhood's published request and answer shapes, with mocked answers.
[Keys for the official Crypto Trading API](project:authentication.md#keys-for-the-official-crypto-trading-api)
says how to start. After any failure of an order, look for its `client_order_id` before placing it
again, as [`CryptoApiOrderSentError`](project:error-handling.md#cryptoapiordersenterror) says.

The library places orders, and reads the account, the trading pairs and the prices, through the
API's v1 endpoints. It reads and cancels the orders, and reads the holdings, through v2, because
v1's order and holdings reads listed none on the account checked live. Robinhood offers v1 and v2
side by side, with no end date announced for v1 as of 2026-12-03 in its
[Crypto Trading API article](https://robinhood.com/us/en/support/articles/crypto-api/). They are
two ways to trade, not two versions of one API, as Robinhood's
[crypto order routing article](https://robinhood.com/us/en/support/articles/crypto-order-routing/)
describes: a v1 order is routed to market makers, priced with a spread and no fee; a v2 order is
routed to partner exchanges and pays a fee set by the account's fee tier. The library's own methods
don't place v2 orders or read v2's prices;
[`get_crypto_api_raw`](project:#greenrobin_stocks.Client.get_crypto_api_raw) and
[`post_crypto_api_raw`](project:#greenrobin_stocks.Client.post_crypto_api_raw) reach those
endpoints, with the body, the `account_number` v2 takes and the order's `client_order_id` yours to
supply.

The library sends the symbols of a best bid/ask or trading-pairs read in requests of at most
100, one after another, since Robinhood refuses a best bid/ask request for more. The fee and
tax-withholding values aren't attributes; read them from `.raw` when the answer holds them.

[`get_all_open_crypto_api_orders`](project:#greenrobin_stocks.Client.get_all_open_crypto_api_orders)
and [`cancel_all_crypto_api_orders`](project:#greenrobin_stocks.Client.cancel_all_crypto_api_orders)
read the account's whole crypto order history, a request a page, so a long history costs many
requests against Robinhood's rate limit of 100 requests a minute.
`get_all_open_crypto_api_orders` asks for a first page of 100 orders through v2's `limit`, a
size unmeasured live and a parameter v2's published reference doesn't list for its order list,
and later pages follow Robinhood's `next` links as given; when Robinhood refuses `limit`, the
first page is sent again without it and the pages come at Robinhood's default size. Past the
rate limit Robinhood answers 429, which the client waits out within its `max_retries`.
`cancel_all_crypto_api_orders` reads at Robinhood's default page size.

Unchecked until a live run, for orders:

- what quantity Robinhood buys or sells for an order by dollar amount, which the library sends as
  given, because v1's docs give `quote_amount` no step;
- that v1 refuses a second order with a `client_order_id` already used: the 2026-12-08 live run
  sent one and v1 refused it with status 400, `type: validation_error`, but the reason doesn't
  name the id, so that refusal doesn't confirm the reused id was its cause;
- that a 401 or a 4xx answer other than a 408 or 409 to an order's POST always means Robinhood
  refused the order and didn't place it, as
  [Error handling](project:error-handling.md#cryptoapiordersenterror) takes it: a live run has seen
  only one such answer, the 400 `validation_error` to the reused `client_order_id` above, on
  2026-12-08, and no 401;
- that a stop-limit order's answer and an order by dollar amount's answer read through the model:
  their configs are typed from the request the library sends;
- that an order placed in the Robinhood app as a stop-loss, a stop-limit or by dollar amount
  reads through the official API's order reads: one the model can't read makes the order reads
  raise `UnreadableFieldError` (the open-orders read too while it is open), and cancel-all leaves
  it uncancelled;
- that noting the time just before the call is early enough for the recovery fallback: it
  assumes the computer's clock isn't ahead of Robinhood's;
- that v2 places a limit order sent through `post_crypto_api_raw` with its amounts as strings,
  and cancels it through the same method;
- that a 4xx answer to `post_crypto_api_raw` other than a 408 or 409 means Robinhood didn't act on
  the POST.

For cancels and the order list:

- that the order list's `state` filter returns the orders in that state; it is proven for
  `canceled`, and on 2026-12-08 the `open` filter listed a resting order that the
  `partially_filled` filter didn't list; `filled`, `failed` and a partly filled order are
  unchecked;
- that an order that has ended is always `canceled`, `filled` or `failed`: cancel-all and
  `get_all_open_crypto_api_orders` count an order in any other state as open. Of the 15 orders read
  on 2026-12-08, 10 `canceled` and 5 `filled`, none was in a state outside the five the API lists
  (`open`, `canceled`, `partially_filled`, `filled` and `failed`);
- that Robinhood accepts the official API's cancel of an order placed through the library's other
  crypto order methods;
- that Robinhood refuses the official API's cancel of an order that has already filled: a 2xx
  reply is taken as the cancel accepted;
- that the order reads and `cancel_all_crypto_api_orders` see an order placed through v2: v2's
  order list is meant to show it, so cancel-all would cancel it too.

### How long a session lasts

How long a session lasts is unknown, so the keep-alive's default age is not proven.
[Keeping a session alive](project:authentication.md#keeping-a-session-alive) gives the default
and how to change it or turn the keep-alive off.
