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

First release on PyPI, forked from robin_stocks 3.4.0; versions 3.4.1-3.4.16 were private
builds. The entries below are the changes from robin_stocks 3.4.0. The breaking ones, under
Changed and Removed, start with "Breaking:". To port code, follow the [migration guide]: it says
what to change for each breaking change, mostly as code to find and code to write, and lists
every renamed and removed function and argument.

If you installed one of the private builds: builds made before the package moved to
`greenrobin_stocks` installed a top-level `robin_stocks` package, the same files as the public
`robin-stocks`, overwriting them when both were installed. Installing 4.0.0 with pip removes
those files. If the same environment also has the public `robin-stocks`, reinstall it after
upgrading, for example `pip install --force-reinstall --no-deps robin-stocks==3.4.0`.

### Added

- `greenrobin_stocks.Client` and `greenrobin_stocks.AsyncClient`. Each client holds its own
  session, login and settings. `AsyncClient` has the same methods, arguments and results as
  `Client`, as coroutines that don't block the event loop. One `Client` may be used from
  several threads; one `AsyncClient` from one event loop. Close a client with `close()`, or use
  it in a `with` (or `async with`) block.
- Client settings, on both clients' constructors:
  - `http_client=`: your own `httpx2.Client` or `httpx2.AsyncClient`, for proxies, hooks and
    custom transports. The client never reconfigures it and leaves it open when it closes.
  - `timeout=`: bounds each wait of a request (connect, write, read, pool), 30 seconds by
    default.
  - `max_retries=`: see the retries below.
  - `session_path`, `session_name`, `store_session`, `expires_in`, `scope` and
    `keep_alive_age`: see the session file and renewal below.
- Session renewal (#64, #81). A client renews its session before a request when the token is
  within 60 seconds of expiry, and once after a 401, then resends the request once. A session
  older than `keep_alive_age` (24 hours by default; `None` turns it off) is renewed at its next
  call. `login()` refreshes a stored session Robinhood refuses before asking for a full login.
  Any number of processes, threads and clients can share one session file. Renewal never logs
  in with a password: when the session can't be renewed, the call raises
  `FullLoginRequiredError`, and you call `login()` again. A client logged in with a username
  raises `SessionUsernameMismatchError` instead of picking up a session saved for another
  username, or for none. When Robinhood answers a renewal 429 or 503, renewals of that session
  wait as `Retry-After` asks, at least 60 seconds and at most 900 (15 minutes), and a call that
  needs one meanwhile raises `RetryLaterError`. The [authentication guide] gives the full rules.
- `refresh_token()` on both clients renews the session once for every sharer of its file, for
  a scheduled job that keeps a stored session alive.
- `login_with_tokens(*, access_token=None, refresh_token=None, device_token=None,
  token_type="Bearer")` logs a client in from tokens you hold, sending nothing, and stores them
  in the session file when storing is on.
- `get_login_state()` on both clients returns a `LoginState` with `logged_in`, `kind` (a
  `LoginKind`) and `session_file`.
- A GET that Robinhood answers 429 or 503 is retried, waiting as `Retry-After` asks, else after
  1, 2 and 4 seconds, then 4 seconds before each later retry: at most `max_retries` retries (3
  by default; `0` turns retrying off) within 30 seconds of waiting (#71). Past that the call
  raises `RetryLaterError`, with `retry_after` in seconds when Robinhood gave one.
- `GreenrobinStocksError`, the base of every exception the library defines, and the exceptions
  below it, each with an entry in [Error handling]. Among those exported from
  `greenrobin_stocks`: `RequestFailedError` and its kinds
  `RequestRefusedError` (with `RetryLaterError` below it), `UnexpectedResponseError`,
  `RequestTimeoutError` and `ConnectionFailedError`, and `CancelAllError`, each carrying
  `method`, a redacted `url`, `status` and `body`; `UnreadableFieldError`;
  `LoginRequiredError`, `FullLoginRequiredError`, `VerificationTimeoutError` and
  `SessionUsernameMismatchError`;
  `UnknownSymbolError`, `UnknownSymbolsError` and `IncompleteResponseError`;
  `UnknownMarketError`; `DefaultAccountError` and `MultipleProductAccountsError`;
  `NoTradableChainError`, `OptionNotFoundError`, `AmbiguousOptionError` and `InactiveOptionError`;
  `NoCryptoAccountError`, `UnknownCryptoPairError` and `UnusableCryptoDataError`;
  `UnknownWatchlistError`, `AmbiguousWatchlistError` and `WatchlistKindError`;
  `UnknownContractError` and `NoContractAccountError`.
- Methods with no 3.4.0 export, on both clients:
  - `build_all_holdings(*, with_dividends=False)`: the holdings of every listed account, each
    holding naming its account (#89).
  - `create_watchlist(name)`, `rename_watchlist(name, new_name)` and `delete_watchlist(name)`.
  - `get_all_accounts()`: every account Robinhood lists, several individual accounts and IRAs
    included (#38).
  - `get_crypto_id(symbol)` and `get_crypto_info_by_id(crypto_id)`.
  - `get_open_crypto_positions()`: the crypto positions with a quantity (#74).
  - `get_option_watchlist_by_name(name)`: an options watchlist's items, as `OptionWatchlistItem`
    models whose prices are `OptionWatchlistPrice` models. Given a list of another kind, it
    raises `WatchlistKindError`.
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
  - `transfer_funds_between_accounts(amount, *, from_account_number, to_account_number)`: moves
    cash from one of the login's individual brokerage accounts to another and returns an
    `InternalTransfer`, Robinhood's reply with the transfer's `transfer_id`. Both accounts are
    required, and only individual brokerage accounts are accepted. A $1 transfer was confirmed
    live on 2026-12-08: sent, read back, its state `completed`. Robinhood's answers to a failed
    transfer are not yet recorded ([limitations]).
- `account_number` on `build_holdings`, `deposit_funds_to_robinhood_account`,
  `download_all_documents`, `export_completed_option_orders`, `find_stock_orders`,
  `get_all_positions`, `get_day_trades`, `get_dividends`, `get_documents`, `get_events`,
  `get_historical_portfolio`, `get_total_dividends`, `order_buy_trailing_stop`,
  `order_sell_trailing_stop` and `withdraw_funds_to_bank_account`. Given none, each reads or acts
  on the default account, as the Breaking entries under Changed say. The two bank transfers accept
  only the default account's number.
- `Account.is_ira`: `True` for a Traditional or Roth IRA, `False` for any other account,
  `None` when Robinhood sends no type (#82).
- The option methods (`get_chains`, `find_tradable_options`, `get_option_instrument_data`,
  `get_option_market_data` and the option order methods) accept the index options SPX, NDX,
  VIX, RUT and XSP (#83).
- Crypto historicals take `interval="minute"` (#74).
- Futures and event contracts on both clients (#84). Built from public evidence. The futures
  contract, quote, account, position and order reads passed a live run on 2026-12-08; the rest,
  the event-contract methods and `cancel_futures_order` included, is not yet confirmed against
  Robinhood ([limitations]).
  - Contracts and quotes: `get_futures_contract(symbol)`,
    `get_futures_contract_by_id(contract_id)`, `get_futures_contracts(*, contract_ids=None,
    product_ids=None)`, `get_futures_quote(symbol)`, `get_futures_quote_by_id(contract_id)`,
    `get_futures_quotes_by_id(contract_ids)`, `get_event_contract_quote_by_id(contract_id)` and
    `get_event_contract_quotes_by_id(contract_ids)`, with prices as `Decimal`.
    `get_futures_contracts` takes exactly one of its two filters.
  - Futures account: `load_futures_profile()`, `get_all_futures_positions()`,
    `get_all_futures_orders()` and `get_futures_pnl()`.
  - Event-contract account: `load_event_contract_profile()`,
    `get_all_event_contract_positions()` and `get_all_event_contract_orders()`.
  - `cancel_futures_order(order_id)` cancels one order of the login's futures account.
  - These account methods and `cancel_futures_order` act on the login's one futures or
    event-contract account, and raise `MultipleProductAccountsError` when Robinhood lists several
    accounts of that product, sending nothing after the account read.
  - Not included: futures order placement, a futures cancel-all and an event-contract cancel.
- Quote streaming on both clients (#85), confirmed against Robinhood: 472 quote updates streamed on 2026-12-01 and 2026-12-08, though a share-class symbol such as `BRK.B` got no update ([limitations]).
  `stream_quotes(input_symbols)` returns a `QuoteStream` on `Client`, or an `AsyncQuoteStream`
  on `AsyncClient`, that gives each update for those stock symbols as a `StockQuoteUpdate`,
  with `Decimal` prices, until `close()` (`aclose()` on `AsyncQuoteStream`) or the end of a
  `with` (`async with`) block. The stream never reconnects: after `QuoteStreamEndedError` (the
  stream ended) or `QuoteStreamTimeoutError` (150 seconds of silence), both `QuoteStreamError`,
  subscribe again.
- `Client` and `AsyncClient` emit a `ResourceWarning` when garbage-collected with a quote stream
  still open, as an unclosed file does: close the client, or the stream, when you are done.
- The official Crypto Trading API on both clients (#86). Its requests are signed with API keys
  and need no app login. The holdings read, the account, pairs, prices and the library's placement
  were checked live against Robinhood. The order list, by-id read and cancel of one order were
  checked live through calls made directly to Robinhood's v2 endpoints, and on 2026-12-08 through
  the library, with its stop-loss orders in each time in force and the order list's `state`
  filter. The rest is built from Robinhood's published request and answer shapes ([limitations]).
  - Keys: `set_crypto_api_keys`, and `save_crypto_api_keys`/`load_crypto_api_keys` with a
    private key file (0600) beside the session file. The [authentication guide] says how to
    get the keys.
  - Account, trading pairs and holdings: `get_crypto_api_account`,
    `get_crypto_api_trading_pairs`, `get_crypto_api_trading_pairs_by_symbols` and
    `get_crypto_api_holdings`. The holdings read goes through the API's v2 endpoint, on the
    account the keys belong to.
  - Prices: `get_crypto_api_best_bid_ask` and `get_crypto_api_estimated_price`.
  - Orders: `order_crypto_api_market`, `order_crypto_api_limit`, `order_crypto_api_stop_loss`
    and `order_crypto_api_stop_limit`. Market orders go by quantity, the others by quantity or
    dollar amount; for a dollar amount, Robinhood decides the quantity. The stop orders take
    `time_in_force` `"gtc"` (the default), `"gfd"`, `"gfw"` or `"gfm"`. An order is sent once.
    A failure after sending raises a `CryptoApiOrderSentError` carrying the `client_order_id`
    the order went with: look for that order before placing it again. Pass your own
    `client_order_id`, a UUID as `str(uuid.uuid4())` writes it, to know it whatever interrupts
    the call; any other string raises `ValueError` before anything is sent.
  - Order list and cancels: `get_all_crypto_api_orders`, `get_all_open_crypto_api_orders`,
    `get_crypto_api_order_info`, `cancel_crypto_api_order` and `cancel_all_crypto_api_orders`.
    They read and cancel through the API's v2 order endpoints, which also list the orders placed
    in the Robinhood app or through the library's other crypto order methods:
    `cancel_all_crypto_api_orders` tries to cancel those too. Cancel-all goes on after a failed
    cancel and raises `CancelAllError` when any open order was not cancelled; [Error handling]
    gives the cases that stop it.
  - Placement, the account, the trading pairs and the prices go through the API's v1 endpoints.
    v2's fee-tier orders and its exchange prices have no method of their own: reach them with the
    raw requests below ([limitations]).
  - Raw requests: `get_crypto_api_raw(path)` and `post_crypto_api_raw(path, *, json=None)` send a
    signed GET or POST to any official API path and return the decoded JSON, for the endpoints the
    library doesn't wrap. The path must start `/api/` and hold only ASCII letters, digits, `-`,
    `.`, `_`, `~` and `/` before its `?`, with no `.` or `..` segment, so a path with a
    percent-encoded character there is refused. A raw POST can place or cancel a real order; it
    is sent once, and a failure after it may have reached Robinhood carries a note saying so
    ([limitations] lists what of the raw POST is unchecked live).
    `sign_crypto_api_request(method, path, *, body=b"")` returns the signature headers for a
    request you send yourself.
  - Numbers in these models are exact `Decimal`s, every digit Robinhood wrote, whether it
    sends a string or a JSON number; a JSON number whose exponent is outside -1000 to 1000
    can't be read, as a string's can't. `.raw` and the raw methods keep a JSON number as the
    `int` or `float` Python's `json` gives.
  - Robinhood keeps the orders placed through these methods and the other crypto orders in one
    order history, so `get_all_crypto_orders` lists them and `export_completed_crypto_orders`
    writes the completed ones. `get_all_open_crypto_orders` lists the open ones, and
    `cancel_all_crypto_orders` tries to cancel them.
- The package ships type information (`py.typed`), so type checkers read its annotations.
- Documentation pages:
  - the [migration guide] from robin_stocks 3.4.0;
  - the [authentication guide]: login, the CAPTCHA token, the session file, renewal, logout
    and why `mfa_code` is gone (#62);
  - [examples] on `Client` and `AsyncClient`;
  - [error handling], with an entry for every exception the library raises;
  - [troubleshooting] for login approval, session renewal, rate limits, timeouts and logging;
  - [limitations]: no sandbox, every order is real, and what is not yet proven against
    Robinhood;
  - a [comparison of order safety] with robin_stocks, robin_stocks_v2 and pyhood: how each
    library handles the orders it sends, from each library's code as read on the dates the page
    gives;
  - the [public API convention], the [support contract] and the [logging standard];
  - [API changes]: what became of each name the private 3.4.16 build exported, with every
    4.0.0 method's signature.
- `SECURITY.md` states a first response to a private report within 7 days, and which versions
  get security fixes.
- `pyproject.toml` pins the build backend and every package it installs to an exact version.
- A paged read of the official Crypto Trading API follows a `next` link only under
  `https://trading.robinhood.com/api/`; any other `next` link raises `UnexpectedResponseError`,
  as a refused `next` link of any paged read does, and nothing is sent to it.
- `max_retries` takes 0 to 10 retries; a larger value raises `ValueError` when the client is
  built. The total wait already bounded the retries; this bounds their number too.
- A session refresh answered 429 or 503 holds that session's renewals off for at most 900
  seconds (15 minutes), however long its `Retry-After` asks to wait.
- `load_phoenix_account(account_number=...)` on both clients (#51) reads Robinhood's bonfire
  `accounts/unified/` and returns one account's `UnifiedAccount`, the default account's when no
  number is given, with its money figures as `UnifiedAccountMoney` models whose `amount` is the
  text Robinhood sends, and its `equities`, `crypto` and `margin_health` as
  `UnifiedAccountEquities`, `UnifiedAccountCrypto` and `UnifiedAccountMarginHealth`.
- After a request is answered 401 and the renewal it starts fails, the next request renews the
  session before it is sent instead of sending the token Robinhood refused. While a 429 or 503
  holds renewals off, that request raises `RetryLaterError` before anything is sent, where it
  used to be sent with the refused token and answered 401.

### Changed

- Breaking: the API is methods of `Client` and `AsyncClient`. Replace
  `import robin_stocks.robinhood as rh` with `import greenrobin_stocks` and
  `rh = greenrobin_stocks.Client()`, then call the same names on `rh`, with the renames and
  removals below; on an `AsyncClient`, await each call. A name the 3.4.16 build exported, used
  on the package (`greenrobin_stocks.login`, `from greenrobin_stocks import get_quotes`),
  raises `RemovedNameError`, an `ImportError`, whose message names `Client` and the migration
  guide.
- Breaking: Python 3.11 or later is required.
- Breaking: requests go through httpx2. The package installs `httpx2` with its `ws` extra, and
  `PyNaCl`, which signs requests to the official Crypto Trading API; `requests`, `pyotp`,
  `python-dotenv` and `cryptography` are no longer installed with it, so install them yourself
  if your code uses them.
- Breaking: certifi's certificate bundle and `REQUESTS_CA_BUNDLE` are no longer used. The
  httpx2 client a `Client` or `AsyncClient` builds trusts the certificates in `SSL_CERT_FILE`
  or `SSL_CERT_DIR` when either is set, and otherwise the system's certificate store. Set
  `SSL_CERT_FILE` where you set `REQUESTS_CA_BUNDLE`, or pass an `http_client` built with
  `verify=` set to an `ssl.SSLContext`.
- Breaking: results are models with attribute access instead of dictionaries: read
  `quote.ask_price`, not `quote["ask_price"]`. Each model keeps the payload as received in
  `.raw`, fields the model doesn't declare included. A field that is absent, null or `""`
  reads `None`. Every number is an exact `Decimal` and every count an `int`, never a string or
  a float, totals the library computes, such as `get_total_dividends`, included. Dates,
  timestamps and booleans read as `datetime.date`, aware `datetime.datetime` and `bool`. A
  value the library can't read raises `UnreadableFieldError` naming the model and the field.
- Breaking: every failure raises instead of returning `None`, `[None]`, a partial list or
  Robinhood's rejection body (#6, #65). A failed request, or an answer the call can't use as a
  whole, raises a `RequestFailedError`: `RequestRefusedError` for a status outside 200 to 299,
  with Robinhood's `status` and `body`; `UnexpectedResponseError` for a 2xx answer the call
  can't use; `RequestTimeoutError`; or `ConnectionFailedError`. A read over several pages returns
  every page or raises. `IncompleteResponseError` and `UnreadableFieldError` mean Robinhood's
  data changed shape: retrying won't help, so report it. Catch `GreenrobinStocksError` for
  every error the library defines. [Error handling] says what each one means and what to do.
- Breaking: an order, transfer, cancel or other POST, PATCH or DELETE is sent once, never again
  after a timeout, a dropped connection or an error status; the one resend is after a 401 that
  renewed the session (#45). When a stock, option or crypto order method raises a
  `RequestFailedError` that isn't a `RequestRefusedError`, or a `RequestRefusedError` whose `status`
  is a 408, a 409 or a status that isn't a 4xx, the order may have been placed: read the open
  orders and the recent order history (`get_all_stock_orders` or `get_all_option_orders`, called
  with the `account_number` the order was placed with, or `get_all_crypto_orders`) before placing it
  again, since an order that filled is no longer open. For a deposit or withdrawal, read the bank
  transfers. A failure after the request was sent, a 408 or 409 included, says so in a note
  (`__notes__`, printed with the traceback) or in its message; any other 4xx refusal doesn't. The
  migration guide's rule [look before sending an order or transfer again] gives the check as code.
- Breaking: a call that looks up what you name raises when nothing matches:
  `UnknownSymbolError` for a symbol, `OptionNotFoundError` or `AmbiguousOptionError` for an
  option, `NoTradableChainError` for a symbol without an option chain,
  `UnknownCryptoPairError`, `UnknownMarketError`, `UnknownWatchlistError` or
  `AmbiguousWatchlistError`. A read for several symbols gives an `UnknownSymbol` entry in the
  place of each symbol Robinhood doesn't know, in the order asked, instead of dropping it; the
  official Crypto Trading API's symbol reads are the exception, since Robinhood refuses the
  whole request for a symbol it doesn't list, which raises `RequestRefusedError`. A search that
  filters, such as the `find_options_*` methods, returns `[]` when nothing matches.
- Breaking: arguments are checked before anything is sent. A number sent to Robinhood (a
  price, quantity, amount, strike or trail) takes a `Decimal`, a `str` or an `int`; a `float`
  or a `bool` raises `TypeError` saying how to pass it, and zero or a negative number raises
  `ValueError` (#44). A price or quantity off the increment Robinhood accepts is refused, never
  rounded. A malformed symbol, id, date, account number or choice raises `TypeError` or
  `ValueError` naming the argument. `get_instrument_by_url`, `get_name_by_url` and
  `get_symbol_by_url` take only an https instrument URL on a Robinhood host, and
  `download_document` only an https URL on `robinhood.com` or a subdomain.
- Breaking: a calendar-day argument (the `date` of `get_market_hours` and
  `get_market_next_open_hours_after_date`, and every option `expiration_date`) takes a
  `"YYYY-MM-DD"` string or a `datetime.date`; a `datetime.datetime` raises `TypeError`, so pass
  its `.date()`. The `start_date` of `get_all_stock_orders` and `get_all_option_orders` takes a
  string, an aware `datetime.datetime` or a `datetime.date` (midnight UTC); a naive `datetime`
  raises `TypeError`. To read the whole history, as `start_date=""` did in 3.4.0, leave
  `start_date` out: an empty one raises `ValueError`.
- Breaking: `login(username=None, password=None, *, gr_token=None, force_sms=False)` is a
  method of the client and returns `None`; read the state with `get_login_state()`. `gr_token`,
  a CAPTCHA token, and `force_sms` are new. It raises on failure and leaves the client logged
  out: `RequestRefusedError` when Robinhood refuses it, `VerificationTimeoutError` when the
  verification isn't completed in time, or another `RequestFailedError`. The verification is
  an approval in the Robinhood app, then an SMS code when no approval comes within 120 seconds;
  `force_sms=True` asks for the code from the start. `logout()` sends nothing, keeps the
  session file, and raises `LoginRequiredError` when the client isn't logged in.
- Breaking: the session file is JSON, `robinhood<session_name>.session.json` in
  `session_path` (`~/.tokens` by default) (#67). An old `robinhood*.pickle` file is ignored, so
  the first login after upgrading is a full one; you can delete the old file. The file records
  the username of the full login that wrote it: `login()` given a username raises
  `SessionUsernameMismatchError` when the file records another username or none, such as a file
  `login_with_tokens` wrote, before sending anything; 3.4.0 reused the stored session whatever
  the username. Give each account's client its own `session_name` or `session_path`. A client
  with `store_session=False` keeps its session in memory and leaves any session file as it is,
  where 3.4.0's `login(store_session=False)` deleted it. The [authentication guide] gives the
  rest of the session file's rules.
- Breaking: every method that takes `account_number`, given none, reads or acts on the default
  account, the account Robinhood marks as the default (#38). `build_user_profile` and
  `build_holdings` measure one account (the given or the default) against its own portfolio, cash
  and dividends.
  - With no `account_number` and only one listed account, that account is used whether or not
    Robinhood marks it as the default. `DefaultAccountError` is still raised when no account is
    listed, or when several are listed and none or several of them are marked.
  - Given none, robin_stocks 3.4.0's stock and option order methods, `load_account_profile`,
    `get_day_trades` and `get_historical_portfolio` used the first listed account
    (`order_option_credit_spread` and `order_option_debit_spread` passed their time in force as the
    account number), and `load_portfolio_profile` the first listed portfolio; `build_user_profile`
    and `build_holdings` combined that portfolio with the first listed account's cash, and read
    dividends, and `build_holdings` open positions, with no account filter.
- Breaking: the list reads, exports and cancel-alls, given no `account_number`, cover the default
  account only, and take a list, tuple or other sequence of numbers to cover exactly those accounts:
  `get_all_positions`, `get_open_stock_positions`, `get_all_stock_orders`, `find_stock_orders`,
  `get_all_open_stock_orders`, `get_all_option_orders`, `get_all_open_option_orders`,
  `get_all_option_positions`, `get_open_option_positions`, `get_aggregate_positions`,
  `get_aggregate_open_positions`, `get_dividends`, `get_total_dividends`, `get_documents`,
  `get_events`, `export_completed_stock_orders`, `export_completed_option_orders`,
  `download_all_documents`, `cancel_all_stock_orders` and `cancel_all_option_orders`.
  - Given none, robin_stocks 3.4.0 sent no account filter on these reads; its `get_all_positions`,
    `find_stock_orders`, `get_dividends`, `get_total_dividends`, `get_documents`, `get_events`,
    `export_completed_option_orders` and `download_all_documents` took no account at all.
    Robinhood answered the unfiltered reads of open stock positions and of stock orders with the
    default account's only; for the other reads this isn't known.
  - `get_documents` and `download_all_documents` with no account now keep the default account's
    documents only, and a document with no `account` is no longer returned.
- Breaking: a given `account_number` the account listing doesn't hold raises `ValueError` once the
  listing is read, before any request that uses the number, where Robinhood answered some reads
  of such a number with a 404 (`RequestRefusedError`). A number is matched to the listing exactly,
  else ignoring letter case; one with no exact match that matches two listed numbers differing
  only in case raises `ValueError` too.
- Breaking: `deposit_funds_to_robinhood_account` and `withdraw_funds_to_bank_account` name the
  default account in the transfer request, where the request named none, and accept only that
  account: an `account_number` naming any other raises `ValueError` before the transfer is sent.
  To move cash to another of your accounts, use `transfer_funds_between_accounts`. Robinhood
  recorded every live bank transfer checked up to 2026-12-08 against the default account,
  whichever account it named; whether the money moves through the default account or through the
  account the bank link belongs to, an IRA included, isn't verified ([limitations]). Before
  sending, a transfer also raises `ValueError` for an IRA or an account whose type Robinhood
  doesn't send, and `DefaultAccountError` when the listing has no single default, unless a given
  number is refused with `ValueError` first, as the methods' docstrings say.
- Breaking: the methods that act on the login's crypto account raise
  `MultipleProductAccountsError` when Robinhood lists several crypto accounts, where they took the
  first listed, and send nothing after the account read: `load_crypto_profile`, `order_crypto` and
  the `order_buy_crypto_*` and `order_sell_crypto_*` methods. No argument chooses one: use a login
  with one crypto account. The Crypto Trading API methods act on their API key's account.
- Breaking: `get_crypto_positions`, `get_open_crypto_positions`, `get_all_crypto_orders`,
  `get_all_open_crypto_orders`, `cancel_all_crypto_orders` and `export_completed_crypto_orders`
  first read the crypto account listing, one more request, and raise
  `MultipleProductAccountsError` when it lists several crypto accounts:
  `cancel_all_crypto_orders` then cancels nothing, and `export_completed_crypto_orders` writes no
  file. No argument chooses one: use a login with one crypto account.
- Breaking: `build_holdings` returns a dict of `Holding` models keyed by symbol, with
  unrounded `Decimal` values (#89). A delisted stock is kept, with `instrument_state`
  `"inactive"` and no market values, instead of being dropped. `percent_change` and
  `intraday_percent_change` are `None` instead of `0.00` when `average_buy_price`, or the
  average price paid today, is `0`.
- Breaking: `load_account_profile` and `load_portfolio_profile` return one `Account` or
  `Portfolio`; list every account with `get_all_accounts()` where you passed `dataType`.
  `get_total_dividends` counts paid and reinvested dividends only.
  `get_dividends_by_instrument` takes the `Dividend` models `get_dividends` returns and sends
  no request. The investment profile's net-worth and income ranges are text, as sent.
- Breaking: `get_all_open_stock_orders` and `get_all_open_option_orders` read only the orders
  updated in the last 365 days instead of every order the account ever placed (#72).
- Breaking: the cancel-alls (`cancel_all_stock_orders`, `cancel_all_option_orders` and
  `cancel_all_crypto_orders`) read the whole order history and try to cancel every open order,
  even after a cancel raises `RequestFailedError`. When a cancel failed or an open order
  couldn't be cancelled, they raise `CancelAllError`, naming the ids cancelled
  (`cancelled_ids`) and failed (`failed_ids`) and counting the open orders left
  (`uncancelled`): cancel those in the Robinhood app. Given no `account_number`,
  `cancel_all_stock_orders` and `cancel_all_option_orders` cancel the default account's open
  orders; given one number or a list, tuple or other sequence of them, exactly those accounts'. The
  whole history of each account asked is read before the first cancel, and they raise
  `UnexpectedResponseError` before any cancel when an open order is of an account not asked for, or
  names none. A single cancel, such as `cancel_stock_order`, returns `None` for an empty answer,
  else the order Robinhood sends back.
- Breaking: a read of orders or positions (`get_all_stock_orders`, `find_stock_orders`,
  `get_all_open_stock_orders`, `get_all_option_orders`, `get_all_open_option_orders`,
  `get_all_positions`, `get_open_stock_positions`, `get_all_option_positions`,
  `get_open_option_positions`, `get_aggregate_positions`, `get_aggregate_open_positions`) and the
  two order exports raise `UnexpectedResponseError` when Robinhood answers a record of an account
  not asked for, or one naming none; `build_holdings` raises it for a position of another account,
  or one naming none. `get_dividends`, `get_total_dividends` and `build_user_profile`, and
  `build_holdings` with `with_dividends=True`, raise it for a dividend of another account; a
  dividend naming none still raises `UnreadableFieldError`. Each request's records are checked
  against the accounts that request named, so a request answered with another asked account's
  records raises too. `get_documents` and `download_all_documents` raise it for a document whose
  `account` isn't empty and isn't an account URL.
- Breaking: the stock and option order CSVs (`export_completed_stock_orders`,
  `export_completed_option_orders`) end with an `account_number` column.
- Breaking: `get_events` takes `account_number`: with none it keeps the default account's events,
  where it returned whatever Robinhood answered; pass the accounts for more. It now needs a
  logged-in client and raises `LoginRequiredError` without one (not a `RequestFailedError`, so
  `except RequestFailedError` doesn't catch it), and raises `UnexpectedResponseError` for an
  event whose `account` isn't an account URL.
- Breaking: every stock and option order method defaults to `time_in_force="gfd"` (good for the
  day) instead of `"gtc"` (good till cancelled), as the fractional order methods already did. A
  stock or option order placed without `time_in_force` expires at the close: a stop-loss,
  stop-limit or trailing stop, or a limit order, that stayed in place across days in 3.4.0 is
  gone the next morning. To keep an order open until it fills or you cancel it, pass
  `time_in_force="gtc"`. A stock or option market order given `"gtc"` raises `ValueError`
  before anything is sent (#48). Crypto orders (`order_crypto` and the `order_buy_crypto_` and
  `order_sell_crypto_` methods) keep `"gtc"`, as in 3.4.0.
- Breaking: stock orders. `market_hours` is the one argument for the session (#46): pass
  `market_hours="extended_hours"` where you passed `extendedHours=True`; only a limit order
  may run outside regular hours. A fractional quantity is accepted only on a market order in
  regular hours. A quantity takes at most 6 decimal places, and a price at most 4 below $1 and
  2 from $1 up, on the instrument's tick (#80). A by-dollar amount must be at least $1, and its
  quantity is rounded up to 6 places. A market buy, a by-dollar order or a trailing stop whose
  quote lacks the price it is computed from raises `IncompleteResponseError` before any order
  is sent.
- Breaking: `order_buy_trailing_stop` and `order_sell_trailing_stop` require `trail_type`,
  keyword-only: `"percentage"` for a trail of `trail_amount` percent of the price, `"amount"`
  for a trail in dollars. 3.4.0 defaulted it to `"percentage"`, so
  `order_sell_trailing_stop("AAPL", 10, 5)` placed a 5% trail, not a $5 one. A call without it
  raises `TypeError` before anything is sent; pass `trail_type="percentage"` to keep 3.4.0's
  trail.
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
- Breaking: crypto orders. A login with no crypto account raises `NoCryptoAccountError` and
  sends no order (#90). A limit price or quantity off the pair's increments raises `ValueError`
  instead of being rounded (#70). A `time_in_force` other than `"gtc"` raises `ValueError`
  before any request, where 3.4.0 sent it as given. A crypto order-placement method returns
  `None` when Robinhood accepted the order with an empty reply: the order is placed, so don't
  place it again. A market order's price is the ask rounded up (buy) or the bid rounded down
  (sell) to the pair's price increment, and a by-dollar quantity is rounded up to the pair's
  quantity step, on sells too, so a by-dollar sell may ask for a little more than you hold. A
  pair or quote that can't place the order raises `UnusableCryptoDataError` before any order is
  sent. `load_crypto_profile` returns `None` for a login with no crypto account. Crypto
  symbols match without regard to case or surrounding spaces.
- Breaking: deposits and withdrawals take an amount greater than zero with at most two decimal
  places as written (`"10.500"` is refused), and `ach_relationship` must be a linked bank account's
  URL (`https://api.robinhood.com/ach/relationships/<id>/`); a bare id raises `ValueError`. They
  return a `BankTransfer`, or `None` when Robinhood sends no record. After a failure that isn't a
  `RequestRefusedError`, or a `RequestRefusedError` whose `status` is a 408, a 409 or a status
  that isn't a 4xx, the transfer may have been made: read the bank transfers before trying again.
  After such a failure of `unlink_bank_account`, read the linked bank accounts.
- Breaking: `get_bank_transfers(direction="received")` takes `direction` by keyword, and any
  value but `None` or `"received"` raises `ValueError` instead of reading the other list.
- Breaking: `get_stock_historicals` returns one `StockHistoricalSeries` per symbol, its bars in
  `.historicals`, instead of one flat list of bars; `[bar for entry in result for bar in
  entry.historicals]` gives the old shape once the `UnknownSymbol` entries are filtered out. An
  interval, span or bounds outside the accepted values raises `ValueError` before any request,
  here and in `get_crypto_historicals` and `get_option_historicals`.
- Breaking: `get_historical_portfolio` reads Robinhood's portfolio performance chart. Its `span`
  adds `ytd`, and a span outside `day`, `week`, `month`, `3month`, `ytd`, `year` and `all`,
  `5year` included, raises `ValueError` before any request. Its series holds `points`, each a
  `PortfolioHistoricalPoint`, in place of `equity_historicals`. In the reads so far, its `day`
  and `week` histories held points outside regular hours, overnight included. A given
  `account_number` that isn't one of the login's accounts raises `ValueError` before the chart
  is read. The migration guide's rule [read the portfolio history from its points] maps the
  3.4.0 keys and says how to keep regular hours.
- Breaking: `get_option_market_data` returns a flat list of `OptionQuote` instead of a list of
  lists, and `get_option_market_data_by_id` one `OptionQuote`. The `find_options_*` methods
  return a `QuotedOption` for each option found, with `.option`, `.quote` and `.raw`; `.quote`
  is `None` for an option Robinhood has no market data for yet, and `get_option_market_data`
  and `get_option_market_data_by_id` raise `OptionNotFoundError` for such an option.
  `find_options_by_specific_profitability` types its keywords as `ProfitabilityKeywords`, a
  `TypedDict` exported from `greenrobin_stocks`.
- Breaking: `find_stock_orders` refuses a keyword that isn't a field of `StockOrder` with
  `ValueError` before sending, and compares number fields as numbers.
- Breaking: `get_all_watchlists()` returns a list of `Watchlist` models; drop the
  `["results"]`. `get_watchlist_by_name(name)` requires `name` and returns `WatchlistItem`
  models. For an options watchlist, it and both symbol edits raise `WatchlistKindError` after
  reading the lists, before the items are read or any symbol is posted.
  `post_symbols_to_watchlist` and `delete_symbols_from_watchlist` raise
  `UnknownSymbolsError` naming each unknown symbol before anything is sent. They send one
  request per symbol: a failed one raises, the edits before it stay, and the symbols after it
  aren't sent.
- Breaking: `download_document` and `download_all_documents` save `<name>.pdf` inside
  `dirpath` and return the saved files' absolute `pathlib.Path`s. The CSV exports return the
  absolute path of the file they wrote: a given `file_name` under `dir_path`, its last suffix
  replaced by `.csv` (#22), or by default `<kind>_orders_<Mon-DD-YYYY>.csv` there. `dir_path`,
  and any folder in `file_name`, must exist, or the export raises `FileNotFoundError` before
  any request. A failed read or download raises; files saved before it stay.
- Breaking: a download's `name` or an export's `file_name` with a root, a drive or a `..` part
  raises `ValueError` before anything is sent; 3.4.0 wrote an export to an absolute `file_name`
  as given. An empty `dir_path`, `dirpath` or `name` raises `ValueError` too: pass `"."` where
  an export's `dir_path` was `""`, and leave out a download's `dirpath` or `name` where it was
  `""`.
- Breaking: `get_ratings`, `get_events`, `get_splits`, `get_earnings` and `get_news` raise
  `UnknownSymbolError` for an unknown symbol instead of returning `""`, `None` or an empty
  list. News, splits, events, margin calls, the markets list and the S&P 500 movers read every
  page instead of the first. `get_latest_price` returns `list[Decimal | UnknownSymbol |
  NoPrice]`: a symbol whose quote lacks the price read gets `NoPrice(symbol, field)` in its
  place, where 3.4.0 returned `None` there.
- Breaking: messages go to the `greenrobin_stocks` logger (Python's `logging`) instead of being
  printed, and the library attaches no handler. Unconfigured, Python writes WARNING and above,
  such as the app-approval prompt during `login`, to standard error; to see the rest, attach a
  handler: `logging.basicConfig(level=logging.INFO)`. The [logging standard] says what each
  level holds. The `find_options_*` methods draw no spinner on the terminal.
- Breaking: renamed, with no alias. The migration guide's [renamed and removed names] give
  every renamed parameter under its 3.4.0 name.
  - `withdrawl_funds_to_bank_account` to `withdraw_funds_to_bank_account`.
  - Every camelCase parameter not listed under Removed to snake_case, such as `inputSymbols` to
    `input_symbols` and `timeInForce` to `time_in_force`.
  - Each parameter named `id` to the id it takes: `bank_id` (`get_bank_account_info`,
    `unlink_bank_account`), `crypto_id` (`get_crypto_quote_from_id`) and `option_id`
    (`get_option_instrument_data_by_id`, `get_option_market_data_by_id`).
  - `login`'s `expiresIn`, `scope`, `store_session`, `pickle_path` and `pickle_name` are
    client settings: `Client(expires_in=..., scope=..., store_session=...,
    session_path=..., session_name=...)`, the same on `AsyncClient`.
- Breaking: every parameter with a default is keyword-only, except `login`'s `username` and
  `password`, and so are `expiration_date`, `strike` and `option_type` of the single-leg option
  order methods, `trail_type` of the trailing stops and `spread` of the spread methods. A
  positional call raises `TypeError`: pass these by name.
- Breaking: a choice argument of an order method (`side`, `time_in_force`, `market_hours`,
  `trail_type`, `amount_in` and the like) that isn't a `str`, `None` included, raises `TypeError`
  in every order area, the stock orders and `order_crypto` included; a `str` the method doesn't
  take raises `ValueError` listing the values it takes. A choice is matched by its text: a `str`
  subclass's own equality isn't used.
- Breaking: an order lookup (`get_stock_order_info`, `get_option_order_info`,
  `get_crypto_order_info`, `get_crypto_api_order_info`) whose 2xx answer is an object with no
  `id` raises `UnexpectedResponseError`, carrying the answer as `body`, instead of returning an
  order with every field `None`.
- Nothing is cached between calls: instrument, quote and crypto pair lookups ask Robinhood each
  time.
- Every request carries the User-Agent `greenrobin-stocks/<version>`, and a Content-Type only
  when it has a body (#52, #58).
- `download_all_documents` raises `UnexpectedResponseError` before any download when a
  document's `download_url` is not an https URL on `robinhood.com` or a subdomain.
- Batched reads split at the limits Robinhood accepts, so they send one request per batch: 17
  options per option market data request (#71), 75 ids per instruments request, 100 symbols per
  fundamentals request, 500 per quotes request and 75 per historicals request.
- `find_tradable_options` returns only the options of the expiration date, strike and type you
  give, as the `find_options_*` methods do.
- `get_latest_price` returns the last non-regular-hours trade only when it is later than the
  last trade or there is no last trade. With `include_extended_hours=False`, it returns the
  last trade (#74).
- The package is marked `Development Status :: 4 - Beta`: 4.0.0 is a rewrite not yet hardened
  by time in use.
- The package metadata lists its author, Jonathan Carter, and its maintainer, Jartan LLC (#57),
  and describes it as an unofficial client of Robinhood's private API (#53) and of its official
  Crypto Trading API (#86).
- `UnreadableFieldError` means only that Robinhood sent a value the library can't read. A bug
  in the library's own reading of a value raises the exception it hit, such as
  `AttributeError` or `KeyError`, unchanged.
- `get_instruments_by_symbols` sends its symbols in `instruments/?symbols=` requests of at most
  2 symbols, one after another, instead of one `instruments/?symbol=` request per symbol; its
  results are unchanged. The batch size is raised once Robinhood's limit is measured.
- A 307 or 308 redirect that would carry a POST, PATCH or DELETE body to a URL other than an
  `https` Robinhood host raises `RequestRefusedError` with the redirect's status, and nothing is
  sent to that URL. Every other redirect is followed as before.
- `get_crypto_api_best_bid_ask` and `get_crypto_api_trading_pairs_by_symbols` send their symbols
  in requests of at most 100, one after another, instead of all in one request (Robinhood refuses
  a best bid/ask request for more than 100); the results still come back in the order asked, one
  entry per symbol.
- A malformed order id raises the same two messages in tax lots, stock orders, option orders,
  app crypto orders and the official Crypto Trading API's order calls: `TypeError` "order_id
  must be a string" and `ValueError` "order_id must be one or more ASCII letters, digits or
  '-'". Neither holds the id. Futures orders keep their own order-id messages.
- A Robinhood URL naming a port other than https's default (`:443`, or none) is refused wherever
  a Robinhood URL is required, as a URL off Robinhood is, so nothing is sent to it: a paged
  read's `next` link to one raises `UnexpectedResponseError`.
- A success reply to a stock, option or crypto order's POST, a cancel's, a bank transfer's, an
  unlink's or an internal transfer's that can't be read as its record raises
  `UnexpectedResponseError` with one message form in every area: `the reply can't be read as
  <record> (<reason>); <what may have happened>`. Its `body` is the reply as received, `None`
  for a reply with no body (stock and option orders gave `""`). The official Crypto Trading
  API's order placement uses the same form before its "; the order may have been placed". An
  unreadable cancel reply now also says to read the order back before cancelling it again.
- `cancel_option_order`'s `RequestFailedError` for a POST Robinhood may have acted on (a 5xx, a
  timeout, a connection dropped after sending, a 408 or a 409) carries a note that the cancel may
  have been accepted, so read the order back before cancelling it again, as an order placement's
  failure carries its own. A refusal, or a failure before the POST was sent, carries none.
- A bank deposit, bank withdrawal or internal transfer whose success reply names an account other
  than the one asked for raises `UnexpectedResponseError`, saying in its message that the
  transfer may have been made, so money that moved through an unexpected account can't go
  unnoticed. A deposit or withdrawal compares the reply's `account_id` and the number in its
  `account` URL with the default account's number; an internal transfer compares the `id` of the
  reply's `source` and `sink` with the transfer accounts it sent. Letter case is ignored, and a
  value that isn't a string counts as another account; a reply naming no account returns as
  before. The message names no account.
- Loading a session file or a Crypto Trading API key file that group or others can read, or
  that isn't owned by the user the process runs as, logs a WARNING naming the file and the fix,
  `chmod 600`, and still loads it. Windows, which has no POSIX file modes, gets no check.
- A `session_name` holding `/` or `..` raises `ValueError` when the client is built, before
  any file is touched: it is part of the session file's name, not a path.
- The note added to an exception that stops a cancel-all now has one form in
  `cancel_all_stock_orders`, `cancel_all_option_orders`, `cancel_all_crypto_orders` and
  `cancel_all_crypto_api_orders`: what stopped it, the orders cancelled, failed and not attempted,
  then to run the cancel-all again or which read shows the orders left.
- A `KeyboardInterrupt` or a task cancellation that stops a cancel-all once a cancel was sent
  carries that note too, and propagates unchanged.
- The notes of `cancel_all_stock_orders` and `cancel_all_option_orders` add that
  `get_all_stock_orders` and `get_all_option_orders` raise `UnreadableFieldError` if any order in
  the history can't be read, and that running the cancel-all again still works then.
- An `account` URL's account segment is read as sent, without percent-decoding. A dividend whose
  `account` segment is percent-encoded (`12%33`) or holds anything but ASCII letters and digits
  (`123;x`) raises `UnreadableFieldError` naming `Dividend.account`. The other reads that tell a
  record's account by its `account` URL (`get_documents`, `download_all_documents`, the option
  position events, the stock-order reads and the stock-order export) take a percent-encoded
  segment as naming no account and raise `UnexpectedResponseError`, as their Raises give for
  one. A bank deposit or withdrawal whose reply's `account` URL holds such a segment raises as
  one naming another account: the transfer may have been made.
- `get_all_open_crypto_api_orders` asks v2 for pages of 100 orders through `limit` (a size
  unmeasured live) instead of Robinhood's default page, so a long order history takes fewer
  requests against the rate limit. When Robinhood refuses the first page's `limit` with 400 or
  422, that page is sent again once without it and the history is read at the default page
  size. A first page's `next` link outside the official API's paths raises
  `UnexpectedResponseError` before anything more is sent. `cancel_all_crypto_api_orders` still
  reads at the default page size.
- `CryptoApiPairUnusableError.field` is typed `Literal["asset_increment", "quote_increment"]`, the
  two pair fields it can name, instead of `str`.
- Breaking: a `find_options_*` result's `QuotedOption.raw` holds the two payloads under their
  own keys instead of merging the market data over the option record: `raw["option"]` is the
  option record (`.option.raw`) and `raw["quote"]` its market-data entry (`.quote.raw`), or
  `None` with no quote, so a key both carry, such as `state`, keeps each value. Read
  `raw["quote"]["ask_price"]` where you read `raw["ask_price"]`.
- `OptionNotFoundError`'s message names which cause applied: "no option matches" for an option
  that doesn't exist, "no market-data entry for" when a market-data answer leaves the option out,
  and "a null market-data entry for" when it holds `null` for it. Its attributes are unchanged.
- The options methods' `TypeError` for an `option_type` that isn't a `str`, and for `None`
  given as a finder's required `expiration_date` or `strike_price`, leads with the method's name,
  such as `find_options_by_strike(): strike_price is required, not None`.
- App crypto's pair lookups name the asset code they matched, the symbol trimmed and
  upper-cased, not the symbol as passed: `UnknownCryptoPairError`'s `symbol` and message for
  `get_crypto_info`, `get_crypto_id`, `get_crypto_quote`, `get_crypto_historicals` and the
  crypto order methods, and the subject of the "has no id" `IncompleteResponseError`
  (`" btc "` now gives `"BTC"`). The Crypto Trading API's `order_crypto_api_` methods still
  name the symbol as the caller gave it.
- `order_crypto_api_market`, `order_crypto_api_limit`, `order_crypto_api_stop_loss` and
  `order_crypto_api_stop_limit` raise `CryptoApiOrderUnexpectedResponseError`, the order may have
  been placed, when Robinhood's reply names, on a field the request sent, a value other than the
  one sent; the message names the field, not the values. A field the reply leaves out isn't
  compared, ids and words compare without regard to letter case, and numbers by value, so
  `"0.10"` and `0.1` are the same price.
- `cancel_crypto_api_order` returns the order when Robinhood's reply names its id in another
  letter case (it raised `UnexpectedResponseError`), and raises `UnexpectedResponseError`, the
  cancel may have been accepted, for a 2xx `text/plain` reply instead of returning `None`. A 2xx
  JSON string, as v2 answers, still returns `None`, and `post_crypto_api_raw` still returns
  `None` for a `text/plain` reply. In `cancel_all_crypto_api_orders`, a cancel answered with
  `text/plain` counts as failed.
- `Client.close()`, `await AsyncClient.close()` and leaving the client's `with` or `async with`
  block close every quote stream the client opened, also when you passed `http_client`: the
  stream's loop ends without an exception and Robinhood gets a normal close. Before, a
  `QuoteStream` outlived its client, an `AsyncQuoteStream` raised `QuoteStreamEndedError`, and
  with your own `http_client` the close ended neither. An `http_client` you passed still stays
  open for you to close; closing it yourself, without the client's `close()`, can leave a
  `QuoteStream` read blocked. A `stream_quotes` call whose opening the client's close stops
  raises `ConnectionFailedError`.
- Breaking: a CSV export needs permission to create a file in its folder, since it writes the
  new file beside the old one and renames it over it. A CSV you can write, in a folder that
  refuses new files, raises `PermissionError` and keeps its previous content, where 3.4.0
  rewrote it. A hard link to the old file keeps the old content, and the new file belongs to
  the user writing it: only the old file's permission bits are copied.
- A request exception's `url` and message, and the URLs the library logs, keep the library's
  fixed endpoint words `v1`, `v2`, `sp500` and `oauth2` instead of showing them as `{id}`; an
  ID or account number is still `{id}`.
- An option order or spread leg that opens a position, by contract or by id, raises `ValueError`
  when its option's `tradability` isn't `"tradable"`, after the option's lookup and before the
  account read and the POST, so no order is sent; a record with no `tradability` raises
  `IncompleteResponseError`. A closing order is never refused on its option's tradability. The
  close-by-contract methods' `Raises` name `OptionNotFoundError` for an option that isn't active.

### Removed

- Breaking: functions removed: `filter_data`, `get_all_stocks_from_market_tag`,
  `get_currency_pairs`, `get_latest_notification`, `get_market_options`, `get_output`,
  `get_top_100`, `get_top_movers`, `get_wire_transfers`, `request_delete`, `request_document`,
  `request_get`, `request_post`, `set_output` and
  `update_session`. The migration guide's [renamed and removed names] give what to use instead
  of each.
- Breaking: the `robin_stocks.robinhood` submodules (`account`, `authentication`, `crypto`,
  `export`, `globals`, `helper`, `markets`, `options`, `orders`, `profiles`, `stocks` and
  `urls`). The package has no public submodule. The helpers only a submodule held are private,
  among them `id_for_stock`, `id_for_chain`, `id_for_option`, `id_for_group`, `round_price`,
  `login_required` and `generate_device_token`: read `.id` from the instrument, chain or option
  a lookup returns. `refresh_token`, `order_trailing_stop`, `get_crypto_id` and
  `get_unified_transfers` are client methods (see Added).
- Breaking: the TD Ameritrade (`robin_stocks.tda`) and Gemini (`robin_stocks.gemini`) modules.
- Breaking: parameters removed:
  - `info`, from every method that had it: read the field as an attribute of the model
    returned, such as `rh.get_stock_quote_by_symbol("AAPL").ask_price`, or from its `.raw`.
  - `jsonify`, from every order method: a refused order raises `RequestRefusedError` with
    Robinhood's status and body.
  - `extendedHours`, from the stock order methods: on a limit order, pass
    `market_hours="extended_hours"`. Every other stock order runs in regular hours only.
  - `dataType` of `load_account_profile`: list the accounts with `get_all_accounts()`.
  - `interval` and `bounds` of `get_historical_portfolio`: it now reads Robinhood's portfolio
    performance chart with the web app's query, which has neither.
  - `cardType` of `get_card_transactions` and `priceType` of
    `order_sell_fractional_by_quantity`: neither had any effect.
  - `mfa_code` of `login`: passing it raises `TypeError` and sends nothing. Users of the
    upstream robin_stocks library report that Robinhood has dropped authenticator apps (TOTP);
    greenrobin-stocks hasn't checked this against Robinhood.

### Fixed

A fix that also changes what you pass or get has a Breaking entry under Changed, which says
what to change.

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
- `get_historical_portfolio()` returns the portfolio history. Before, its default interval
  always failed, and in the reads so far the endpoint it read answered 404 (#21, #50)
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
- `order_buy_trailing_stop` and `order_sell_trailing_stop` set the stop price from the last
  regular-hours trade. Before, they used the extended-hours price whenever there was one
  (#29)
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
- `refresh_token()` sends the refresh with no `Authorization` header. Before,
  `robin_stocks.robinhood.authentication.refresh_token` sent the session's access token with
  it, and a refresh carrying an access token Robinhood had refused failed when tried on
  2026-12-01 (#168)
- The session file is readable only by you (mode 0600) after every write, in a directory the
  library creates 0700. Before, an existing file kept its mode and the directory was created
  0755 (#67)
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
- Closing a `Client` while one of its quote streams is open ends the stream, and the process
  exits. Before, a read blocked on another thread waited until the stream's next keepalive, and
  the process hung at exit (#193)
- `export_completed_stock_orders`, `export_completed_option_orders` and
  `export_completed_crypto_orders` replace their file whole: a write that fails, on a full disk
  or by an interrupt, leaves the previous file as it was, or no file. A file already there keeps
  its permission bits, and a new one gets the default mode for a new file. Before, the file was
  emptied when opened, so a failed write left it empty or partial
- A spread whose net price is below $3.00 and off the coarsest tick its legs give at that price
  raises `ValueError` after the legs' lookups, with no account read and no order sent; a leg
  whose `min_ticks` gives no tick is left out, and with none giving one whole cents is the whole
  rule. Before, a spread's net price was checked for whole cents only, and Robinhood refused an
  off-tick SPX spread at the POST. At or above $3.00 only whole cents is still checked, since
  the tick Robinhood holds such a price to is unconfirmed (#151)

[Unreleased]: https://github.com/Jartan-LLC/greenrobin-stocks/commits/main
[migration guide]: https://jartan-llc.github.io/greenrobin-stocks/migrating.html
[renamed and removed names]: https://jartan-llc.github.io/greenrobin-stocks/migrating.html#renamed-and-removed-names
[look before sending an order or transfer again]: https://jartan-llc.github.io/greenrobin-stocks/migrating.html#look-before-sending-an-order-or-transfer-again
[read the portfolio history from its points]: https://jartan-llc.github.io/greenrobin-stocks/migrating.html#read-the-portfolio-history-from-its-points
[authentication guide]: https://jartan-llc.github.io/greenrobin-stocks/authentication.html
[error handling]: https://jartan-llc.github.io/greenrobin-stocks/error-handling.html
[examples]: https://jartan-llc.github.io/greenrobin-stocks/examples.html
[troubleshooting]: https://jartan-llc.github.io/greenrobin-stocks/troubleshooting.html
[limitations]: https://jartan-llc.github.io/greenrobin-stocks/limitations.html
[comparison of order safety]: https://jartan-llc.github.io/greenrobin-stocks/comparison.html
[public API convention]: https://jartan-llc.github.io/greenrobin-stocks/api-convention.html
[support contract]: https://jartan-llc.github.io/greenrobin-stocks/support.html
[logging standard]: https://jartan-llc.github.io/greenrobin-stocks/logging.html
[API changes]: https://jartan-llc.github.io/greenrobin-stocks/api-diff.html
