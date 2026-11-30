# Changelog

This file lists what changes for users in each release.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

<!--
Add each change users will notice, under a heading such as ### Added, ### Changed or ### Fixed.
Say what changes for them, not how or why it was done.
Say what they must do to upgrade, if anything.
Put a breaking change first under its heading, starting with "Breaking:".
-->

First release on PyPI. Forked from robin_stocks 3.4.0; versions 3.4.1-3.4.16 were private
builds. The entries below are the changes from robin_stocks 3.4.0.

If you installed one of those private builds: builds made before the package moved to
`greenrobin_stocks` installed a top-level `robin_stocks` package, the same files as the public
`robin-stocks`, and overwrote them when both were installed. 4.0.0 installs only
`greenrobin_stocks`. Installing 4.0.0 with pip removes the old build's `robin_stocks` files. If
the same environment also has the public `robin-stocks`, those files were its own, so reinstall
it after upgrading, for example `pip install --force-reinstall --no-deps robin-stocks==3.4.0`.

### Added

- `greenrobin_stocks.Client` and `greenrobin_stocks.AsyncClient`. Each client holds its own
  session, login and settings, so several clients in one process are independent.
  `AsyncClient` has the same methods, arguments and results as `Client`, as coroutines that
  don't block the event loop. One `Client` may be used from several threads; one
  `AsyncClient` from one event loop. Logins on one client take turns: a `login()` or
  `login_with_tokens()` called while another runs on the same client waits for it to end.
  Close a client with `close()`, or use it in a `with` (or `async with`) block.
- `http_client=` on both clients takes your own `httpx2.Client` or `httpx2.AsyncClient`, for
  proxies, hooks and custom transports; the client never reconfigures it and leaves it open
  when it closes.
- `timeout=` on both clients bounds every wait of each request (connect, write, read, pool),
  30 seconds each by default.
- Session settings on both clients' constructors: `session_path`, `session_name`,
  `store_session`, `expires_in`, `scope` and `keep_alive_age`, each checked when the client is
  built (`TypeError` or `ValueError` naming the setting).
- Session renewal (#64, #81): `login()` refreshes a stored session Robinhood refuses before
  asking for a full login; a client renews its session before a request when the token is
  within 60 seconds of expiry, and once after a 401, then resends the request once; a session
  older than `keep_alive_age` (24 hours by default, `None` turns it off) is renewed at its
  next call. Any number of processes, threads, clients and coroutines can share one session
  file: one renewal rotates the pair and the others pick it up. A client logged in with a
  username picks up only a pair saved for that username: a pair saved for another username, or
  for none, makes its renewing call raise `SessionUsernameMismatchError` before sending
  anything, leaving the file and the client's session as they were. When a session can't be
  renewed, the call raises `FullLoginRequiredError`; renewal never logs in with a password. A
  keep-alive renewal that Robinhood answers 429 or 503, or that can't connect, lets the call go
  ahead with the current token while it isn't within 60 seconds of expiry, logs a WARNING, and
  waits as long as `Retry-After` asks, at least 60 seconds, before trying the keep-alive again.
  Whichever renewal sent it, a refresh answered 429 or 503 holds that session's renewals off
  for the same wait: a renewal before a request or after a 401 raises `RetryLaterError` for
  that answer, and meanwhile each call that needs one raises `RetryLaterError` without sending
  the refresh, with `status` and `body` `None` and `retry_after` the time left.
  `refresh_token()` and `login()` still send the refresh, and the pair it brings ends the hold.
  A login or refresh answer whose `expires_in` is too large for a float gives the token no
  lifetime: the session is then renewed only after a 401 or for its age.
  `FullLoginRequiredError` takes no arguments and always holds the same message.
- `refresh_token()` on both clients renews the session once for every sharer of its file, for
  a scheduled job that keeps a stored session alive. It takes no argument and returns `None`.
- `login_with_tokens(*, access_token=None, refresh_token=None, device_token=None,
  token_type="Bearer")` logs a client in from tokens you hold, sending nothing, and stores them
  in the session file when storing is on. When that file recorded a username, it logs a
  WARNING naming the file: the next renewal of a client logged in with that username raises
  `SessionUsernameMismatchError`.
- `get_login_state()` on both clients returns a `LoginState` with `logged_in`, `kind` (a
  `LoginKind`) and `session_file`.
- A GET that Robinhood answers 429 or 503 waits and retries, as `Retry-After` asks, else after
  1, 2 and 4 seconds, then 4 seconds before each later retry: at most `max_retries` retries
  within 30 seconds of waiting (#71). `max_retries=` on both clients sets the limit, 3 by
  default; `0` turns retrying off. Past that the call raises `RetryLaterError`, with
  `retry_after` in seconds when Robinhood gave one.
- `GreenrobinStocksError`, the base of every exception the library defines, and the exceptions
  below it, all exported from `greenrobin_stocks`: `RequestFailedError` and its kinds
  `RequestRefusedError` (with `RetryLaterError` below it), `UnexpectedResponseError`,
  `RequestTimeoutError` and `ConnectionFailedError`, and `CancelAllError`, each carrying
  `method`, a redacted `url`, `status` and `body`; `UnreadableFieldError`;
  `LoginRequiredError`, `FullLoginRequiredError`, `VerificationTimeoutError` and
  `SessionUsernameMismatchError`;
  `UnknownSymbolError`, `UnknownSymbolsError` and `IncompleteResponseError`;
  `UnknownMarketError`; `DefaultAccountError`;
  `NoTradableChainError`, `OptionNotFoundError`, `AmbiguousOptionError` and `InactiveOptionError`;
  `NoCryptoAccountError`, `UnknownCryptoPairError` and `UnusableCryptoDataError`;
  `UnknownWatchlistError` and `AmbiguousWatchlistError`; `UnknownContractError` and
  `NoContractAccountError`.
- Methods with no 3.4.0 export, on both clients:
  - `build_all_holdings(*, with_dividends=False)`: the holdings of every listed account, each
    holding naming its account (#89).
  - `create_watchlist(name)`, `rename_watchlist(name, new_name)` and `delete_watchlist(name)`.
  - `get_all_accounts()`: every account Robinhood lists, several individual accounts and IRAs
    included (#38).
  - `get_crypto_id(symbol)` and `get_crypto_info_by_id(crypto_id)`.
  - `get_open_crypto_positions()`: the crypto positions with a quantity (#74).
  - `get_tax_lots(symbol)`, `get_selected_tax_lots(order_id)` and
    `get_closed_tax_lots(order_id)`, and `order_sell_tax_lot(symbol, lots, ...)`, which sells
    the open lots you choose, as a market sell or, with `limit_price`, a limit sell (#73).
  - `get_unified_transfers()`: every page of the unified transfer history (#49, #60).
  - `order_buy_option_market` and `order_sell_option_market`, good for the day by default, and
    `_by_id` twins of every single-leg option order method, which name the option by its id:
    `order_buy_option_limit_by_id`, `order_buy_option_market_by_id`,
    `order_buy_option_stop_limit_by_id`, `order_sell_option_limit_by_id`,
    `order_sell_option_market_by_id` and `order_sell_option_stop_limit_by_id`. An order that
    opens a position on an option that isn't active raises `InactiveOptionError` before it is
    sent; a close is sent, for Robinhood to accept or refuse (#74, #152).
  - `order_trailing_stop(symbol, quantity, side, trail_amount, *, trail_type, ...)`, with
    `trail_type` required.
- `account_number` on `build_holdings`, `deposit_funds_to_robinhood_account`,
  `download_all_documents`, `export_completed_option_orders`, `find_stock_orders`,
  `get_all_positions`, `get_day_trades`, `get_dividends`, `get_documents`,
  `get_historical_portfolio`, `get_total_dividends`, `order_buy_trailing_stop`,
  `order_sell_trailing_stop` and `withdraw_funds_to_bank_account`. A transfer given
  `account_number` refuses an IRA, an account whose type Robinhood doesn't send and a number
  the account listing doesn't hold, before anything is sent.
- `Account.is_ira`: `True` for a Traditional or Roth IRA, `False` for any other account,
  `None` when Robinhood sends no type (#82).
- The option methods (`get_chains`, `find_tradable_options`, `get_option_instrument_data`,
  `get_option_market_data` and the option order methods) accept the index options SPX, NDX,
  VIX, RUT and XSP (#83).
- Crypto historicals take `interval="minute"` (#74).
- Futures and event contracts on both clients (#84), built from public evidence and not yet
  confirmed against Robinhood:
  - Contracts: `get_futures_contract(symbol)` and `get_futures_contract_by_id(contract_id)`
    return a `FuturesContract`, and
    `get_futures_contracts(*, contract_ids=None, product_ids=None)` lists contracts by
    contract ids, product ids or both; how Robinhood combines the two is unconfirmed.
  - Quotes, with prices as `Decimal`: `get_futures_quote(symbol)` and
    `get_futures_quote_by_id(contract_id)` return a `FuturesQuote`, and
    `get_event_contract_quote_by_id(contract_id)` an `EventContractQuote`;
    `get_futures_quotes_by_id(contract_ids)` and `get_event_contract_quotes_by_id(contract_ids)`
    read several quotes in one request, a contract with no quote reported as an
    `UnknownContract`. A futures or event contract that doesn't exist raises
    `UnknownContractError`.
  - Futures account reads: `load_futures_profile()` returns the login's `FuturesAccount`,
    `get_all_futures_positions()` a `FuturesPosition` per position, `get_all_futures_orders()`
    every `FuturesOrder`, with its `FuturesOrderLeg` legs, `FuturesAmount` fees and
    `FuturesRealizedPnl`, and `get_futures_pnl()` a `FuturesPnl`. `FuturesPosition` and
    `FuturesPnl` model no field: read them through `.raw`.
  - Event-contract account reads: `load_event_contract_profile()`,
    `get_all_event_contract_positions()` and `get_all_event_contract_orders()` return the
    login's `EventContractAccount`, an `EventContractPosition` per position, and every
    `EventContractOrder` with its `EventContractOrderLeg` legs. `EventContractPosition` models
    only `contractId`; its other fields, quantity included, stay in `.raw`.
  - With no account for the product, the profile and P&L reads return `None`, and the
    positions and orders reads `[]`.
  - The cancel: `cancel_futures_order(order_id)` cancels one order of the login's futures
    account and returns the `FuturesOrder` Robinhood sends back, or `None` for an empty
    answer; its POST is sent once more after a 401 and never again otherwise. With no futures
    account it raises `NoContractAccountError` and sends no cancel.
  - Not included: futures order placement, a futures cancel-all and an event-contract cancel.
- Quote streaming on both clients (#85). A read-only capture of Robinhood's quote stream
  confirmed its address, its handshake, the shape of its quote events and its keepalives;
  `stream_quotes` itself is not yet confirmed against Robinhood. `stream_quotes(input_symbols)`
  subscribes to quote updates for a set of stock symbols and returns a `QuoteStream` on
  `Client`, or an `AsyncQuoteStream` on `AsyncClient`, which gives each update as a
  `StockQuoteUpdate`, with exact `Decimal` prices, as it arrives, until `close()` (`aclose()`
  on `AsyncQuoteStream`) or the end of a `with` (`async with`) block. An empty set raises
  `ValueError` before anything is sent, and an unknown symbol `UnknownQuoteSymbolsError` before
  the stream is opened.
  The stream raises `QuoteStreamEndedError` when the stream ends without the caller stopping
  it, and `QuoteStreamTimeoutError` after 150 seconds of silence; both derive from
  `QuoteStreamError`, so one `except` clause catches either. It never reconnects, so subscribe
  again after either.
- Official Crypto Trading API keys on both clients (#86): `set_crypto_api_keys`, and
  `save_crypto_api_keys`/`load_crypto_api_keys` with a private key file (0600) beside the
  session file; `CryptoApiKeysMissingError` when none are held. This and the official-API items
  below are built from Robinhood's published request and answer shapes and not yet confirmed
  against Robinhood.
- Official Crypto Trading API requests are signed with those keys and need no app login
  (#86); `CryptoApiKeysRefusedError` when Robinhood refuses the keys or the signature.
- Official Crypto Trading API reads of the crypto account, trading pairs and holdings on
  both clients (#86): `get_crypto_api_account`, `get_crypto_api_trading_pairs`,
  `get_crypto_api_trading_pairs_by_symbols` and `get_crypto_api_holdings`, returning
  `CryptoApiAccount`, `CryptoApiTradingPair` and `CryptoApiHolding`, with `Decimal`
  increments, sizes and quantities; the by-symbols read gives an `UnknownSymbol` entry for a
  symbol Robinhood leaves out; every page is read, or the call raises. In these and the
  other official-API models, a number Robinhood sends as a string reads exactly, and one it
  sends as a JSON number is read through a float, so a value with more than about 15
  significant digits is rounded.
- Official Crypto Trading API best bid and ask and estimated prices on both clients (#86):
  `get_crypto_api_best_bid_ask` and `get_crypto_api_estimated_price`, returning
  `CryptoApiBidAsk`, with an `UnknownSymbol` entry for a symbol Robinhood leaves out, and
  `CryptoApiEstimatedPrice`; the quantity is sent exactly as given, and a bad symbol, quantity
  or side is refused before anything is sent.
- Official Crypto Trading API crypto orders on both clients (#86): `order_crypto_api_market`,
  `order_crypto_api_limit`, `order_crypto_api_stop_loss` and `order_crypto_api_stop_limit`,
  returning `CryptoApiOrder`, market orders by quantity and the others by quantity or dollar
  amount, the stop orders taking `time_in_force` `"gtc"` (good till cancelled, the default),
  `"gfd"`, `"gfw"` or `"gfm"`, in any case; every quantity, amount and price is sent as given
  or refused before the order is sent (the pair is read first, for its increments;
  `CryptoApiPairUnusableError` when they can't be used), and for an order by dollar amount
  Robinhood decides the quantity it buys or sells; the order is sent once, and a failure after
  sending raises a `CryptoApiOrderSentError` carrying the client order id as `client_order_id`.
  The keyword-only `client_order_id` sends an id of your own, so you know it whatever
  interrupts the call, and a blank one is refused before anything is sent; without it a fresh
  UUID4 is sent.
- Official Crypto Trading API order list with filters, open orders, one order and cancels (one
  or all) on both clients (#86): `get_all_crypto_api_orders`, `get_all_open_crypto_api_orders`,
  `get_crypto_api_order_info`, `cancel_crypto_api_order` and `cancel_all_crypto_api_orders`.
  The order list's `created_at_start`, `created_at_end`, `updated_at_start` and
  `updated_at_end` take a string, sent stripped, an aware `datetime`, sent in UTC, or a
  `datetime.date`, sent as midnight UTC; a naive `datetime` raises `TypeError` and a blank
  string `ValueError`, before anything is sent.
  A cancel that raises `RequestFailedError` doesn't stop cancel-all: it tries every open order
  it can name, then raises `CancelAllError`, naming the ids cancelled and the ids that failed.
  A cancel answered 401 (`CryptoApiKeysRefusedError`) is the exception: it stops the run, the
  cancels left aren't sent, and the error carries a note counting the orders cancelled, failed
  and not attempted.
  An open order it can't read, or with no usable id, isn't cancelled, and the others still
  are; `CancelAllError` is then raised even when no cancel failed, its `uncancelled` counting
  such orders: cancel them in the Robinhood app. Any other exception stops the run at once.
  Either way, the orders cancelled stay cancelled: read the open orders to see what is left.
- The package ships type information (`py.typed`), so type checkers read its annotations.
- Documentation pages: a migration guide from robin_stocks 3.4.0, with its rules and every
  renamed and removed function and argument; the public API convention (names, argument order,
  keyword-only options, date and time arguments, return types and errors); the support contract
  (what counts under semantic versioning, supported Python versions, which versions get fixes,
  the deprecation rule); the logging standard; an authentication guide covering login, the
  CAPTCHA token, stored-session and token logins, the session file, renewal, a scheduled
  `refresh_token()`, `keep_alive_age`, logout and why `mfa_code` is gone (#62); and a page
  listing what became of each name the private 3.4.16 build exported, with every 4.0.0 method's
  signature.
- Documentation pages: limitations (no sandbox, every order is real, and what is not yet proven
  against Robinhood); examples on `Client` and `AsyncClient` for holdings, quotes, placing,
  looking up and cancelling a limit order and catching a refused order; error handling, with
  an entry for every exception the library raises; and troubleshooting for login approval,
  session renewal, rate limits, timeouts and logging.
- `SECURITY.md` states a first response to a private report within 7 days, and which versions
  get security fixes.
- `pyproject.toml` pins the build backend and every package it installs to an exact version.
- If you pin a major version: from 4.0.0 on, a minor or patch release doesn't break a public
  signature. CI compares each change with the last release on three things: the names
  `greenrobin_stocks` exports, and whether each is a client, a model, an exception or another
  kind; the methods of `Client` and `AsyncClient`; and the constructors of the exported
  exceptions and other exported classes that aren't models. Outside a new major it blocks a
  change that removes or renames one of those names, methods or parameters, changes a name's
  kind, adds a parameter without a default, moves or changes a positional parameter, or
  removes or changes a default. It doesn't check model fields or other class attributes, the
  other methods of exported classes, parameter and return types, or behaviour changes that
  leave every signature as it was, a method turning `async` included.

### Changed

- Breaking: the API is methods of `Client` and `AsyncClient`. Replace
  `import robin_stocks.robinhood as rh` with `import greenrobin_stocks` and
  `rh = greenrobin_stocks.Client()`, then call the same names on `rh`, with the renames and
  removals below; on an `AsyncClient`, await each call. The
  [migration guide](https://jartan-llc.github.io/greenrobin-stocks/migrating.html) gives each
  change as code to find and code to write. A name 3.4.16 exported, used on the package
  (`greenrobin_stocks.login`, `from greenrobin_stocks import get_quotes`), raises an
  `ImportError`, also a `GreenrobinStocksError`, that names `Client` and the migration guide;
  any other missing name, such as `set_output`, raises an `AttributeError`.
- Breaking: Python 3.11 or later is required.
- Breaking: requests go through httpx2. The package installs `httpx2` with its `ws` extra,
  `httpcore2` and `wsproto`, which httpx2 and that extra require anyway, and `PyNaCl`, which signs
  requests to the official Crypto Trading API; `requests`, `pyotp`, `python-dotenv` and
  `cryptography` are no longer installed with it, so install them yourself if your code uses them.
  4.0.0 no longer trusts certifi's certificate bundle or reads `REQUESTS_CA_BUNDLE`: the httpx2
  client a `Client` or `AsyncClient` builds trusts the certificates in `SSL_CERT_FILE` or
  `SSL_CERT_DIR` when either is set, and otherwise the system's certificate store. Set
  `SSL_CERT_FILE` where you set `REQUESTS_CA_BUNDLE`, or pass an `http_client` built with `verify=`
  set to an `ssl.SSLContext`.
- Breaking: results are models with attribute access instead of dictionaries: read
  `quote.ask_price`, not `quote["ask_price"]`. Each model keeps the payload as received in
  `.raw`, fields the model doesn't declare included. A field that is absent, null or `""`
  reads `None`. Every number is an exact `Decimal` and every count an `int`, never a string or
  a float; dates, timestamps and booleans read as `datetime.date`, aware `datetime.datetime`
  and `bool`. A value the library can't read raises `UnreadableFieldError` naming the model
  and the field, never the value. Totals the library computes, such as `get_total_dividends`,
  are exact `Decimal`s too. A call that keeps some of the records it reads builds only those,
  so a record it leaves out that holds such a value doesn't stop it: the open-order reads and
  the cancel-alls, the crypto pair lookups, the choice of the default account, a transfer's
  account check, one account's dividends, `get_market_today_hours` and
  `get_market_next_open_hours`, documents read by account or type, a watchlist found by name,
  the CSV exports and an index's option chain. The field such a call picks by is still read on
  every record. A read that returns a whole list, such as `get_all_stock_orders`,
  `get_all_accounts` or `get_crypto_currency_pairs`, raises on any record it can't read.
- Breaking: every failure raises instead of returning `None`, `[None]`, a partial list or
  Robinhood's rejection body (#6, #65). Catch `RequestFailedError` when the request failed or
  its answer as a whole was unusable: `RequestRefusedError` for a status outside 200 to 299,
  with Robinhood's `status` and `body`; `UnexpectedResponseError` for a 2xx answer the call
  can't use, such as one that isn't JSON or is a page without its `results` list;
  `RequestTimeoutError` for a timeout; `ConnectionFailedError` for any other transport failure.
  A read over several pages returns every page or raises. A stock, option or crypto order whose
  POST went through but whose reply can't be read raises `UnexpectedResponseError`, whose
  message says the order may have been placed. Once a stock, option or crypto order's POST was
  sent, every failure of it except a 4xx refusal (a timeout, a dropped connection and a 5xx
  included) carries an exception note (`__notes__`, printed with the traceback) saying the
  order may have been placed and to read the open orders and the recent order history before
  placing it again; a POST never sent carries none. After any of these from an order method,
  except a `RequestRefusedError` whose `status` is below 500 (a refusal), read the open orders
  and the recent order history (`get_all_stock_orders`, `get_all_option_orders`,
  `get_all_crypto_orders`) before placing the order again: an order that filled meanwhile is no
  longer open.
  A crypto order-placement method's `None` is not a failure: the order is placed (see crypto
  orders below). Otherwise, `IncompleteResponseError` (a record lacks a field the call needs) and
  `UnreadableFieldError` (a field holds a value the library can't read, or an answer that should
  be one record isn't a JSON object) mean Robinhood's data changed shape: retrying won't help,
  so report it. Neither is a `RequestFailedError`. Catch `GreenrobinStocksError` for every
  error the library defines.
- Breaking: a call that looks up what you name raises when nothing matches:
  `UnknownSymbolError` for a symbol, `OptionNotFoundError` or `AmbiguousOptionError` for an
  option, `NoTradableChainError` for a symbol without an option chain,
  `UnknownCryptoPairError`, `UnknownMarketError`, `UnknownWatchlistError` or
  `AmbiguousWatchlistError`. A read for several symbols keeps going: each symbol Robinhood
  doesn't know is an `UnknownSymbol` entry in its place, in the order asked, instead of being
  dropped. A search that filters, such as the `find_options_*` methods, returns `[]` when
  nothing matches.
- Breaking: arguments are checked before anything is sent. A number sent to Robinhood (a price,
  quantity, amount, strike or trail) takes a `Decimal`, a `str` or an `int`; a `float` or a
  `bool` raises `TypeError` saying how to pass it, and zero or a negative number raises
  `ValueError` (#44). A price or quantity off the increment Robinhood accepts is refused, never
  rounded. A malformed symbol, id, date, account number or choice raises `TypeError` or
  `ValueError` naming the argument. A crypto order id or pair id that is empty or holds anything
  but ASCII letters, digits and `-` is malformed. `get_instrument_by_url`, `get_name_by_url` and
  `get_symbol_by_url` take only an https instrument URL on a Robinhood host, and
  `download_document` only an https URL on `robinhood.com` or a subdomain, so the session's
  token never reaches another host.
- Breaking: a date argument is a calendar day or a point in time. A calendar day, the `date` of
  `get_market_hours` and `get_market_next_open_hours_after_date` and every option
  `expiration_date`, a spread leg's included, takes a `"YYYY-MM-DD"` string or a
  `datetime.date`; a `datetime.datetime` raises `TypeError`, so pass its `.date()`. The
  `start_date` of `get_all_stock_orders` and `get_all_option_orders` takes a string, sent with
  surrounding spaces removed, an aware `datetime.datetime`, sent in UTC, or a `datetime.date`,
  meaning midnight UTC that day. A naive `datetime` raises `TypeError`: give it a `tzinfo`. An
  empty or blank `start_date` raises `ValueError`: to read the whole history, as
  `start_date=""` did in 3.4.0, leave it out.
- Breaking: an order, transfer, cancel or other POST, PATCH or DELETE is sent once, never again
  after a timeout, a dropped connection or an error status; the one resend is after a 401
  that renewed the session (#45). After a timeout, a dropped connection or a
  `RequestRefusedError` whose `status` is 500 or more, read the bank transfers, or the open
  orders and the recent order history, before placing it again.
- Breaking: `login(username=None, password=None, *, gr_token=None, force_sms=False)` is a
  method of the client and returns `None`; read the state with `get_login_state()`. Its
  `gr_token`, a CAPTCHA token, and `force_sms` are new. It raises on failure, leaving the
  client logged out with no session file written: `RequestRefusedError` when Robinhood refuses
  it, `VerificationTimeoutError` when the verification isn't completed in time, its `step`
  naming the step that ran out, such as `"app approval"` or `"verification code"`, or another
  `RequestFailedError`. The verification is an approval in the Robinhood app, checked every 15
  seconds and no longer once approved, then an SMS code when no approval comes within 120
  seconds; `force_sms=True` asks for the code from the start. A rejected code is asked for
  again while 60 seconds last. A failed check or request ends the login instead of being
  skipped. `logout()` sends nothing, keeps the session file, and raises `LoginRequiredError`
  when the client isn't logged in.
- Breaking: the session file is JSON, `robinhood<session_name>.session.json` in
  `session_path` (`~/.tokens` by default) (#67). An old `robinhood*.pickle` file is
  ignored, so the first login after upgrading is a full one; you can delete the old file.
  `login()` reuses a stored session without approval when Robinhood accepts its token. When
  that check fails other than by a 401, the login raises instead of asking for your password.
  The file records the username of the full login that wrote it, and usernames are compared
  without regard to case or surrounding spaces. `login()` given a username
  raises `SessionUsernameMismatchError` when the file records another username or none, such
  as a file `login_with_tokens` wrote, before sending anything and leaving the file as it is;
  3.4.0 reused the stored session whatever the username. A username typed at `login()`'s
  prompt raises it when the file records another username, before the password is asked. A
  full login raises it too when, by the time it saves, another username's session has been
  saved there: that file is left as it is and the client logged out. Each account needs its
  own session file: give each account's client its own `session_name` or `session_path`.
  A client with `store_session=False` keeps its session in memory and leaves any session file
  as it is, where 3.4.0's `login(store_session=False)` deleted it. With storing on, a session
  file, lock file or directory that can't be read, created or locked makes `login()`,
  `refresh_token()` and a call due for renewal raise `OSError` before Robinhood issues or
  rotates any token; a session that can't be written after Robinhood issued it only logs a
  WARNING naming the file, and the client stays logged in. A save removes the temporary files,
  each holding a session, that saves cut off by a power loss or a killed process left beside
  the session file.
- Breaking: a method that acts on one account and is given no `account_number` acts on the
  account Robinhood marks as the default, wherever it is listed, instead of the first listed
  account, and raises `DefaultAccountError` when none or several are marked (#38). Positions
  and dividends read without an `account_number` cover every account; with one, that account
  only. `build_user_profile` and `build_holdings` measure one account (the given or the
  default) against its own portfolio, cash and dividends.
- Breaking: `build_holdings` returns a dict of `Holding` models keyed by symbol, with
  unrounded `Decimal` values (#89). A delisted stock is kept, with `instrument_state`
  `"inactive"` and no market values, instead of being dropped. `percent_change` and
  `intraday_percent_change` are `None` instead of `0.00` when `average_buy_price`, or
  the average price paid today, is `0`: a position with no shares bought today has no
  `intraday_percent_change`.
- Breaking: `load_account_profile` and `load_portfolio_profile` return one `Account` or
  `Portfolio`; list every account with `get_all_accounts()` where you passed `dataType`.
  `get_total_dividends` counts paid and reinvested dividends only.
  `get_dividends_by_instrument` takes the `Dividend` models `get_dividends` returns and sends
  no request. The investment profile's net-worth and income ranges are text, as sent.
- Breaking: `get_all_open_stock_orders` and `get_all_open_option_orders` read only the orders
  updated in the last 365 days instead of every order the account ever placed (#72). The
  cancel-alls (`cancel_all_stock_orders`, `cancel_all_option_orders` and
  `cancel_all_crypto_orders`) read the whole order history and cancel each open order by its id.
  Given an `account_number`, `cancel_all_stock_orders` and `cancel_all_option_orders` raise
  `UnexpectedResponseError` before any cancel when an open order they read is in another account
  or names no account. A cancel that raises `RequestFailedError` doesn't stop the rest, and an
  open order with no id, an id that can't name an order or a record the library can't read is
  counted, not cancelled: every other open order is tried, then `CancelAllError` names the ids
  cancelled (`cancelled_ids`) and the ids that failed (`failed_ids`), and gives in `uncancelled`
  how many open orders it couldn't cancel; cancel those in the Robinhood app. When no cancel
  failed, `cancel_all_stock_orders`' `CancelAllError` holds those orders' records in `body`.
  Any other exception, such as a session that can't be renewed, stops the run at once. Either
  way, the orders cancelled stay cancelled. A single cancel, such as
  `cancel_stock_order`, returns `None` for an empty answer, else the order Robinhood sends back.
- Breaking: every stock and option order method defaults to `time_in_force="gfd"` (good for the
  day) instead of `"gtc"` (good till cancelled), as `order_buy_fractional_by_quantity`,
  `order_buy_fractional_by_price`, `order_sell_fractional_by_quantity` and
  `order_sell_fractional_by_price` already did. A stock or option order placed without
  `time_in_force` expires at the close: a stop-loss, stop-limit or trailing stop, or a limit
  order, that stayed in place across days in 3.4.0 is gone the next morning. To keep an order
  open until it fills or you cancel it, pass `time_in_force="gtc"` to its method. A stock or
  option market order given `"gtc"` raises `ValueError` before anything is sent (#48). The
  crypto orders through the Robinhood app's API, `order_crypto` and the `order_buy_crypto_` and
  `order_sell_crypto_` methods, keep `"gtc"` as their default, as in 3.4.0, a crypto market
  order included, and take no other value (see crypto orders below). The official Crypto
  Trading API's stop orders take `"gtc"`, the default, `"gfd"`, `"gfw"` or `"gfm"`.
- Breaking: stock orders. `market_hours` is the one argument for the session (#46): pass
  `market_hours="extended_hours"` where you passed `extendedHours=True`; only a limit order
  may run outside regular hours. A fractional quantity is accepted only on a market order in
  regular hours; a quantity takes at most 6 decimal places, and a price at most 4 below $1 and
  2 from $1 up, on the instrument's tick (#80). A by-dollar amount must be at least $1, and
  its quantity is rounded up to 6 places. A market buy, a by-dollar order or a trailing stop
  whose quote lacks the price it is computed from, or gives zero or a negative one, raises
  `IncompleteResponseError` before any order is sent.
- Breaking: `order_buy_trailing_stop` and `order_sell_trailing_stop` require `trail_type`,
  keyword-only, as the new `order_trailing_stop` does: `"percentage"` for a trail of
  `trail_amount` percent of the price, `"amount"` for a trail in dollars. 3.4.0 defaulted it to
  `"percentage"`, so `order_sell_trailing_stop("AAPL", 10, 5)` placed a 5% trail, not a $5
  one. A call without it raises `TypeError` before anything is sent; pass
  `trail_type="percentage"` to keep 3.4.0's trail.
- Breaking: single-leg option orders take the symbol first: `order_buy_option_limit(symbol,
  quantity, position_effect, credit_or_debit, price, *, expiration_date, strike,
  option_type, account_number=None, time_in_force="gfd")`, and the same order for
  `order_sell_option_limit` and, with `limit_price` and `stop_price` in place of `price`, the
  stop-limit methods. `option_type` is required, `"call"` or `"put"`; `"both"` is gone. A buy
  marked credit or a sell marked debit, a fractional or non-positive number of contracts, and a
  price finer than a cent or off the option's tick are refused before anything is sent.
- Breaking: option spreads take `symbol, quantity, direction, price` (`symbol, quantity,
  price` for the credit and debit spreads), with `spread` keyword-only. A leg's keys are
  `expiration_date`, `strike`, `option_type`, `effect`, `action` and `ratio_quantity`, or
  `option_id` in place of the contract; `expirationDate` and `optionType` are refused. An
  `option_id` on an opening leg must name an active option, or `InactiveOptionError` is raised
  and no order is sent. The net price must be a positive whole number of cents.
- Breaking: `order_crypto(symbol, quantity_or_price, side, *, amount_in, limit_price,
  time_in_force)` takes `side` after the amount, so a 3.4.0 positional call fails instead of
  placing another order.
- Breaking: crypto orders. A login with no crypto account raises `NoCryptoAccountError` after
  reading the account, and sends no order (#90). A limit price or quantity off the pair's
  increments raises `ValueError` instead of being rounded (#70). A crypto order-placement method
  returns `None` when Robinhood accepted the order with an empty reply: the order is placed, so
  don't place it again. A market order's price is the ask rounded up (buy) or the bid rounded
  down (sell) to the pair's price increment, and a by-dollar quantity is rounded up to the
  pair's quantity step, on sells too, so a by-dollar sell may ask for a little more than you
  hold. A pair or quote that can't place the order raises `UnusableCryptoDataError` before any
  order is sent, its `reason` saying why, such as `"is too long to write"` for a pair's price or
  quantity increment with more than 100 digits before or after the decimal point. A
  `time_in_force` other than `"gtc"`, such as `"gfd"` or a blank one, raises `ValueError` before
  any request, where 3.4.0 sent it as given; `"gtc"` is taken in any case, with spaces around it
  trimmed.
  `load_crypto_profile` returns `None` for a login with no crypto account. Crypto symbols match
  without regard to case or surrounding spaces, and crypto volumes are `Decimal`.
- Breaking: deposits and withdrawals take an amount greater than zero with at most two decimal
  places as written (`"10.500"` is refused), and `ach_relationship` must be a linked bank
  account's URL (`https://api.robinhood.com/ach/relationships/<id>/`); a bare id raises
  `ValueError`. They return a `BankTransfer`, or `None` when Robinhood sends no record. Once a
  transfer's request was sent, every failure of it except a 4xx refusal (a timeout, a dropped
  connection and a 5xx included) carries an exception note (`__notes__`, printed with the
  traceback) saying the transfer may have been made and to read the bank transfers before
  trying again. A success reply whose body isn't JSON is one such failure: its
  `UnexpectedResponseError` says the body is not JSON and carries the note. A JSON reply that
  isn't an object, holds a value a field can't read or has no id raises
  `UnexpectedResponseError` with no note; its message says the transfer may have been made.
  `unlink_bank_account` carries the same note and raises the same `UnexpectedResponseError`,
  saying the account may have been unlinked and to read the linked bank accounts.
- Breaking: `get_bank_transfers(direction="received")` takes `direction` by keyword, and any
  value but `None` or `"received"` raises `ValueError` instead of reading the other list.
- Breaking: `get_stock_historicals` returns one `StockHistoricalSeries` per symbol, its bars in
  `.historicals`, instead of one flat list of bars; `[bar for entry in result for bar in
  entry.historicals]` gives the old shape once the `UnknownSymbol` entries are filtered out.
  An interval, span or bounds outside the accepted values raises `ValueError` before any
  request, here and in `get_historical_portfolio`, `get_crypto_historicals` and
  `get_option_historicals`; so do extended or trading bounds without `span="day"` here and in
  `get_historical_portfolio`.
- Breaking: `get_option_market_data` returns a flat list of `OptionQuote`, instead of a list of
  lists, and `get_option_market_data_by_id` one `OptionQuote`. The `find_options_*` methods
  return a `QuotedOption` for each option found, with `.option`, `.quote`, and `.raw`, the
  option record updated with its market data, and an `UnknownSymbol` in the place of a ticker
  Robinhood doesn't know. `.quote` is an `OptionQuote`, or `None` for an option Robinhood has no
  market data for yet, such as one listed ahead of its issue date;
  `find_options_by_specific_profitability` leaves such an option out, and
  `get_option_market_data` and `get_option_market_data_by_id` raise `OptionNotFoundError` for it.
  `find_options_by_specific_profitability` types its keywords as `ProfitabilityKeywords`, a
  `TypedDict` exported from `greenrobin_stocks`, so a type checker refuses an unknown keyword or
  a value of the wrong type; at run time it raises `ValueError` for an unknown `type_profit`
  and `TypeError` for an unknown keyword.
- Breaking: `find_stock_orders` refuses a keyword that isn't a field of `StockOrder` with
  `ValueError` before sending, compares number fields as numbers, and resolves `symbol` with
  one instrument request.
- Breaking: `get_all_watchlists()` returns a list of `Watchlist` models; drop the
  `["results"]`. `get_watchlist_by_name(name)` requires `name` and returns `WatchlistItem`
  models. `post_symbols_to_watchlist` and `delete_symbols_from_watchlist` resolve the list and
  every symbol before sending: an unknown symbol raises `UnknownSymbolsError` naming each one,
  and nothing is sent. They send one request per symbol; a failed one raises, the edits
  before it stay, and the symbols after it aren't sent.
- Breaking: `download_document` and `download_all_documents` save `<name>.pdf` inside
  `dirpath`, with or without a trailing separator, and return the saved files' absolute
  `pathlib.Path`s. A failed list read or download raises; files saved before it stay.
- Breaking: the CSV exports return the absolute path of the file they wrote. They write a given
  `file_name` under `dir_path`, its last suffix replaced by `.csv` (#22); with none, the
  file is `<kind>_orders_<Mon-DD-YYYY>.csv` there, its month in English whatever the locale.
  `dir_path`, and any folder in `file_name`, must exist: an export raises `FileNotFoundError`
  naming the folder before any request when it doesn't. A failed read raises with no file
  written. A field Robinhood left out or sent as null writes an empty cell.
- Breaking: a download's `name` or an export's `file_name` with a root, a drive or a `..` part,
  or a download's `name` ending in a separator, raises `ValueError` before anything is sent, so
  the file never lands outside the directory; 3.4.0 wrote an export to an absolute `file_name`
  as given. An empty `dir_path`, `dirpath` or `name` raises `ValueError` too: pass `"."` where
  an export's `dir_path` was `""` (3.4.0 wrote to the current directory), and leave out a
  download's `dirpath` or `name` where it was `""` (3.4.0 then saved in `robin_documents` and
  named the file from the URL, as 4.0.0 does for `None`).
- Breaking: `get_ratings`, `get_events`, `get_splits`, `get_earnings` and `get_news` raise
  `UnknownSymbolError` for an unknown symbol instead of returning `""`, `None` or an empty
  list. News, splits, events, margin calls, the markets list and the S&P 500 movers read every
  page instead of the first. `get_latest_price` returns `list[Decimal | UnknownSymbol |
  NoPrice]`: a symbol whose quote lacks the price read gets `NoPrice(symbol, field)` in its
  place, where 3.4.0 returned `None` there, and a `price_type` other than `"ask_price"`,
  `"bid_price"` or `None` raises `ValueError`.
- Breaking: messages go to the `greenrobin_stocks` logger (Python's `logging`), or a child
  named after its module, instead of being printed, and the library attaches no handler, sets
  no level and configures no root logger. Unconfigured, Python writes WARNING and above, such
  as the app-approval prompt during `login`, to standard error; to see the rest, attach a
  handler: `logging.basicConfig(level=logging.INFO)`. Each request
  logs one DEBUG record, and each retry and the resend after a 401 one INFO record. The
  `find_options_*` methods draw no spinner on the terminal.
- Breaking: functions renamed, with no alias:
  - `withdrawl_funds_to_bank_account` to `withdraw_funds_to_bank_account`.
- Breaking: parameters renamed to snake_case, and a parameter named `id` says which id it
  takes. If you pass these by name, use the new names:
  - `cancel_crypto_order`, `cancel_option_order`, `cancel_stock_order` and
    `get_stock_order_info`: `orderID` to `order_id`.
  - `delete_symbols_from_watchlist`, `get_fundamentals`, `get_instruments_by_symbols`,
    `get_quotes`, `get_stock_historicals` and `post_symbols_to_watchlist`: `inputSymbols` to
    `input_symbols`.
  - `find_options_by_expiration`: `inputSymbols` to `input_symbols`, `expirationDate` to
    `expiration_date`, `optionType` to `option_type`.
  - `find_options_by_expiration_and_strike` and `get_option_market_data`: `inputSymbols` to
    `input_symbols`, `expirationDate` to `expiration_date`, `strikePrice` to `strike_price`,
    `optionType` to `option_type`.
  - `find_options_by_specific_profitability`: `inputSymbols` to `input_symbols`,
    `expirationDate` to `expiration_date`, `strikePrice` to `strike_price`, `optionType` to
    `option_type`, `typeProfit` to `type_profit`, `profitFloor` to `profit_floor`,
    `profitCeiling` to `profit_ceiling`.
  - `find_options_by_strike`: `inputSymbols` to `input_symbols`, `strikePrice` to
    `strike_price`, `optionType` to `option_type`.
  - `find_tradable_options`, `get_option_historicals` and `get_option_instrument_data`:
    `expirationDate` to `expiration_date`, `strikePrice` to `strike_price`, `optionType` to
    `option_type`.
  - `get_bank_account_info` and `unlink_bank_account`: `id` to `bank_id`.
  - `get_crypto_quote_from_id`: `id` to `crypto_id`.
  - `get_latest_price`: `inputSymbols` to `input_symbols`, `priceType` to `price_type`,
    `includeExtendedHours` to `include_extended_hours`.
  - `get_option_instrument_data_by_id` and `get_option_market_data_by_id`: `id` to `option_id`.
  - `login`: `expiresIn`, `scope`, `store_session`, `pickle_path` and `pickle_name` are
    settings of the client now: `Client(expires_in=..., scope=..., store_session=...,
    session_path=..., session_name=...)`, the same on `AsyncClient`.
  - `order`, `order_buy_stop_limit` and `order_sell_stop_limit`: `limitPrice` to `limit_price`,
    `stopPrice` to `stop_price`, `timeInForce` to `time_in_force`.
  - `order_buy_crypto_by_price`, `order_buy_fractional_by_price`, `order_sell_crypto_by_price`
    and `order_sell_fractional_by_price`: `amountInDollars` to `amount_in_dollars`,
    `timeInForce` to `time_in_force`.
  - `order_buy_crypto_by_quantity`, `order_buy_fractional_by_quantity`, `order_buy_market`,
    `order_option_credit_spread`, `order_option_debit_spread`, `order_option_spread`,
    `order_sell_crypto_by_quantity`, `order_sell_fractional_by_quantity` and
    `order_sell_market`: `timeInForce` to `time_in_force`.
  - `order_buy_crypto_limit`, `order_buy_limit`, `order_sell_crypto_limit` and
    `order_sell_limit`: `limitPrice` to `limit_price`, `timeInForce` to `time_in_force`.
  - `order_buy_crypto_limit_by_price` and `order_sell_crypto_limit_by_price`: `amountInDollars`
    to `amount_in_dollars`, `limitPrice` to `limit_price`, `timeInForce` to `time_in_force`.
  - `order_buy_option_limit` and `order_sell_option_limit`: `positionEffect` to
    `position_effect`, `creditOrDebit` to `credit_or_debit`, `expirationDate` to
    `expiration_date`, `optionType` to `option_type`, `timeInForce` to `time_in_force`.
  - `order_buy_option_stop_limit` and `order_sell_option_stop_limit`: `positionEffect` to
    `position_effect`, `creditOrDebit` to `credit_or_debit`, `limitPrice` to `limit_price`,
    `stopPrice` to `stop_price`, `expirationDate` to `expiration_date`, `optionType` to
    `option_type`, `timeInForce` to `time_in_force`.
  - `order_buy_stop_loss` and `order_sell_stop_loss`: `stopPrice` to `stop_price`,
    `timeInForce` to `time_in_force`.
  - `order_buy_trailing_stop` and `order_sell_trailing_stop`: `trailAmount` to `trail_amount`,
    `trailType` to `trail_type`, `timeInForce` to `time_in_force`.
  - `order_crypto`: `quantityOrPrice` to `quantity_or_price`, `amountIn` to `amount_in`,
    `limitPrice` to `limit_price`, `timeInForce` to `time_in_force`.
- Breaking: every parameter with a default, and some without, is keyword-only: a positional
  call raises `TypeError`. Pass these by name (the new names above):
  - `build_holdings`: `with_dividends`.
  - `build_user_profile`, `cancel_all_option_orders`, `cancel_all_stock_orders`,
    `get_aggregate_open_positions`, `get_aggregate_positions`, `get_all_open_option_orders`,
    `get_all_open_stock_orders`, `get_all_option_positions`, `get_open_option_positions`,
    `get_open_stock_positions`, `load_account_profile` and `load_portfolio_profile`:
    `account_number`.
  - `delete_symbols_from_watchlist` and `post_symbols_to_watchlist`: `name`.
  - `download_all_documents`: `doctype` and `dirpath`.
  - `download_document`: `name` and `dirpath`.
  - `export_completed_crypto_orders` and `export_completed_option_orders`: `file_name`.
  - `export_completed_stock_orders`: `file_name` and `account_number`.
  - `find_options_by_expiration`, `find_options_by_expiration_and_strike` and
    `find_options_by_strike`: `option_type`.
  - `find_options_by_specific_profitability`: `expiration_date`, `strike_price`, `option_type`,
    `type_profit`, `profit_floor` and `profit_ceiling`.
  - `find_tradable_options`: `expiration_date`, `strike_price` and `option_type`.
  - `get_all_option_orders` and `get_all_stock_orders`: `account_number` and `start_date`.
  - `get_bank_transfers`: `direction`.
  - `get_crypto_historicals`, `get_historical_portfolio`, `get_option_historicals` and
    `get_stock_historicals`: `interval`, `span` and `bounds`.
  - `get_latest_price`: `price_type` and `include_extended_hours`.
  - `get_margin_calls`: `symbol`.
  - `order`: `limit_price`, `stop_price`, `account_number`, `time_in_force` and `market_hours`.
  - `order_buy_crypto_by_price`, `order_buy_crypto_by_quantity`, `order_buy_crypto_limit`,
    `order_buy_crypto_limit_by_price`, `order_sell_crypto_by_price`,
    `order_sell_crypto_by_quantity`, `order_sell_crypto_limit` and
    `order_sell_crypto_limit_by_price`: `time_in_force`.
  - `order_buy_fractional_by_price` and `order_sell_fractional_by_quantity`: `account_number`,
    `time_in_force` and `market_hours`.
  - `order_buy_fractional_by_quantity`, `order_buy_limit`, `order_buy_market`,
    `order_buy_stop_limit`, `order_buy_stop_loss`, `order_sell_fractional_by_price`,
    `order_sell_limit`, `order_sell_market`, `order_sell_stop_limit` and
    `order_sell_stop_loss`: `account_number` and `time_in_force`.
  - `order_buy_option_limit`, `order_buy_option_stop_limit`, `order_sell_option_limit` and
    `order_sell_option_stop_limit`: `expiration_date`, `strike`, `option_type`,
    `account_number` and `time_in_force`.
  - `order_buy_trailing_stop` and `order_sell_trailing_stop`: `trail_type` and `time_in_force`.
  - `order_crypto`: `amount_in`, `limit_price` and `time_in_force`.
  - `order_option_credit_spread` and `order_option_debit_spread`: `spread`, `time_in_force` and
    `account_number`.
  - `order_option_spread`: `spread`, `account_number` and `time_in_force`.
- Nothing is cached between calls: instrument, quote and crypto pair lookups ask Robinhood each
  time, after a failure too.
- Every request carries the User-Agent `greenrobin-stocks/<version>`, and a Content-Type only
  when it has a body, the type of that body (#52, #58).
- `download_all_documents` raises `UnexpectedResponseError` before any download when a
  document's `download_url` is not an https URL on `robinhood.com` or a subdomain, so the
  session's token reaches no other host.
- Batched reads split at the limits Robinhood accepts, so their requests grow by one per
  batch: 17 options per option market data request (#71), 75 ids per instruments request, 100
  symbols per fundamentals request, 500 per quotes request and 75 per historicals request.
- `find_tradable_options` returns only the options of the expiration date, strike and type you
  give, and drops any other option Robinhood's answer holds, as the `find_options_*` methods do.
- `get_latest_price` returns the last non-regular-hours trade only when it is later than the
  last trade or there is no last trade; otherwise the extended-hours trade when there is one,
  else the last trade. With `include_extended_hours=False`, it returns the last trade (#74).
- The package is marked `Development Status :: 4 - Beta`, because 4.0.0 is a rewrite that has
  not yet been hardened by time in use.
- The package metadata lists its author, Jonathan Carter, and its maintainer, Jartan LLC (#57).
- The package description says it is an unofficial client of Robinhood's private API (#53)
  and of its official Crypto Trading API (#86).

### Removed

- Breaking: functions removed, with what to use instead:
  - `filter_data`: read the attribute of the model a method returns, since `info=` is gone too.
  - `request_delete`, `request_get` and `request_post`: call the client method for what you
    deleted, read or sent; a failed request raises with Robinhood's status and body.
  - `request_document`: use `download_document`, which saves the document and returns its path.
  - `update_session`: each client holds its own session; pass your own `httpx2.Client` as
    `http_client=` for your own headers, proxies and hooks.
  - `get_all_stocks_from_market_tag`, `get_top_100` and `get_top_movers`: Robinhood's
    midlands/tags endpoint answers 404, and nothing replaces them (#61).
  - `get_currency_pairs`: use `get_crypto_currency_pairs`, which reads the same pairs.
  - `get_latest_notification`: its endpoint answers 404, and nothing replaces it.
    `get_notifications` lists the devices registered for push notifications.
  - `get_market_options`: it read the account's option orders; `get_all_option_orders` reads
    the same orders as `OptionOrder` models (#24).
  - `get_output` and `set_output`: attach a `logging` handler to the `greenrobin_stocks`
    logger instead.
  - `get_wire_transfers`: its endpoint answers 404, and nothing replaces it.
  - `load_phoenix_account`: its host, phoenix.robinhood.com, no longer answers;
    `load_account_profile` and `load_portfolio_profile` give buying power, cash and equity
    (#51).
- Breaking: the `robin_stocks.robinhood` submodules (`account`, `authentication`, `crypto`,
  `export`, `globals`, `helper`, `markets`, `options`, `orders`, `profiles`, `stocks` and
  `urls`). The package has no public submodule, and importing it builds no HTTP client. The
  helpers only a submodule held are private, among them `id_for_stock`, `id_for_chain`,
  `id_for_option`, `id_for_group`, `round_price`, `login_required` and
  `generate_device_token`: read `.id` from the instrument, chain or option a lookup returns.
  `refresh_token`, `order_trailing_stop`, `get_crypto_id` and `get_unified_transfers` are
  client methods (see Added).
- Breaking: the TD Ameritrade (`robin_stocks.tda`) and Gemini (`robin_stocks.gemini`) modules.
- Breaking: parameters removed:
  - `cardType` of `get_card_transactions` and `priceType` of
    `order_sell_fractional_by_quantity`: neither had any effect.
  - `dataType` of `load_account_profile`: list the accounts with `get_all_accounts()`.
  - `extendedHours` of `order`, `order_buy_fractional_by_price`,
    `order_buy_fractional_by_quantity`, `order_buy_limit`, `order_buy_market`,
    `order_buy_stop_limit`, `order_buy_stop_loss`, `order_buy_trailing_stop`,
    `order_sell_fractional_by_price`, `order_sell_fractional_by_quantity`, `order_sell_limit`,
    `order_sell_market`, `order_sell_stop_limit`, `order_sell_stop_loss` and
    `order_sell_trailing_stop`: on a limit order (`order_buy_limit`, `order_sell_limit`, or
    `order` given `limit_price` without `stop_price`), pass `market_hours="extended_hours"`.
    Every other stock order takes only `"regular_hours"` and raises `ValueError` for another
    session before anything is sent.
  - `info` of `deposit_funds_to_robinhood_account`, `find_options_by_expiration`,
    `find_options_by_expiration_and_strike`, `find_options_by_specific_profitability`,
    `find_options_by_strike`, `find_tradable_options`, `get_aggregate_open_positions`,
    `get_aggregate_positions`, `get_all_crypto_orders`, `get_all_open_crypto_orders`,
    `get_all_open_option_orders`, `get_all_open_stock_orders`, `get_all_option_orders`,
    `get_all_option_positions`, `get_all_positions`, `get_all_stock_orders`,
    `get_all_watchlists`, `get_bank_account_info`, `get_bank_transfers`,
    `get_card_transactions`, `get_chains`, `get_crypto_currency_pairs`,
    `get_crypto_historicals`, `get_crypto_info`, `get_crypto_positions`, `get_crypto_quote`,
    `get_crypto_quote_from_id`, `get_day_trades`, `get_dividends`, `get_documents`,
    `get_earnings`, `get_events`, `get_fundamentals`, `get_historical_portfolio`,
    `get_instrument_by_url`, `get_instruments_by_symbols`, `get_interest_payments`,
    `get_linked_bank_accounts`, `get_margin_interest`, `get_market_hours`,
    `get_market_next_open_hours`, `get_market_next_open_hours_after_date`,
    `get_market_today_hours`, `get_markets`, `get_news`, `get_notifications`,
    `get_open_option_positions`, `get_open_stock_positions`, `get_option_historicals`,
    `get_option_instrument_data`, `get_option_instrument_data_by_id`,
    `get_option_market_data`, `get_option_market_data_by_id`, `get_pricebook_by_id`,
    `get_pricebook_by_symbol`, `get_quotes`, `get_ratings`, `get_referrals`, `get_splits`,
    `get_stock_historicals`, `get_stock_loan_payments`, `get_stock_quote_by_id`,
    `get_stock_quote_by_symbol`, `get_subscription_fees`, `get_top_movers_sp500`,
    `get_watchlist_by_name`, `load_account_profile`, `load_basic_profile`,
    `load_crypto_profile`, `load_investment_profile`, `load_portfolio_profile`,
    `load_security_profile`, `load_user_profile` and `withdrawl_funds_to_bank_account`: read
    the field as an attribute of the model returned, such as
    `rh.get_stock_quote_by_symbol("AAPL").ask_price`, or from its `.raw`.
  - `jsonify` of every order method (`order`, the `order_buy_*` and `order_sell_*` methods,
    `order_crypto` and the three spread methods): a refused order raises
    `RequestRefusedError` with Robinhood's status and body.
  - `mfa_code` of `login`: Robinhood no longer offers TOTP login; passing it raises
    `TypeError` and sends nothing.

### Fixed

Where a fix below also has a Breaking entry under Changed, the entry here says what went wrong
in 3.4.0, and the Breaking entry says what to change.

- Log records and exception messages hold no token, password, `Authorization` header, MFA
  secret, device token or request or response body, and an account number in a logged URL
  reads `{id}`. 3.4.0 printed account numbers, session headers and response bodies (#9)
- `order_option_credit_spread` and `order_option_debit_spread` use the `time_in_force` and
  `account_number` you pass. Before, they looked up account `gtc` and sent no time in force
  (#13)
- `login` raises `RequestRefusedError` with Robinhood's status and body when Robinhood refuses
  the login with a reply that isn't JSON. Before, it raised `UnboundLocalError` (#16)
- `download_document` and `download_all_documents` save `<name>.pdf` inside `dirpath`. Before,
  a statement was saved as `<name> .pdf`, and a `dirpath` without a trailing separator became
  part of the file name (#17, #92)
- `get_card_transactions` sends no query string. Before, it sent Python's built-in `type` as
  the `type` parameter (#18)
- `get_margin_calls(symbol=...)` sends the symbol's instrument id. Before, it raised
  `ValueError` (#20)
- `get_historical_portfolio()` works with its defaults (`interval="hour"`, `span="week"`,
  `bounds="regular"`), on the `portfolios/historicals/` endpoint. Before, its default interval
  always failed (#21, #50)
- The CSV exports write a given `file_name` under `dir_path`. Before, the name was resolved
  against the working directory (#22)
- `get_all_watchlists` and `get_watchlist_by_name` read the lists and their items, and a name
  no list has, or two lists share, raises before anything is sent. Before, they passed
  `request_get` a data type it doesn't know, a mistyped name read no list's items, and the
  watchlist edits sent requests keyed by an empty id (#23)
- `get_option_market_data` returns `OptionQuote` models, so each field is an attribute. Before,
  it ignored `info` (#27)
- `order_sell_option_stop_limit` checks that the client is logged in, as the other option
  order methods do (#28)
- Invalid prices, quantities, contracts and options are refused before anything is sent. An
  option order whose option isn't found raises `OptionNotFoundError`; before, it was sent for
  the URL that lists every option instrument (#44)
- Every request has a timeout, and an order POST is never resent after a timeout. Before, GET
  and DELETE had no timeout and `order_crypto` resent its POST after a timeout (#45)
- An order with `market_hours="extended_hours"` sends a matching extended-hours flag. Before,
  `extendedHours=True` orders were rejected for a `market_hours` mismatch (#46)
- Stop-loss and stop-limit buys are sent without the market-buy price collar. Before, every buy
  in regular hours, stop orders included, was sent as a limit order with a 5% collar (#47)
- `order_sell_market` defaults to `"gfd"`. Before, it defaulted to `"gtc"`, which Robinhood
  rejects (#48)
- A page without a `results` list raises `UnexpectedResponseError`. Before, a page without
  `next` or `results` raised `KeyError` (#49)
- A form-encoded POST is labelled as a form. Before, it could go out labelled
  `application/json` (#52)
- The session file is readable only by you (mode 0600) after every write, whatever its mode
  before, in a directory the library creates 0700. Before, an existing file kept its mode and
  the directory was created 0755 (#67)
- A crypto limit price or quantity off the pair's increments is refused before the order is
  sent. Before, crypto orders ignored those increments and rounded the caller's price (#70)
- Stock prices below $1 are checked against the increments Robinhood accepts, at most 4
  decimal places. Before, a limit or stop price below $1 was rounded to the nearest 4 decimal
  places without notice, so a buy could go out above the price you gave, and one at or below
  $0.01 was sent with up to 6 decimal places (#80)
- `build_holdings` sends a bounded number of requests, none of them per position. Before, it
  sent about 140 requests, and some answered 400 (#89)
- A crypto order from a login without a crypto account raises `NoCryptoAccountError`. Before,
  it was sent with `account_id: null` (#90)
- The app-approval wait stops checking as soon as the approval succeeds. Before, it kept
  polling (#91)
- `order_buy_trailing_stop` and `order_sell_trailing_stop` set the stop price from the last
  regular-hours trade. Before, they used the extended-hours price whenever there was one
  (#29)

[Unreleased]: https://github.com/Jartan-LLC/greenrobin-stocks/commits/main
