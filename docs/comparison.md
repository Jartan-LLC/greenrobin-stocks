# Order safety in Python libraries for Robinhood

This page compares how four Python libraries for Robinhood handle the orders they send. The tables
describe each library's code at the version below, read on the date given; a library may
have changed since. The code was read, not run, so each cell says what the library sends, not
what Robinhood does with it.

| Library | Version read | Read on |
|---|---|---|
| [robin_stocks][rs] | 3.4.0 | 2026-11-29 |
| [robin_stocks_v2][v2], a community fork of robin_stocks | commit [`cd2f4f3`][v2-commit] | 2026-11-29 |
| [pyhood][ph] | 0.26.0 | 2026-11-29 |
| greenrobin-stocks | 4.0.0 | 2026-12-24 |

## Order behaviour

| | [robin_stocks][rs] 3.4.0 and [robin_stocks_v2][v2] at commit [`cd2f4f3`][v2-commit] | [pyhood][ph] 0.26.0 | greenrobin-stocks 4.0.0 |
|---|---|---|---|
| Zero, negative or non-numeric quantity or price, or an option that can't be found | Sends zero, negative and non-numeric quantities and negative prices; a non-numeric stock price raises before sending. A zero price is read as no price, so the order goes out as another type. An option that can't be found is still ordered (robin_stocks: [orders.py][rs-1a], [helper.py][rs-1b]; robin_stocks_v2: [orders.py][v2-1a], [helper.py][v2-1b]). | Sends zero, negative and non-numeric quantities and prices. A zero price sends a limit order with no price. An option that can't be found raises before sending ([client.py][ph-1a], [client.py][ph-1b]). | Refuses zero, negative and non-numeric quantities and prices before sending, and refuses `float`. An option that can't be found raises before sending ([numeric_input.py][gr-1a], [checks.py][gr-1b], [search.py][gr-1c]). |
| Order POST that times out or fails | Stock and option orders: sent once. Crypto orders: sent up to 3 times, back to back with the same `ref_id`, after a timeout, failed send or server error (robin_stocks: [orders.py][rs-2]; robin_stocks_v2: [orders.py][v2-2]). | Stock and option orders: sent up to 3 times with the same `ref_id`, after a timeout, failed send or 429, not after a server error ([http.py][ph-2a]). Crypto orders: sent up to 4 times with the same `client_order_id`, after a request error or 429 ([crypto/client.py][ph-2b]). | App orders: sent once. Sent a second time, with the same `ref_id`, only after a 401, with the session renewed. Not resent after a timeout, failed send or server error ([attempt.py][gr-2a], [attempt.py][gr-2b], [retry.py][gr-2c]). Crypto Trading API orders: sent once, and not resent even after a 401 ([order_placement.py][gr-2d], [attempt.py][gr-2e], [attempt.py][gr-2b]). |
| Extended-hours stock order | Two arguments, `extendedHours` and `market_hours`, sent as two fields that can contradict each other. robin_stocks: most order functions take only `extendedHours` and always send `market_hours=regular_hours` ([orders.py][rs-3]). robin_stocks_v2: `extendedHours=True` changes `regular_hours` to `extended_hours`, but not the reverse ([orders.py][v2-3]). | Two arguments, `extended_hours` and `market_hours`. When `market_hours` is given, `extended_hours` is set from it, so the two fields agree. `extended_hours=True` alone sends no `market_hours` ([client.py][ph-3]). | One argument, `market_hours`, which sets both fields, so the two agree. An order by dollar amount sends `market_hours` alone. Only limit orders are accepted outside regular hours ([bodies.py][gr-3a], [checks.py][gr-3b]). |
| Stop-loss and stop-limit buy | Both sent as `type=limit`, `trigger=stop`, with `preset_percent_limit` 0.05 in regular hours. The stop-loss buy's limit price is its stop price (robin_stocks: [orders.py][rs-4]; robin_stocks_v2: [orders.py][v2-4]). | Stop-loss buy: `type=market`, `trigger=stop`, price set to the stop. Stop-limit buy: `type=limit`, `trigger=stop`. No collar or buffer on either ([client.py][ph-4]). | Stop-loss buy: `type=market`, `trigger=stop`, price set to the stop. Stop-limit buy: `type=limit`, `trigger=stop`. No collar or buffer on either ([bodies.py][gr-4]). |
| Market sell default time in force | `gtc`. robin_stocks: fractional market sells get `gfd` ([orders.py][rs-5]). robin_stocks_v2: fractional and tax-lot sells get `gfd` ([orders.py][v2-5]). | `gtc`. Sells by dollar amount: `gfd` ([client.py][ph-5]). | `gfd`. `gtc` is refused on any market stock order ([market_methods.py][gr-5a], [checks.py][gr-5b]). |
| Crypto price and quantity increments | Not checked. The caller's price and quantity are sent unrounded; prices and quantities the library computes are rounded to 2, 4 or 6 decimals by size (robin_stocks: [orders.py][rs-6], [helper.py][rs-round]; robin_stocks_v2: [orders.py][v2-6], [helper.py][v2-round]). | Not checked. Nothing is rounded: the caller's order is sent as given ([crypto/client.py][ph-6]). | Checked: a price or quantity off the pair's increments is refused (a dollar amount isn't checked). The caller's values are never rounded; values the library computes are rounded onto the increments ([order_checks.py][gr-6a], [placement.py][gr-6b], [order_placement.py][gr-6c]). |
| Stock price below $1 | Rounded to 4 decimals below $1, and to 6 at or below $0.01. Not checked against the tick (robin_stocks: [helper.py][rs-round]; robin_stocks_v2: [helper.py][v2-round]). | Not rounded and not checked against the tick: the caller's price is sent as given ([client.py][ph-7]). | Not rounded. Checked: at most 4 decimals below $1 and 2 at $1 or more, and a multiple of the instrument's tick when it has one. Anything else is refused ([increments.py][gr-7a], [pipeline.py][gr-7b]). |

Robinhood refuses an order sent with `extended_hours=True` and `market_hours=regular_hours`,
answering "Extended hours and market hours mismatch."
([issue 46](https://github.com/Jartan-LLC/greenrobin-stocks/issues/46)).

The pyhood column describes its library, `PyhoodClient` and `CryptoClient`. Its `pyhood`
command-line tool adds checks before it calls the library. It refuses a zero, negative or
non-numeric quantity, price, stop or trail ([onboarding.py][ph-cli-positive]), and it places an
order only after a preview, with a confirmation code tied to the order's terms and the day
([cli.py][ph-cli-code]). The preview's other checks, such as the option's expiration and strike and
the crypto pair's maximum order size, run on the preview step only; the step that places the order
relies on the code. With confirmation turned off in the user's settings, the tool places an order at
or below the user's value threshold without asking. Its default time in force is `gfd`.

## Other differences

| | robin_stocks 3.4.0 and robin_stocks_v2 | pyhood | greenrobin-stocks 4.0.0 |
|---|---|---|---|
| Failed or rejected order | A failed POST is printed and returns `None`; a 400 to 403 rejection is returned like any other result (robin_stocks: [helper.py][rs-err]; robin_stocks_v2: [helper.py][v2-err]). | A rejection raises `OrderError` with the field errors ([client.py][ph-err]). | A failure raises. When an order may have been placed, the error says what to look for before placing it again: for an app order, the open orders and order history; for a Crypto Trading API order, its `client_order_id` in `get_all_crypto_api_orders()`. A Crypto Trading API order's error carries the `client_order_id` it was sent with ([entries.py][gr-err-a], [entries.py][gr-err-b], [order_errors.py][gr-err-c]; the note is quoted in [Error handling](project:error-handling.md#cryptoapiordersenterror)). |
| Cancel all | Ignores each cancel's result and always prints that all orders were cancelled (robin_stocks: [orders.py][rs-cancel]). robin_stocks_v2 also returns the orders it tried to cancel ([orders.py][v2-cancel]). | Cancels only `pending`, `unconfirmed` and `queued` orders, so `confirmed` and `partially_filled` orders stay open. | Cancels every order Robinhood still offers a cancel for, from the whole order history, in the default account unless accounts are named. A failed cancel doesn't stop the rest; afterwards any failure, or an open order it couldn't name, raises `CancelAllError` with the orders cancelled and failed ([routines.py][gr-cancel-a], [routines.py][gr-cancel-b], [cancel_all.py][gr-cancel-c]). |
| Stored session | robin_stocks: a pickle under `~/.tokens/`, written with default permissions and read with `pickle.load`, so anyone who can write the file can run code in your process ([authentication.py][rs-session]). robin_stocks_v2: JSON under `~/.tokens/`, written with default permissions ([authentication.py][v2-session]). | JSON at `~/.pyhood/session.json`, written owner-only (`0600`) ([secure_files.py][ph-session]). | Written owner-only (`0600`) through a temporary file replaced in one step. A directory the library creates for it is `0700` ([store.py][gr-session-a], [files.py][gr-session-b], [files.py][gr-session-c]). |
| Bank transfer | Amount not checked. One POST with a fresh `ref_id`, not resent (robin_stocks: [account.py][rs-transfer]; robin_stocks_v2: [account.py][v2-transfer]). | Amount not checked, and rounded to 2 decimals. Sent with no request id, and up to 3 times after a timeout or failed send ([client.py][ph-transfer]). The command-line tool refuses an amount that isn't positive or has more than 2 decimals. | Amount must be above zero with at most 2 decimals, and is never rounded. An IRA, an account the listing doesn't show, or any account but the default is refused. One POST, with a fresh `ref_id` unless the caller passes one. Sent a second time, with the same `ref_id`, only after a 401 ([_bank_records.py][gr-transfer-a], [routines.py][gr-transfer-b], [routines.py][gr-transfer-c], [attempt.py][gr-2b]). |

### robin_stocks 3.4.0

- Every order and transfer carries a fresh `ref_id`.
- An unknown stock symbol, a missing quote or a non-numeric stock price raises before anything is
  sent. An order by dollar amount under $1 is refused.
- `order_option_credit_spread` and `order_option_debit_spread` pass arguments to
  `order_option_spread` in the wrong order, so the account number receives `'gtc'`
  ([orders.py][rs-spread]).
- Single-leg option orders default `optionType` to `'both'` and take the first contract returned.
- `login(store_session=False)` prints that the login failed and returns `None` after a successful
  login ([authentication.py][rs-login]). The wait for approval in the app has no timeout.

### robin_stocks_v2

- Every order and transfer carries a fresh `ref_id`.
- An unknown stock symbol, a missing quote or a non-numeric stock price raises before anything is
  sent. An order by dollar amount under $1 is refused.
- Its bundled MCP server is read-only by default: it refuses order, transfer and cancel tools unless
  `ROBIN_STOCKS_MCP_READ_ONLY=false` is set ([config.py][v2-mcp]).
- Option orders send `override_day_trade_checks` and `override_dtbp_checks` as `False`.
- Single-leg option orders default `optionType` to `'both'` and take the first contract returned.
- The wait for approval in the app has no timeout.

### pyhood

- A trailing stop with a limit price, or with both a trail amount and a trail percent, is refused
  before sending.
- The option lookup asks for active contracts only ([client.py][ph-1b]).
- Futures orders can be checked but not placed.
- A crypto resend leaves out the `account_number` query, which the code's own comment says Robinhood
  requires. Inferred from the code: a crypto order whose response timed out can be reported as failed
  after it was placed ([crypto/client.py][ph-2b]).
- A small stock quantity can go out in scientific notation, such as `2e-06`.
- `SPX`, `NDX`, `VIX` and `RUT` options always resolve to the weekly chain (`SPXW`, `NDXP`, `VIXW`,
  `RUTW`).
- An order by dollar amount rounds the share quantity up, so a sell can sell slightly more than the
  amount asked.
- The spread order's docstring says its payload hasn't been verified against the live API.

### greenrobin-stocks 4.0.0

- `float` is refused for every number sent; the error says to pass a `str` or `Decimal`.
- With no account number, every method that takes one reads or acts on the default account: the
  one Robinhood marks, or the only listed account. No default, or more than one, raises `DefaultAccountError`.
- An option record whose id doesn't match the one asked for is refused. A single-leg option
  order's direction follows its side: a buy is sent as a debit, a sell as a credit.
- A trailing stop that would trigger at once is refused.
- Error messages don't carry the `Authorization` header.
- A stock market buy by quantity is sent as a limit order at the ask, rounded up, with
  `preset_percent_limit` 0.05. The library adds nothing above the ask itself. Stock orders by
  dollar amount, stock market sells and option market orders carry no collar. An app crypto
  market order is sent at the ask plus 1% (buy) or the bid less 5% (sell), the collar Robinhood
  documents for crypto market orders, rounded toward the quote to the pair's price increment.
  Where the increment is too coarse to put a price between the quote and its collar, it is sent
  at the ask rounded up or the bid rounded down, which can be further from the quote than 1% or
  5%.
- A stock order by dollar amount, buy or sell, is a dollar-based market order: it sends the amount
  and no quantity or price, and Robinhood sizes the order. An app crypto order by dollar amount
  sends a quantity worked out from the amount and rounded up to the pair's step, on sells too; one
  on the Crypto Trading API sends the amount.
- A spread's net price off the multi-leg tick of a chain its legs sit on is refused before it is
  sent, at every net price, with whole cents the rule where no chain gives that tick
  ([issue 151](https://github.com/Jartan-LLC/greenrobin-stocks/issues/151)).
- An SPX debit spread was accepted in a live check
  ([Limitations](project:limitations.md#option-spread-orders)).
- An order or spread leg that opens a position on an option that isn't active, or whose
  `tradability` isn't `"tradable"`, is refused before it is sent. A close on such an option is
  sent, for Robinhood to accept or refuse, except a close by contract on an option that isn't
  active, which finds no option.
- The stock tick check is skipped when the instrument has no `min_tick_size`.
- A redirect that keeps an order's POST, PATCH or DELETE, with its body (a 307 or 308, or a 301
  to a PATCH or DELETE), sends it on only to an `https` Robinhood host; one to any other URL is
  refused before anything is sent there.
- No live read has confirmed the tax-lot sell's fee fields.

## Not compared

Clients for Robinhood's official Agentic Trading MCP server, such as
[robin-sdk](https://github.com/gordil/robin-python-SDK) 0.1.4 and
[robinhood-mcp-wrapper](https://github.com/maks-emelyanov/robinhood-mcp-wrapper) 0.1.0, both read
on 2026-11-29, are left out: they place orders through Robinhood's own server, in the separate
agentic account that
[Robinhood's Agentic Trading](https://robinhood.com/us/en/support/articles/trading-with-your-agent/)
creates, not in the main brokerage account.

## Open questions

The code doesn't settle these for any library:

- Whether Robinhood deduplicates a resent order on its request id (`ref_id`, or `client_order_id`
  on the Crypto Trading API), and whether it deduplicates a transfer sent with no id. Whether the
  resends above can place a second order depends on it.
- Whether Robinhood applies `preset_percent_limit` 0.05 as a collar.
- How Robinhood treats `extended_hours=False` sent with a `market_hours` other than
  `regular_hours`, or `extended_hours` sent without `market_hours`.
- How Robinhood answers an order with an invalid value: a zero or negative quantity, a limit order
  with no price, or an option leg that names no option.
- Whether Robinhood accepts an order that closes a position on an inactive option, placed by the
  option's id.
- Which price increment Robinhood applies at or below $0.01.

[rs]: https://github.com/jmfernandes/robin_stocks
[rs-1a]: https://github.com/jmfernandes/robin_stocks/blob/8cef44a533aa485d30513f62c64f3c684bdccaa0/robin_stocks/robinhood/orders.py#L823-L839
[rs-1b]: https://github.com/jmfernandes/robin_stocks/blob/8cef44a533aa485d30513f62c64f3c684bdccaa0/robin_stocks/robinhood/helper.py#L141-L144
[rs-2]: https://github.com/jmfernandes/robin_stocks/blob/8cef44a533aa485d30513f62c64f3c684bdccaa0/robin_stocks/robinhood/orders.py#L1511-L1522
[rs-3]: https://github.com/jmfernandes/robin_stocks/blob/8cef44a533aa485d30513f62c64f3c684bdccaa0/robin_stocks/robinhood/orders.py#L842-L860
[rs-4]: https://github.com/jmfernandes/robin_stocks/blob/8cef44a533aa485d30513f62c64f3c684bdccaa0/robin_stocks/robinhood/orders.py#L868-L871
[rs-5]: https://github.com/jmfernandes/robin_stocks/blob/8cef44a533aa485d30513f62c64f3c684bdccaa0/robin_stocks/robinhood/orders.py#L504
[rs-6]: https://github.com/jmfernandes/robin_stocks/blob/8cef44a533aa485d30513f62c64f3c684bdccaa0/robin_stocks/robinhood/orders.py#L1493
[rs-round]: https://github.com/jmfernandes/robin_stocks/blob/8cef44a533aa485d30513f62c64f3c684bdccaa0/robin_stocks/robinhood/helper.py#L149-L165
[rs-err]: https://github.com/jmfernandes/robin_stocks/blob/8cef44a533aa485d30513f62c64f3c684bdccaa0/robin_stocks/robinhood/helper.py#L352-L360
[rs-cancel]: https://github.com/jmfernandes/robin_stocks/blob/8cef44a533aa485d30513f62c64f3c684bdccaa0/robin_stocks/robinhood/orders.py#L248-L302
[rs-session]: https://github.com/jmfernandes/robin_stocks/blob/8cef44a533aa485d30513f62c64f3c684bdccaa0/robin_stocks/robinhood/authentication.py#L213-L218
[rs-transfer]: https://github.com/jmfernandes/robin_stocks/blob/8cef44a533aa485d30513f62c64f3c684bdccaa0/robin_stocks/robinhood/account.py#L299-L344
[rs-spread]: https://github.com/jmfernandes/robin_stocks/blob/8cef44a533aa485d30513f62c64f3c684bdccaa0/robin_stocks/robinhood/orders.py#L915
[rs-login]: https://github.com/jmfernandes/robin_stocks/blob/8cef44a533aa485d30513f62c64f3c684bdccaa0/robin_stocks/robinhood/authentication.py#L208-L224
[v2]: https://github.com/DhruvaBansal00/robin_stocks_v2
[v2-commit]: https://github.com/DhruvaBansal00/robin_stocks_v2/tree/cd2f4f368fba60ae45d139095238a5aadb7a1daa
[v2-1a]: https://github.com/DhruvaBansal00/robin_stocks_v2/blob/cd2f4f368fba60ae45d139095238a5aadb7a1daa/robin_stocks/robinhood/orders.py#L978-L993
[v2-1b]: https://github.com/DhruvaBansal00/robin_stocks_v2/blob/cd2f4f368fba60ae45d139095238a5aadb7a1daa/robin_stocks/robinhood/helper.py#L174-L180
[v2-2]: https://github.com/DhruvaBansal00/robin_stocks_v2/blob/cd2f4f368fba60ae45d139095238a5aadb7a1daa/robin_stocks/robinhood/orders.py#L1806-L1817
[v2-3]: https://github.com/DhruvaBansal00/robin_stocks_v2/blob/cd2f4f368fba60ae45d139095238a5aadb7a1daa/robin_stocks/robinhood/orders.py#L975-L976
[v2-4]: https://github.com/DhruvaBansal00/robin_stocks_v2/blob/cd2f4f368fba60ae45d139095238a5aadb7a1daa/robin_stocks/robinhood/orders.py#L1017-L1028
[v2-5]: https://github.com/DhruvaBansal00/robin_stocks_v2/blob/cd2f4f368fba60ae45d139095238a5aadb7a1daa/robin_stocks/robinhood/orders.py#L527
[v2-6]: https://github.com/DhruvaBansal00/robin_stocks_v2/blob/cd2f4f368fba60ae45d139095238a5aadb7a1daa/robin_stocks/robinhood/orders.py#L1784-L1793
[v2-round]: https://github.com/DhruvaBansal00/robin_stocks_v2/blob/cd2f4f368fba60ae45d139095238a5aadb7a1daa/robin_stocks/robinhood/helper.py#L222-L238
[v2-err]: https://github.com/DhruvaBansal00/robin_stocks_v2/blob/cd2f4f368fba60ae45d139095238a5aadb7a1daa/robin_stocks/robinhood/helper.py#L448-L453
[v2-cancel]: https://github.com/DhruvaBansal00/robin_stocks_v2/blob/cd2f4f368fba60ae45d139095238a5aadb7a1daa/robin_stocks/robinhood/orders.py#L254-L307
[v2-session]: https://github.com/DhruvaBansal00/robin_stocks_v2/blob/cd2f4f368fba60ae45d139095238a5aadb7a1daa/robin_stocks/robinhood/authentication.py#L236-L247
[v2-transfer]: https://github.com/DhruvaBansal00/robin_stocks_v2/blob/cd2f4f368fba60ae45d139095238a5aadb7a1daa/robin_stocks/robinhood/account.py#L411-L445
[v2-mcp]: https://github.com/DhruvaBansal00/robin_stocks_v2/blob/cd2f4f368fba60ae45d139095238a5aadb7a1daa/robin_stocks_mcp/config.py#L26
[ph]: https://github.com/jamestford/pyhood
[ph-1a]: https://github.com/jamestford/pyhood/blob/a9eead5d1d9c971c0eded24d1b4c564c6c37ef0e/pyhood/client.py#L1608-L1820
[ph-1b]: https://github.com/jamestford/pyhood/blob/a9eead5d1d9c971c0eded24d1b4c564c6c37ef0e/pyhood/client.py#L1508-L1524
[ph-2a]: https://github.com/jamestford/pyhood/blob/a9eead5d1d9c971c0eded24d1b4c564c6c37ef0e/pyhood/http.py#L60-L131
[ph-2b]: https://github.com/jamestford/pyhood/blob/a9eead5d1d9c971c0eded24d1b4c564c6c37ef0e/pyhood/crypto/client.py#L115-L250
[ph-3]: https://github.com/jamestford/pyhood/blob/a9eead5d1d9c971c0eded24d1b4c564c6c37ef0e/pyhood/client.py#L1654-L1657
[ph-4]: https://github.com/jamestford/pyhood/blob/a9eead5d1d9c971c0eded24d1b4c564c6c37ef0e/pyhood/client.py#L1688-L1707
[ph-5]: https://github.com/jamestford/pyhood/blob/a9eead5d1d9c971c0eded24d1b4c564c6c37ef0e/pyhood/client.py#L1573
[ph-6]: https://github.com/jamestford/pyhood/blob/a9eead5d1d9c971c0eded24d1b4c564c6c37ef0e/pyhood/crypto/client.py#L369-L370
[ph-7]: https://github.com/jamestford/pyhood/blob/a9eead5d1d9c971c0eded24d1b4c564c6c37ef0e/pyhood/client.py#L1729-L1730
[ph-err]: https://github.com/jamestford/pyhood/blob/a9eead5d1d9c971c0eded24d1b4c564c6c37ef0e/pyhood/client.py#L1780-L1797
[ph-session]: https://github.com/jamestford/pyhood/blob/a9eead5d1d9c971c0eded24d1b4c564c6c37ef0e/pyhood/secure_files.py#L30-L45
[ph-transfer]: https://github.com/jamestford/pyhood/blob/a9eead5d1d9c971c0eded24d1b4c564c6c37ef0e/pyhood/client.py#L937-L960
[ph-cli-positive]: https://github.com/jamestford/pyhood/blob/a9eead5d1d9c971c0eded24d1b4c564c6c37ef0e/pyhood/onboarding.py#L1249-L1258
[ph-cli-code]: https://github.com/jamestford/pyhood/blob/a9eead5d1d9c971c0eded24d1b4c564c6c37ef0e/pyhood/cli.py#L972-L985
[gr-1a]: https://github.com/Jartan-LLC/greenrobin-stocks/blob/5944e508a7fee2355bed4607fd322da34d313f6a/src/greenrobin_stocks/_inputs/numeric_input.py#L103-L113
[gr-1b]: https://github.com/Jartan-LLC/greenrobin-stocks/blob/5944e508a7fee2355bed4607fd322da34d313f6a/src/greenrobin_stocks/_stock_orders/_placement/checks.py#L343-L361
[gr-1c]: https://github.com/Jartan-LLC/greenrobin-stocks/blob/5944e508a7fee2355bed4607fd322da34d313f6a/src/greenrobin_stocks/_options/_lookups/search.py#L287-L293
[gr-2a]: https://github.com/Jartan-LLC/greenrobin-stocks/blob/5944e508a7fee2355bed4607fd322da34d313f6a/src/greenrobin_stocks/_request/attempt.py#L504-L527
[gr-2b]: https://github.com/Jartan-LLC/greenrobin-stocks/blob/5944e508a7fee2355bed4607fd322da34d313f6a/src/greenrobin_stocks/_request/attempt.py#L578-L584
[gr-2c]: https://github.com/Jartan-LLC/greenrobin-stocks/blob/5944e508a7fee2355bed4607fd322da34d313f6a/src/greenrobin_stocks/_request/retry.py#L68-L69
[gr-2d]: https://github.com/Jartan-LLC/greenrobin-stocks/blob/5944e508a7fee2355bed4607fd322da34d313f6a/src/greenrobin_stocks/_crypto_trading_api/order_placement.py#L237-L254
[gr-2e]: https://github.com/Jartan-LLC/greenrobin-stocks/blob/5944e508a7fee2355bed4607fd322da34d313f6a/src/greenrobin_stocks/_request/attempt.py#L460-L464
[gr-3a]: https://github.com/Jartan-LLC/greenrobin-stocks/blob/5944e508a7fee2355bed4607fd322da34d313f6a/src/greenrobin_stocks/_stock_orders/_placement/bodies.py#L143-L158
[gr-3b]: https://github.com/Jartan-LLC/greenrobin-stocks/blob/5944e508a7fee2355bed4607fd322da34d313f6a/src/greenrobin_stocks/_stock_orders/_placement/checks.py#L492-L508
[gr-4]: https://github.com/Jartan-LLC/greenrobin-stocks/blob/5944e508a7fee2355bed4607fd322da34d313f6a/src/greenrobin_stocks/_stock_orders/_placement/bodies.py#L232-L241
[gr-5a]: https://github.com/Jartan-LLC/greenrobin-stocks/blob/5944e508a7fee2355bed4607fd322da34d313f6a/src/greenrobin_stocks/_stock_orders/_placement/market_methods.py#L315-L321
[gr-5b]: https://github.com/Jartan-LLC/greenrobin-stocks/blob/5944e508a7fee2355bed4607fd322da34d313f6a/src/greenrobin_stocks/_stock_orders/_placement/checks.py#L473-L489
[gr-6a]: https://github.com/Jartan-LLC/greenrobin-stocks/blob/5944e508a7fee2355bed4607fd322da34d313f6a/src/greenrobin_stocks/_crypto/order_checks.py#L246-L264
[gr-6b]: https://github.com/Jartan-LLC/greenrobin-stocks/blob/5944e508a7fee2355bed4607fd322da34d313f6a/src/greenrobin_stocks/_crypto/placement.py#L101-L103
[gr-6c]: https://github.com/Jartan-LLC/greenrobin-stocks/blob/5944e508a7fee2355bed4607fd322da34d313f6a/src/greenrobin_stocks/_crypto_trading_api/order_placement.py#L443-L476
[gr-7a]: https://github.com/Jartan-LLC/greenrobin-stocks/blob/5944e508a7fee2355bed4607fd322da34d313f6a/src/greenrobin_stocks/_stock_orders/_placement/increments.py#L46-L73
[gr-7b]: https://github.com/Jartan-LLC/greenrobin-stocks/blob/5944e508a7fee2355bed4607fd322da34d313f6a/src/greenrobin_stocks/_stock_orders/_placement/pipeline.py#L79-L85
[gr-err-a]: https://github.com/Jartan-LLC/greenrobin-stocks/blob/5944e508a7fee2355bed4607fd322da34d313f6a/src/greenrobin_stocks/_request/entries.py#L102-L105
[gr-err-b]: https://github.com/Jartan-LLC/greenrobin-stocks/blob/5944e508a7fee2355bed4607fd322da34d313f6a/src/greenrobin_stocks/_request/entries.py#L229-L242
[gr-err-c]: https://github.com/Jartan-LLC/greenrobin-stocks/blob/5944e508a7fee2355bed4607fd322da34d313f6a/src/greenrobin_stocks/_crypto_trading_api/order_errors.py#L77-L84
[gr-cancel-a]: https://github.com/Jartan-LLC/greenrobin-stocks/blob/5944e508a7fee2355bed4607fd322da34d313f6a/src/greenrobin_stocks/_stock_orders/_cancels/routines.py#L196-L200
[gr-cancel-b]: https://github.com/Jartan-LLC/greenrobin-stocks/blob/5944e508a7fee2355bed4607fd322da34d313f6a/src/greenrobin_stocks/_stock_orders/_cancels/routines.py#L96-L106
[gr-cancel-c]: https://github.com/Jartan-LLC/greenrobin-stocks/blob/5944e508a7fee2355bed4607fd322da34d313f6a/src/greenrobin_stocks/_orders/cancel_all.py#L327-L357
[gr-session-a]: https://github.com/Jartan-LLC/greenrobin-stocks/blob/5944e508a7fee2355bed4607fd322da34d313f6a/src/greenrobin_stocks/_sessions/store.py#L66-L68
[gr-session-b]: https://github.com/Jartan-LLC/greenrobin-stocks/blob/5944e508a7fee2355bed4607fd322da34d313f6a/src/greenrobin_stocks/_core/files.py#L36-L76
[gr-session-c]: https://github.com/Jartan-LLC/greenrobin-stocks/blob/5944e508a7fee2355bed4607fd322da34d313f6a/src/greenrobin_stocks/_core/files.py#L116-L133
[gr-transfer-a]: https://github.com/Jartan-LLC/greenrobin-stocks/blob/5944e508a7fee2355bed4607fd322da34d313f6a/src/greenrobin_stocks/_banking/_bank_records.py#L186-L195
[gr-transfer-b]: https://github.com/Jartan-LLC/greenrobin-stocks/blob/5944e508a7fee2355bed4607fd322da34d313f6a/src/greenrobin_stocks/_banking/_transfers/routines.py#L115-L125
[gr-transfer-c]: https://github.com/Jartan-LLC/greenrobin-stocks/blob/5944e508a7fee2355bed4607fd322da34d313f6a/src/greenrobin_stocks/_banking/_transfers/routines.py#L216-L249
