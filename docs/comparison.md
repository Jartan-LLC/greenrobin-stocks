# Order safety in Python libraries for Robinhood

<!--
The greenrobin-stocks column was first read on 2026-11-24. Its cells have no links into the code
because 4.0.0 has no release commit to pin them to yet.
-->

This page compares how four Python libraries for Robinhood handle the orders they send. Each
column describes its library's code at the version below, read on the date given; the library may
have changed since. The code was read, not run, so each cell says what the library sends, not
what Robinhood does with it.

| Library | Version read | Read on |
|---|---|---|
| [robin_stocks][rs] | 3.4.0 | 2026-11-29 |
| [robin_stocks_v2][v2], a community fork of robin_stocks | commit [`cd2f4f3`][v2-commit] | 2026-11-29 |
| [pyhood][ph] | 0.26.0 | 2026-11-29 |
| greenrobin-stocks | 4.0.0, before its release | 2026-11-30 |

## Order behaviour

| | [robin_stocks][rs] 3.4.0 | [robin_stocks_v2][v2] at commit [`cd2f4f3`][v2-commit] | [pyhood][ph] 0.26.0 | greenrobin-stocks 4.0.0 |
|---|---|---|---|---|
| Zero, negative or non-numeric quantity or price, or an option that can't be found | Sends zero, negative and non-numeric quantities and negative prices; a non-numeric stock price raises before sending. A zero price is read as no price, so the order goes out as another type. An option that can't be found is still ordered ([orders.py][rs-1a], [helper.py][rs-1b]). | Sends zero, negative and non-numeric quantities and negative prices; a non-numeric stock price raises before sending. A zero price is read as no price, so the order goes out as another type. An option that can't be found is still ordered ([orders.py][v2-1a], [helper.py][v2-1b]). | Sends zero, negative and non-numeric quantities and prices. A zero price sends a limit order with no price. An option that can't be found raises before sending ([client.py][ph-1a], [client.py][ph-1b]). | Refuses zero, negative and non-numeric quantities and prices before sending, and refuses `float`. An option that can't be found raises before sending. |
| Order POST that times out or fails | Stock and option orders: sent once. Crypto orders: sent up to 3 times, back to back with the same `ref_id`, after a timeout, failed send or server error ([orders.py][rs-2]). | Stock and option orders: sent once. Crypto orders: sent up to 3 times, back to back with the same `ref_id`, after a timeout, failed send or server error ([orders.py][v2-2]). | Stock and option orders: sent up to 3 times with the same `ref_id`, after a timeout, failed send or 429, not after a server error ([http.py][ph-2a]). Crypto orders: sent up to 4 times with the same `client_order_id`, after a request error or 429 ([crypto/client.py][ph-2b]). | Sent once. Sent a second time, with the same `ref_id`, only after a 401, with the session renewed. Not resent after a timeout, failed send or server error. |
| Extended-hours stock order | Two arguments, `extendedHours` and `market_hours`, sent as two fields that can contradict each other. Most order functions take only `extendedHours` and always send `market_hours=regular_hours` ([orders.py][rs-3]). | Two arguments, `extendedHours` and `market_hours`, sent as two fields that can contradict each other. `extendedHours=True` changes `regular_hours` to `extended_hours`, but not the reverse ([orders.py][v2-3]). | Two arguments, `extended_hours` and `market_hours`. When `market_hours` is given, `extended_hours` is set from it, so the two fields agree. `extended_hours=True` alone sends no `market_hours` ([client.py][ph-3]). | One argument, `market_hours`. Both fields are set from it, so the two fields agree. Only limit orders are accepted outside regular hours. |
| Stop-loss and stop-limit buy | Both sent as `type=limit`, `trigger=stop`, with `preset_percent_limit` 0.05 in regular hours. The stop-loss buy's limit price is its stop price ([orders.py][rs-4]). | Both sent as `type=limit`, `trigger=stop`, with `preset_percent_limit` 0.05 in regular hours. The stop-loss buy's limit price is its stop price ([orders.py][v2-4]). | Stop-loss buy: `type=market`, `trigger=stop`, price set to the stop. Stop-limit buy: `type=limit`, `trigger=stop`. No collar or buffer on either ([client.py][ph-4]). | Stop-loss buy: `type=market`, `trigger=stop`, price set to the stop. Stop-limit buy: `type=limit`, `trigger=stop`. No collar or buffer on either. |
| Market sell default time in force | `gtc`. Fractional market sells: `gfd` ([orders.py][rs-5]). | `gtc`. Fractional and tax-lot sells: `gfd` ([orders.py][v2-5]). | `gtc`. Sells by dollar amount: `gfd` ([client.py][ph-5]). | `gfd`. `gtc` is refused on any market stock order. |
| Crypto price and quantity increments | Not checked. The caller's price and quantity are sent unrounded; prices and quantities the library computes are rounded to 2, 4 or 6 decimals by size ([orders.py][rs-6], [helper.py][rs-round]). | Not checked. The caller's price and quantity are sent unrounded; prices and quantities the library computes are rounded to 2, 4 or 6 decimals by size ([orders.py][v2-6], [helper.py][v2-round]). | Not checked. Nothing is rounded: the caller's order is sent as given ([crypto/client.py][ph-6]). | Checked: a price or quantity off the pair's increments is refused (a dollar amount isn't checked). The caller's values are never rounded; values the library computes are rounded onto the increments. |
| Stock price below $1 | Rounded to 4 decimals below $1, and to 6 at or below $0.01. Not checked against the tick ([helper.py][rs-round]). | Rounded to 4 decimals below $1, and to 6 at or below $0.01. Not checked against the tick ([helper.py][v2-round]). | Not rounded and not checked against the tick: the caller's price is sent as given ([client.py][ph-7]). | Not rounded. Checked: at most 4 decimals below $1 and 2 at $1 or more, and a multiple of the instrument's tick when it has one. Anything else is refused. |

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

| | robin_stocks 3.4.0 | robin_stocks_v2 | pyhood | greenrobin-stocks 4.0.0 |
|---|---|---|---|---|
| Failed or rejected order | A failed POST is printed and returns `None`; a 400 to 403 rejection is returned like any other result ([helper.py][rs-err]). | A failed POST is printed and returns `None`; a 400 to 403 rejection is returned like any other result ([helper.py][v2-err]). | A rejection raises `OrderError` with the field errors ([client.py][ph-err]). | A failure raises. When the order may have been placed, the error says to read the open orders and order history before placing it again. |
| Cancel all | Ignores each cancel's result and always prints that all orders were cancelled ([orders.py][rs-cancel]). | Ignores each cancel's result and always prints that all orders were cancelled. Returns the orders it tried to cancel ([orders.py][v2-cancel]). | Cancels only `pending`, `unconfirmed` and `queued` orders, so `confirmed` and `partially_filled` orders stay open. Stock cancel-all covers the default account only ([client.py][ph-cancel]). | Cancels every order Robinhood still offers a cancel for, from the whole order history, in every account unless one is named. A failed cancel doesn't stop the rest; afterwards any failure, or an open order it couldn't name, raises `CancelAllError` with the orders cancelled and failed. |
| Stored session | A pickle under `~/.tokens/`, written with default permissions and read with `pickle.load`, so anyone who can write the file can run code in your process ([authentication.py][rs-session]). | JSON under `~/.tokens/`, written with default permissions ([authentication.py][v2-session]). | JSON at `~/.pyhood/session.json`, written owner-only (`0600`) ([secure_files.py][ph-session]). | Written owner-only (`0600`) in a `0700` directory, through a temporary file replaced in one step. |
| Bank transfer | Amount not checked. One POST with a fresh `ref_id`, not resent ([account.py][rs-transfer]). | Amount not checked. One POST with a fresh `ref_id`, not resent ([account.py][v2-transfer]). | Amount not checked, and rounded to 2 decimals. Sent with no request id, and up to 3 times after a timeout or failed send ([client.py][ph-transfer]). The command-line tool refuses an amount that isn't positive or has more than 2 decimals. | Amount must be above zero with at most 2 decimals, and is never rounded. An IRA or an account the listing doesn't show is refused. One POST with a fresh `ref_id`. |

### robin_stocks 3.4.0

- Every order and transfer carries a fresh `ref_id`.
- An unknown stock symbol, a missing quote or a non-numeric stock price raises before anything is
  sent. An order by dollar amount under $1 is refused.
- `order_option_credit_spread` and `order_option_debit_spread` pass arguments to
  `order_option_spread` in the wrong order, so the account number receives `'gtc'`
  ([orders.py][rs-spread]).
- Single-leg option orders default `optionType` to `'both'` and take the first contract returned.
- GET requests have no timeout ([helper.py][rs-get]).
- `login(store_session=False)` prints that the login failed and returns `None` after a successful
  login ([authentication.py][rs-login]). The wait for approval in the app has no timeout.
- After a JSON POST raises, the session keeps `Content-Type: application/json` for later
  form-encoded posts ([helper.py][rs-ctype]).
- `bid_ask_timestamp` is local time with no zone.

### robin_stocks_v2

- Every order and transfer carries a fresh `ref_id`.
- An unknown stock symbol, a missing quote or a non-numeric stock price raises before anything is
  sent. An order by dollar amount under $1 is refused.
- It has an opt-in rate limiter, off by default ([helper.py][v2-rate]).
- Its bundled MCP server is read-only by default: it refuses order, transfer and cancel tools unless
  `ROBIN_STOCKS_MCP_READ_ONLY=false` is set ([config.py][v2-mcp]).
- Option orders send `override_day_trade_checks` and `override_dtbp_checks` as `False`.
- Single-leg option orders default `optionType` to `'both'` and take the first contract returned.
- GET requests have no timeout ([helper.py][v2-get]).
- The wait for approval in the app has no timeout.
- It installs under the same name as robin_stocks, `robin_stocks`, so the two can't be installed
  side by side. It isn't on PyPI.
- `bid_ask_timestamp` is local time with no zone.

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
- After a JSON POST raises, the session keeps `Content-Type: application/json` for later
  form-encoded posts.
- The spread order's docstring says its payload hasn't been verified against the live API.

### greenrobin-stocks 4.0.0

- `float` is refused for every number sent; the error says to pass a `str` or `Decimal`.
- With no account number, an order goes to the account Robinhood marks as the default. No default,
  or more than one, raises `DefaultAccountError`.
- An option record whose id doesn't match the one asked for is refused. A buy marked `credit` or a
  sell marked `debit` is refused.
- A trailing stop that would trigger at once is refused.
- Error messages don't carry the `Authorization` header.
- A market buy is sent as a limit order at the ask, rounded up, with `preset_percent_limit` 0.05.
  The library adds nothing above the ask itself. Stock market sells, option market orders and crypto
  market orders carry no collar.
- An order by dollar amount rounds the share quantity up, so a sell can sell slightly more than the
  amount asked.
- A spread's price is checked for whole cents only, not against the options' ticks
  ([issue 151](https://github.com/Jartan-LLC/greenrobin-stocks/issues/151)).
- An order by option id that opens a position on an option that isn't active is refused before
  it is sent. A close on such an option is sent, for Robinhood to accept or refuse.
- The stock tick check is skipped when the instrument has no `min_tick_size`.
- A 307 or 308 redirect sends an order POST on, with its body, to the URL the redirect names.
- The tax-lot sell's form version and fee fields haven't been confirmed by a live order.
- `bid_ask_timestamp` is local time with no zone.

## Not compared

Clients for Robinhood's official Agentic Trading MCP server, such as robin-sdk and
robinhood-mcp-wrapper, are left out: they place orders through Robinhood's own server, in the
separate agentic account that Robinhood's Agentic Trading creates, not in the main brokerage
account.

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
[rs-get]: https://github.com/jmfernandes/robin_stocks/blob/8cef44a533aa485d30513f62c64f3c684bdccaa0/robin_stocks/robinhood/helper.py#L275
[rs-login]: https://github.com/jmfernandes/robin_stocks/blob/8cef44a533aa485d30513f62c64f3c684bdccaa0/robin_stocks/robinhood/authentication.py#L208-L224
[rs-ctype]: https://github.com/jmfernandes/robin_stocks/blob/8cef44a533aa485d30513f62c64f3c684bdccaa0/robin_stocks/robinhood/helper.py#L345-L349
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
[v2-rate]: https://github.com/DhruvaBansal00/robin_stocks_v2/blob/cd2f4f368fba60ae45d139095238a5aadb7a1daa/robin_stocks/robinhood/helper.py#L306-L320
[v2-mcp]: https://github.com/DhruvaBansal00/robin_stocks_v2/blob/cd2f4f368fba60ae45d139095238a5aadb7a1daa/robin_stocks_mcp/config.py#L26
[v2-get]: https://github.com/DhruvaBansal00/robin_stocks_v2/blob/cd2f4f368fba60ae45d139095238a5aadb7a1daa/robin_stocks/robinhood/helper.py#L367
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
[ph-cancel]: https://github.com/jamestford/pyhood/blob/a9eead5d1d9c971c0eded24d1b4c564c6c37ef0e/pyhood/client.py#L2404
[ph-session]: https://github.com/jamestford/pyhood/blob/a9eead5d1d9c971c0eded24d1b4c564c6c37ef0e/pyhood/secure_files.py#L30-L45
[ph-transfer]: https://github.com/jamestford/pyhood/blob/a9eead5d1d9c971c0eded24d1b4c564c6c37ef0e/pyhood/client.py#L937-L960
[ph-cli-positive]: https://github.com/jamestford/pyhood/blob/a9eead5d1d9c971c0eded24d1b4c564c6c37ef0e/pyhood/onboarding.py#L1249-L1258
[ph-cli-code]: https://github.com/jamestford/pyhood/blob/a9eead5d1d9c971c0eded24d1b4c564c6c37ef0e/pyhood/cli.py#L972-L985
