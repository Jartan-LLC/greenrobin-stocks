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

## [4.0.1] - 2026-12-26

### Changed

- The README lists what the library can do, area by area, and its quick start is a short program
  that logs in, prints a stock's latest price and lists your holdings, placing no order.
- For an error after which the order may have been placed or the money moved, the order and money
  transfer methods in the API reference still give the warning and what to look up before trying
  again, and link the [error handling] page for the full rules, though much of the reference is
  shorter.
- `StockOrderFilters` in the API reference lists each keyword `find_stock_orders` matches on,
  with its meaning.
- Most error messages are reworded. They start in lower case, unless they open with a name such
  as Robinhood or a code name, and say the next step where it isn't plain, such as
  `get_open_stock_positions needs a logged-in client: call login() first`.
- Most refused arguments show the value given after ", not", such as
  `limit_price must be greater than zero, not -0.35`; a refused `order_id`, `ref_id` or
  `crypto_id` shows it too. A refused value that could be private, such as an account number, a
  bank id or relationship, an instrument, option or contract id, or a URL, isn't shown: the
  message ends with "; the value isn't shown" instead. A futures or event contract id or a
  futures product id that is blank, `.` or `..` is refused with
  `<name> must not be empty or blank` or `<name> must not be '.' or '..'`.
- Once the package is imported, an error only a bug in the library can raise ends with
  `this is a bug in greenrobin-stocks: report it at https://github.com/Jartan-LLC/greenrobin-stocks/issues`.
  One about an answer or a stream message from Robinhood that the library can't use says
  `Robinhood may have changed its API: report it at` the same address. Where Robinhood may have
  acted on the request, as on an order whose reply can't be read, that clause comes before the
  warning of what Robinhood may have done, which still ends the message.
- The [support contract] says that an exception's message and its notes (`__notes__`) aren't
  covered and may change in any release: match on the exception's class and attributes, such as
  `status` and `ref_id`, not on its text.
- When Robinhood refuses a request and its answer gives a reason, as a `detail` or, on the
  official Crypto Trading API, the first `detail` of an `errors` list, the error's message quotes
  it, such as
  `Robinhood refused: POST https://api.robinhood.com/orders/, status 400, saying 'Not enough buying power.'`,
  so a log or error tracker that records the message now records that reason. The reason is cut
  at 120 characters, and words mixing letters and digits, words holding `@` and long digit runs,
  a date such as `2026-12-26` included, read `{id}`; a word of letters alone, such as a name,
  still shows. `RequestFailedError` in the API reference gives the whole rule; `body` holds the
  answer as Robinhood sent it.
- When an `order_crypto_api_*` call fails after Robinhood may have taken the order, its
  `CryptoApiOrderSentError` carries the note "The order may have been placed, so look for its
  client_order_id in get_all_crypto_api_orders() before placing it again; its client_order_id
  is <client_order_id>.", as an app order's failure carries one. The note follows the same
  failures as an app order's, which the [error handling] page lists, and a success answer that
  isn't JSON or is nested too deeply to decode. For those two success answers the message no
  longer ends "; the order may have been placed": the note says it instead. No note is added
  after a 401, a 429 or any other 4xx answer except a 408 or 409, or after a connection that
  failed before the POST went out.
- When Robinhood's success answer to an `order_crypto_api_*` call can't be read as the order in
  any other way, such as an answer with no body or `{}`, the
  `CryptoApiOrderUnexpectedResponseError` ends its message with the note's words instead of
  "; the order may have been placed".

### Fixed

- `CryptoApiOrderUnexpectedResponseError`'s entry in the API reference and the [error handling]
  page say that it is also raised when Robinhood's success answer to an official Crypto Trading
  API order holds, in a field the order sent, a value other than the one sent, so the order may
  have been placed. Before, they left that case out.

## [4.0.0] - 2026-12-24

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
  it in a `with` (or `async with`) block. Once `close()` has begun, every later request and
  `stream_quotes` call raises `ConnectionFailedError`, saying the client was closed, and sends
  nothing, also on an `http_client` you passed; a request already sent isn't cut short.
- Client settings, on both clients' constructors:
  - `http_client=`: your own `httpx2.Client` or `httpx2.AsyncClient`, for proxies, hooks and
    custom transports. The client never reconfigures it and leaves it open when it closes. An
    `auth=` you build it with runs on each send the library makes but not on a redirect hop, as
    when httpx2 follows redirects itself, so a redirect to another host, such as a document's
    storage host, carries no `Authorization`. It doesn't run on an official Crypto Trading API
    request, which is signed instead.
  - `timeout=`: bounds each wait of a request (connect, write, read, pool), 30 seconds by
    default.
  - `max_retries=`: see the retries below.
  - `session_dir`, `session_name`, `store_session`, `expires_in`, `scope` and
    `keep_alive_age`: see the session file and renewal below.
- Session renewal (#64, #81). A client renews its session before a request when the token is
  within 60 seconds of expiry, and once after a 401, then resends the request once; when that
  renewal fails, the next request renews the session before it is sent, so the token Robinhood
  refused isn't sent again. A session older than `keep_alive_age` (24 hours by default; `None`
  turns it off) is renewed at its next call. `login()` refreshes a stored session Robinhood
  refuses before asking for a full login. Any number of processes, threads and clients can
  share one session file. Renewal never logs in with a password: when the session can't be
  renewed, the call raises `FullLoginRequiredError`, and you call `login()` again. A client
  logged in with a username raises `SessionUsernameMismatchError` instead of picking up a
  session saved for another username, or for none. When Robinhood answers a renewal 429 or 503,
  renewals of that session wait as `Retry-After` asks, at least 60 seconds and at most 900 (15
  minutes), and a call that needs one meanwhile raises `RetryLaterError`. The
  [authentication guide] gives the full rules.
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
  `max_retries` takes 0 to 10; a larger value raises `ValueError` when the client is built.
- `GreenrobinStocksError`, the base of every exception the library defines, and the exceptions
  below it, each with an entry in [Error handling]. Among those exported from
  `greenrobin_stocks`: `RequestFailedError` and its kinds
  `RequestRefusedError` (with `RetryLaterError` below it), `UnexpectedResponseError`,
  `RequestTimeoutError` and `ConnectionFailedError`, and `CancelAllError`, each carrying
  `method`, a redacted `url`, `status` and `body`; `UnreadableFieldError`;
  `LoginRequiredError`, `FullLoginRequiredError` (a `LoginRequiredError`, so
  `except LoginRequiredError` catches both), `VerificationTimeoutError` and
  `SessionUsernameMismatchError`;
  `UnknownSymbolError`, `UnknownSymbolsError` (an `UnknownSymbolError`, whose `symbol` is the
  first of its `symbols`) and `IncompleteResponseError`;
  `UnknownMarketError`; `DefaultAccountError` and `MultipleProductAccountsError`;
  `NoTradableChainError`, `OptionNotFoundError`, `AmbiguousOptionError` and `InactiveOptionError`;
  `NoCryptoAccountError`, `UnknownCryptoPairError` and `UnusableCryptoDataError`;
  `UnknownWatchlistError`, `AmbiguousWatchlistError`, `WatchlistKindError` and
  `SymbolsNotInWatchlistError`;
  `UnknownContractError` and `NoContractAccountError`; and `RemovedNameError`.
- Methods with no 3.4.0 export, on both clients:
  - `build_all_holdings(*, with_dividends=False)`: the holdings of every listed account, each
    holding naming its account (#89). One instrument held in two accounts gives a holding for
    each; an account whose open positions name one instrument more than once raises
    `UnexpectedResponseError`.
  - `create_watchlist(name)`, `rename_watchlist(name, new_name)` and `delete_watchlist(name)`.
  - `get_all_accounts()`: every account Robinhood lists, several individual accounts and IRAs
    included (#38).
  - `get_crypto_id(symbol)` and `get_crypto_info_by_id(crypto_id)`.
  - `get_open_crypto_positions()`: the crypto positions with a quantity (#74).
  - `get_option_watchlist_by_name(name)`: an options watchlist's items, as `OptionWatchlistItem`
    models whose prices are `Money` models. Given a list of another kind, it raises
    `WatchlistKindError`.
  - `get_tax_lots(symbol, *, account_number=None)`,
    `get_selected_tax_lots(order_id, *, account_number=None)` and
    `get_closed_tax_lots(order_id, *, account_number=None)`, and
    `order_sell_tax_lot(symbol, lots, ...)`, which sells the open lots you choose, as a market
    sell or, with `limit_price`, a limit sell (#73). Given no `account_number`, each of the
    three reads reads the default account; `get_tax_lots` also takes a list, tuple or other
    sequence of numbers, and reads each of those accounts. The lots' open dates are
    `datetime.date` values. `get_tax_lots` finds the stock among each account's open positions,
    so a delisted stock still held reads; it looks the symbol up only for an account holding no
    position in it, and raises `UnknownSymbolError` only when no account read holds the symbol
    and Robinhood doesn't know it.
    `get_selected_tax_lots` and `get_closed_tax_lots` raise `UnexpectedResponseError` for a lot
    of another account than the one read, or naming none. `lots` takes `TaxLotToSell` entries,
    a `TypedDict` exported from `greenrobin_stocks`. The library checks only the lots' form,
    not the lots against your position: read the order back with `get_stock_order_info` and
    its lots with `get_selected_tax_lots` to confirm which lots were sold.
  - `get_unified_transfers()`: every page of the unified transfer history (#49, #60).
  - `order_buy_option_market` and `order_sell_option_market`, good for the day by default, and
    `_by_id` twins of every single-leg option order method, which name the option by its id:
    `order_buy_option_limit_by_id`, `order_buy_option_market_by_id`,
    `order_buy_option_stop_limit_by_id`, `order_sell_option_limit_by_id`,
    `order_sell_option_market_by_id` and `order_sell_option_stop_limit_by_id`. An order by id
    that opens a position on an option that isn't active raises `InactiveOptionError` before it
    is sent; a close by id is sent, for Robinhood to accept or refuse. An order by contract
    finds active options only, so an option that isn't active raises `OptionNotFoundError`,
    whether the order opens or closes, and no order is sent (#74, #152).
  - `order_trailing_stop(symbol, quantity, side, trail_amount, *, trail_type, ...)`, with
    `trail_type` required.
  - `transfer_funds_between_accounts(amount, *, from_account_number, to_account_number)`: moves
    cash from one of the login's individual brokerage accounts to another and returns an
    `InternalTransfer`, Robinhood's reply with the transfer's `transfer_id`. Both accounts are
    required, and only individual brokerage accounts are accepted. A success reply whose
    `source` or `sink` `id` names an account other than the one sent, ignoring ASCII letter
    case, raises `UnexpectedResponseError`: the transfer may have been made. An `id` that isn't
    ASCII counts as another account. A $1 transfer was confirmed
    live on 2026-12-08: sent, read back, its state `completed`. Robinhood's answers to a failed
    transfer are not yet recorded ([limitations]).
- `account_number` on `build_holdings`, `deposit_funds_to_robinhood_account`,
  `download_all_documents`, `export_completed_option_orders`, `find_stock_orders`,
  `get_all_positions`, `get_day_trades`, `get_dividends`, `get_documents`, `get_events`,
  `get_historical_portfolio`, `get_total_dividends`, `order_buy_trailing_stop`,
  `order_sell_trailing_stop` and `withdraw_funds_to_bank_account`. Given none, each reads or acts
  on the default account, as the Breaking entries under Changed say. The two bank transfers accept
  only the default account's number.
- Every stock order method (`order_sell_tax_lot` included), option order and spread method, app
  crypto order method, `deposit_funds_to_robinhood_account` and `withdraw_funds_to_bank_account`
  take a keyword-only `ref_id`: a UUID in lower case with hyphens, as `str(uuid.uuid4())` writes
  it, sent as the order's or transfer's `ref_id`. Without one, the library draws one. Any other
  value raises `TypeError` or `ValueError` and nothing is sent (#243).
- `RequestFailedError.ref_id`: on an exception after which an order may have been placed or a
  bank deposit or withdrawal made, the `ref_id` its POST was sent with; `None` on every other
  `RequestFailedError`. Look the order or transfer up by it before sending it again, and don't
  rely on Robinhood deduplicating a resent or reused `ref_id` (#243).
- `BankTransfer.created_at`, when the transfer was created. The [error handling] guide's "When
  an order may have been placed" gives the steps to find a bank deposit or withdrawal after a
  failure: by its `ref_id`, or else by `ach_relationship`, `direction`, `amount` and
  `created_at` (#243).
- `Account.is_ira`: `True` for a Traditional or Roth IRA, `False` for any other account,
  `None` when Robinhood sends no type (#82).
- `account_number` on `StockOrder`, `Dividend`, `Document` and `OptionEvent`: the number of the
  account the record belongs to, so a read across several accounts can be split by account.
  On a read of given accounts or of the default one, it is the number as the account listing
  spells it. A stock order read without the listing (one order, or the order a placement or a
  cancel answers with) takes the number its `account` URL spells, and `None` when that URL
  names no account.
- The option methods (`get_chains`, `find_tradable_options`, `get_option_instrument_data`,
  `get_option_market_data` and the option order methods) accept the index options SPX, NDX,
  VIX, RUT and XSP (#83).
- Crypto historicals take `interval="minute"` (#74).
- An app crypto `symbol` (`get_crypto_info`, `get_crypto_id`, `get_crypto_quote`,
  `get_crypto_historicals` and every app crypto order method) may name the pair, its asset and
  quote codes joined by one `-` (`"DOGE-USD"`, the form of `CryptoCurrencyPair.symbol` and of
  the Crypto Trading API's symbols), as well as the asset (`"DOGE"`), in any case, surrounding
  spaces ignored. A pair no listed pair matches raises `UnknownCryptoPairError`.
- Futures and event contracts on both clients (#84). Built from public evidence. The futures
  contract, quote, account, position and order reads passed a live run on 2026-12-08, with no
  position or order open; the rest,
  the event-contract methods and `cancel_futures_order` included, is not yet confirmed against
  Robinhood ([limitations]).
  - Contracts and quotes: `get_futures_contract(symbol)`,
    `get_futures_contract_by_id(contract_id)`, `get_futures_contracts(*, contract_ids=None,
    product_ids=None)`, `get_futures_quote(symbol)`, `get_futures_quote_by_id(contract_id)`,
    `get_futures_quotes_by_id(contract_ids)`, `get_event_contract_quote_by_id(contract_id)` and
    `get_event_contract_quotes_by_id(contract_ids)`, with prices as `Decimal`.
    `get_futures_contracts` takes exactly one of its two filters. `UnknownContractError` tells
    a contract with no quote from a missing one: from `get_futures_quote`, its `contract_id` is
    set beside `symbol` when the contract exists but has no quote; from a quote read by id, its
    `__cause__` is the 404 when Robinhood answered 404, and absent when the answer held no
    quote. The batched quote reads give an `UnknownContract`, with `product` and
    `contract_id`, in the place of an id Robinhood leaves out or answers with `null`.
  - Futures account: `load_futures_profile()`, `get_all_futures_positions()`,
    `get_all_futures_orders()` and `get_futures_pnl()`.
  - Event-contract account: `load_event_contract_profile()`,
    `get_all_event_contract_positions()` and `get_all_event_contract_orders()`.
  - `cancel_futures_order(order_id)` cancels one order of the login's futures account.
  - These account methods and `cancel_futures_order` act on the login's one futures or
    event-contract account, and raise `MultipleProductAccountsError` when Robinhood lists several
    accounts of that product, sending nothing after the account read.
  - Not included: futures order placement, a futures cancel-all and an event-contract cancel.
  - The futures and event-contract models' fields are snake_case, read from Robinhood's
    camelCase keys, such as `FuturesOrder.order_id` from `orderId`; each field's docstring
    names its key.
- Quote streaming on both clients (#85), confirmed against Robinhood: 472 quote updates
  streamed on 2026-12-01 and 2026-12-08. `stream_quotes(input_symbols)` returns a
  `QuoteStream` on `Client`, or an `AsyncQuoteStream` on `AsyncClient`, that gives each update
  for those stock symbols as a `StockQuoteUpdate`, with `Decimal` prices, until `close()`
  (`aclose()` on `AsyncQuoteStream`) or the end of a `with` (`async with`) block. A
  share-class symbol such as `BRK.B` is subscribed as the stream spells it, `BRK/B`; its
  updates' `symbol` reads `BRK.B`, and `.raw["eventSymbol"]` keeps `BRK/B`. The stream never
  reconnects: after
  `QuoteStreamEndedError` (the stream ended) or `QuoteStreamTimeoutError` (150 seconds of
  silence), both `QuoteStreamError`, subscribe again.
  - Closing the client (`Client.close()`, `await AsyncClient.close()`, or leaving its `with` or
    `async with` block) closes every quote stream it opened, also when you passed
    `http_client`: the stream's loop ends without an exception, a read blocked on another
    thread included, and Robinhood gets a normal close. A `stream_quotes` call whose opening the
    close stops raises `ConnectionFailedError`. An `http_client` you passed stays open for you
    to close; closing it yourself, without the client's `close()`, can leave a `QuoteStream`
    read blocked.
  - A client garbage-collected with a quote stream still open emits a `ResourceWarning`, as an
    unclosed file does: close the client, or the stream, when you are done.
- The official Crypto Trading API on both clients (#86). Its requests are signed with API keys
  and need no app login. The holdings read, the account, pairs, prices and the library's placement
  were checked live against Robinhood. The order list, by-id read and cancel of one order were
  checked live through calls made directly to Robinhood's v2 endpoints. On 2026-12-08 a live run
  checked, through the library, its stop-loss orders in each time in force, their cancels, and
  the order list's `state` filter for `open` and `partially_filled`. The rest is built from
  Robinhood's published request and answer shapes ([limitations]).
  - Keys: `set_crypto_api_keys`, and `save_crypto_api_keys`/`load_crypto_api_keys` with a
    private key file (0600) beside the session file. A leading `~` or `~user` in their `path`
    names that home directory; one that can't be expanded (no home directory, or on POSIX an
    unknown user) raises `RuntimeError` before anything is read or written. The
    [authentication guide] says how to get the keys.
  - Account, trading pairs and holdings: `get_crypto_api_account`,
    `get_crypto_api_trading_pairs`, `get_crypto_api_trading_pairs_by_symbols` and
    `get_crypto_api_holdings`. The holdings read goes through the API's v2 endpoint, on the
    account the keys belong to.
  - Prices: `get_crypto_api_best_bid_ask` and `get_crypto_api_estimated_price`.
    `get_crypto_api_best_bid_ask` and `get_crypto_api_trading_pairs_by_symbols` send their
    symbols in requests of at most 100, one after another, since Robinhood refuses a best
    bid/ask request for more, and return one entry per distinct symbol, in the order first
    asked. They give an `UnknownSymbol` entry for each pair Robinhood doesn't list, and the
    other pairs' results, as every other read of several symbols does; best bid/ask also gives
    `UnknownSymbol` for a listed pair Robinhood won't quote. Robinhood refuses a whole request
    for such a pair, so the read asks again to find it: one more request per such pair for
    best bid/ask, a few more per pair for the trading pairs read. Any other refusal raises
    `RequestRefusedError` for the whole call.
  - Orders: `order_crypto_api_market`, `order_crypto_api_limit`, `order_crypto_api_stop_loss`
    and `order_crypto_api_stop_limit`. Market orders go by quantity, the others by quantity or
    dollar amount; for a dollar amount, Robinhood decides the quantity. The stop orders take
    `time_in_force` `"gtc"` (the default), `"gfd"`, `"gfw"` or `"gfm"`. An order is sent once.
    A failure after sending raises a `CryptoApiOrderSentError` carrying the `client_order_id`
    the order went with: look for that order before placing it again. Pass your own
    `client_order_id`, a UUID as `str(uuid.uuid4())` writes it, to know it whatever interrupts
    the call; any other string raises `ValueError` before anything is sent. A JSON success reply
    that can't be read as an order, or that names, on a field the request sent, a value other
    than the one sent, raises `CryptoApiOrderUnexpectedResponseError` with the message form `the
    reply can't be read as an order (<reason>); the order may have been placed`; for a field that
    differs, the reason names the field, not the values. A success reply that isn't JSON raises
    it too, its message ending `body is not JSON; the order may have been placed`. A field the
    reply leaves out isn't compared, ids and words compare without regard to letter case, and
    numbers by value, so `"0.10"` and `0.1` are the same price.
  - Order list and cancels: `get_all_crypto_api_orders`, `get_all_open_crypto_api_orders`,
    `get_crypto_api_order_info`, `cancel_crypto_api_order` and `cancel_all_crypto_api_orders`.
    They read and cancel through the API's v2 order endpoints, which also list the orders placed
    in the Robinhood app or through the library's other crypto order methods:
    `cancel_all_crypto_api_orders` tries to cancel those too. Cancel-all goes on after a failed
    cancel and raises `CancelAllError` when any open order was not cancelled; [Error handling]
    gives the cases that stop it. `get_all_open_crypto_api_orders` asks for a first page of 100
    orders through `limit` (a size unmeasured live), and follows Robinhood's `next` links for
    the pages after it; when Robinhood refuses that `limit` with 400 or 422, the first page is
    sent again once without it and the history is read at Robinhood's default page size, as
    `cancel_all_crypto_api_orders` reads it. `cancel_crypto_api_order` returns the order, whatever
    the letter case of the id in Robinhood's reply, or `None` for a 2xx JSON string, as v2
    answers; a 2xx `text/plain` reply raises `UnexpectedResponseError`, since the cancel may have
    been accepted, and counts as a failed cancel in `cancel_all_crypto_api_orders`.
  - Placement, the account, the trading pairs and the prices go through the API's v1 endpoints.
    v2's fee-tier orders and its exchange prices have no method of their own: reach them with the
    raw requests below ([limitations]).
  - Raw requests: `get_crypto_api_raw(path)` and `post_crypto_api_raw(path, *, json=None)` send a
    signed GET or POST to any official API path, the POST's `json` holding any mapping and any
    sequence other than text or bytes, and return the decoded JSON, or `None` for a
    `text/plain` reply to a POST, for the endpoints the library doesn't wrap. The path must
    start `/api/` and hold only ASCII letters, digits, `-`, `.`, `_`, `~` and `/` before its `?`,
    with no `.` or `..` segment, so a path with a percent-encoded character there is refused. A
    raw POST can place or cancel a real order; it is sent once, and a failure after it may have
    reached Robinhood carries a note saying so ([limitations] lists what of the raw POST is
    unchecked live).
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
- The package ships type information (`py.typed`), so type checkers read its annotations. A
  read's choice argument, such as `span` or `option_type`, is annotated with a `Literal` of
  the values it takes, so a type checker flags a plain `str` variable passed to it: annotate
  the variable with the method's `Literal`. An order method's choice argument takes any `str`.
- Every exported class names `greenrobin_stocks` as its module: tracebacks print
  `greenrobin_stocks.UnreadableFieldError`, and a pickled model or exception records
  `greenrobin_stocks.<Name>`. The constructors of the exported exceptions, models and streams
  are private, and a release may change how it builds them; `UnknownSymbol`, `NoPrice` and
  `UnknownContract` keep public constructors, for test doubles.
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
  a float, totals the library computes, such as `get_total_dividends`, included. A watchlist
  item's `volume` (`WatchlistItem.volume`, from `get_watchlist_by_name`) is a `Decimal`, as its
  `average_volume` is, since an item that isn't a stock may have a fractional volume. Dates,
  timestamps and booleans read as `datetime.date`, aware `datetime.datetime` and `bool`. A
  value the library can't read raises `UnreadableFieldError` naming the model and the field,
  which it also holds as `model` (such as `"StockOrder"`) and `path` (such as
  `"executions[1].price"`, or `None` when the record itself isn't a JSON object).
- Breaking: every failure raises instead of returning `None`, `[None]`, a partial list or
  Robinhood's rejection body (#6, #65). A failed request, or an answer the call can't use as a
  whole, raises a `RequestFailedError`: `RequestRefusedError` for a status outside 200 to 299,
  with Robinhood's `status` and `body`; `UnexpectedResponseError` for a 2xx answer the call
  can't use; `RequestTimeoutError`; or `ConnectionFailedError`. A read over several pages returns
  every page or raises. `IncompleteResponseError` and `UnreadableFieldError` mean Robinhood's
  data changed shape: retrying won't help, so report it. A bug in the library's own reading of
  a value raises the exception it hit, such as `AttributeError` or `KeyError`, not
  `UnreadableFieldError`. Catch `GreenrobinStocksError` for every error the library defines.
  [Error handling] says what each one means and what to do.
- Breaking: an order, transfer, cancel or other POST, PATCH or DELETE is sent once, never again
  after a timeout, a dropped connection or an error status; the one resend is after a 401 that
  renewed the session (#45). When a stock, option or crypto order method raises a
  `RequestFailedError` that isn't a `RequestRefusedError`, or a `RequestRefusedError` whose `status`
  is a 408, a 409 or a status that isn't a 4xx, the order may have been placed: read the open
  orders and the recent order history (`get_all_stock_orders` or `get_all_option_orders`, called
  with the `account_number` the order was placed with, or `get_all_crypto_orders`) before placing it
  again, since an order that filled is no longer open. For a deposit or withdrawal, read the bank
  transfers. A failure after the request was sent, a 408 or 409 included, says so in a note
  (`__notes__`, printed with the traceback) or in its message; any other 4xx refusal doesn't. An
  order's or a bank deposit's or withdrawal's note, and the message of an
  `UnexpectedResponseError` for its success reply that can't be read, end with the `ref_id` sent:
  "...; its ref_id is <ref_id>" (#243). The migration guide's rule [look before sending an order
  or transfer again] gives the check as code.
- Breaking: a call that looks up what you name raises when nothing matches: `UnknownSymbolError`
  for a symbol, `OptionNotFoundError` or `AmbiguousOptionError` for an option,
  `NoTradableChainError` for a symbol without an option chain, `UnknownCryptoPairError`,
  `UnknownMarketError`, `UnknownWatchlistError` or `AmbiguousWatchlistError`.
  `OptionNotFoundError` and `AmbiguousOptionError` hold the contract asked, its `expiration_date`
  a `datetime.date`, and `AmbiguousOptionError` names its candidates in `candidate_ids` and their
  chain symbols in `candidate_symbols`. A read for several symbols gives an `UnknownSymbol` entry
  in the place of each symbol Robinhood doesn't know, in the order asked, instead of dropping it.
  The `find_options_*` methods give a `NoTradableChain` entry, an exported marker naming the
  ticker, in the place of a ticker with no tradable option chain, and return the other tickers'
  results; their return type includes `NoTradableChain`. `get_option_market_data` raises
  `NoTradableChainError` for such a ticker. A search that filters, such as the `find_options_*`
  methods, returns `[]` when nothing matches.
- Breaking: arguments are checked before anything is sent. A number sent to Robinhood (a
  price, quantity, amount, strike or trail) takes a `Decimal`, a `str` or an `int`; a `float`
  or a `bool` raises `TypeError` saying how to pass it, and zero or a negative number raises
  `ValueError` (#44). A price or quantity off the increment Robinhood accepts is refused, never
  rounded. A malformed symbol, id, date, account number or choice raises `TypeError` or
  `ValueError` naming the argument. `with_dividends` of `build_holdings` and
  `build_all_holdings`, and `include_extended_hours` of `get_latest_price`, take a `bool` only:
  another value, `0`, `1` and `None` included, raises `TypeError`, such as "with_dividends must
  be a bool, not str", so `"false"` no longer counts as true. A malformed order id raises
  `TypeError` naming its type, such as "order_id must be a str, not int", or `ValueError`
  "order_id must be one or more ASCII letters, digits or '-'", neither holding the id. Every
  argument refusal of `find_tradable_options`, `get_option_instrument_data`,
  `get_option_market_data`, `get_option_historicals` and the `find_options_*` methods leads with
  the method's name, such as `find_options_by_strike(): strike_price is required, not None`.
  Their `strike_price` at or below zero is refused too, with `find_options_by_strike():
  strike_price must be greater than zero, not 0`; 3.4.0 sent such a strike in the option search.
  `profit_floor` and `profit_ceiling` of `find_options_by_specific_profitability` are fractions
  from 0 to 1, as `OptionQuote.chance_of_profit_long` and `chance_of_profit_short` are, so write
  `0.2`, not `20`. A bound outside that range raises `ValueError` naming it, where 3.4.0 sent
  every request and returned `[]`, or kept every option. `get_instrument_by_url`,
  `get_name_by_url` and `get_symbol_by_url` take only an https instrument URL on a Robinhood
  host, and `download_document` only an https URL on `robinhood.com` or a subdomain.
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
  verification isn't completed in time, or another `RequestFailedError`. A `username`,
  `password` or `gr_token` that isn't a `str` or `None`, or a `force_sms` that isn't a `bool`,
  raises `TypeError` naming it before anything is sent or asked, and leaves the client's login
  as it was. The verification is an approval in the Robinhood app, then an SMS code when no
  approval comes within 120 seconds; `force_sms=True` asks for the code from the start.
  `logout()` sends nothing, keeps the session file, and raises `LoginRequiredError` when the
  client isn't logged in.
- Breaking: the session file is JSON, `robinhood<session_name>.session.json` in
  `session_dir`, the directory 3.4.0's `pickle_path` named (`~/.tokens` by default) (#67, #228).
  An old `robinhood*.pickle` file is ignored, so the first login after upgrading is a full one;
  you can delete the old file. The file records
  the username of the full login that wrote it: `login()` given a username raises
  `SessionUsernameMismatchError` when the file records another username or none, such as a file
  `login_with_tokens` wrote, before sending anything; 3.4.0 reused the stored session whatever
  the username. Give each account's client its own `session_name` or `session_dir`. A client
  with `store_session=False` keeps its session in memory and leaves any session file as it is,
  where 3.4.0's `login(store_session=False)` deleted it. The [authentication guide] gives the
  rest of the session file's rules.
- Breaking: a `session_name` holding `/`, `..` or the system's path separator (`\` on Windows)
  raises `ValueError` when the client is built, before any file is touched: it is part of the
  session file's name, not a path, so keep the directory in `session_dir`. 3.4.0 joined such a
  `pickle_name` into the file's path.
- Breaking: a leading `~` or `~user` in `session_dir` names that home directory, where 3.4.0's
  `pickle_path` named a `~` directory in the working directory. A `pickle_path` starting with
  `~` passed on as `session_dir` therefore names another directory: a session file under the
  old `./~` is not read, and the next login is a full one. That old file holds the account's
  tokens: delete it. A `~` or `~user` that can't be expanded (no home directory, or on POSIX an
  unknown user) raises `RuntimeError` when the client is built (#229).
- Breaking: every method that takes `account_number`, given none, reads or acts on the default
  account, the account Robinhood marks as the default (#38). `build_account_summary` and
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
- Breaking: `build_holdings` returns a dict of `StockHolding` models keyed by symbol, with
  unrounded `Decimal` values (#89). A delisted stock is kept, with `instrument_state`
  `"inactive"` and no market values, instead of being dropped. Open positions that name one
  instrument more than once raise `UnexpectedResponseError`. `percent_change` and
  `intraday_percent_change` are `None` instead of `0.00` when `average_buy_price`, or the
  average price paid today, is `0`.
- Breaking: `load_account_profile` and `load_portfolio_profile` return one `Account` or
  `Portfolio`; list every account with `get_all_accounts()` where you passed `dataType`.
  `get_total_dividends` counts paid and reinvested dividends only.
  `get_dividends_by_instrument` takes the `Dividend` models `get_dividends` returns and sends
  no request; its `instrument` must be an https instrument URL on a Robinhood host
  (`/instruments/<id>/`), or it raises `TypeError` or `ValueError`. The investment profile's
  net-worth and income ranges are text, as sent.
- Breaking: the `total_dividend` key of `build_holdings(with_dividends=True)` and
  `get_dividends_by_instrument` is `first_dividend_amount`, on `StockHolding` and
  `DividendSummary`. It holds the amount of the stock's first listed dividend, never a total;
  the total of the paid and reinvested dividends is `amount_paid_to_date`. Read
  `first_dividend_amount` where you read `total_dividend`, or `amount_paid_to_date` where you
  meant the total (#227).
- Breaking: `load_unified_account(*, account_number=None)`, 3.4.0's `load_phoenix_account`, reads
  Robinhood's bonfire `accounts/unified/` instead of phoenix.robinhood.com, which no longer
  answers, and returns one account's `UnifiedAccount`, the default account's when no number is
  given, instead of the answer's dictionaries (#51). Its money figures are `Money` models whose
  `amount` is a `Decimal`, and its `equities`, `crypto` and `margin_health` are
  `UnifiedAccountEquities`, `UnifiedAccountCrypto` and `UnifiedAccountMarginHealth`.
- Breaking: `get_all_open_stock_orders` and `get_all_open_option_orders` read only the orders
  updated in the last 365 days instead of every order the account ever placed (#72).
- Breaking: the cancel-alls (`cancel_all_stock_orders`, `cancel_all_option_orders` and
  `cancel_all_crypto_orders`) read the whole order history and try to cancel every open order,
  even after a cancel raises `RequestFailedError`. When a cancel failed or an open order
  couldn't be cancelled, they raise `CancelAllError`, naming the ids cancelled
  (`cancelled_ids`) and failed (`failed_ids`) and counting the open orders left
  (`uncancelled`): cancel those in the Robinhood app. When no cancel failed, its `body` holds
  the records of the open orders left. Given no `account_number`,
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
  or one naming none. `get_dividends`, `get_total_dividends` and `build_account_summary`, and
  `build_holdings` and `build_all_holdings` with `with_dividends=True`, raise it for a dividend of
  another account, or one naming none. `get_day_trades` and `get_historical_portfolio` raise it
  when the record they read names another account than the one read, or none.
  `load_portfolio_profile`, `build_account_summary`, `build_holdings` and `build_all_holdings`
  raise it when the portfolio they read for an account names another account, or none. Each
  request's records are checked against the accounts that request named, so a request answered
  with another asked account's records raises too. `get_documents` and `download_all_documents`
  raise it for a document whose `account` isn't empty and isn't an account URL. An `account` URL's
  account segment is read as sent, without percent-decoding: a segment that is percent-encoded
  (`12%33`) or holds anything but ASCII letters and digits (`123;x`) names no account.
- Breaking: the stock and option order CSVs (`export_completed_stock_orders`,
  `export_completed_option_orders`) end with an `account_number` column.
- Breaking: the order CSVs hold different rows and fee cells. `export_completed_option_orders`
  writes every order with fills that can no longer be cancelled, whatever its `state`, such as
  one cancelled after part of it filled, one row per leg; 3.4.0 wrote `filled` orders only. In
  `export_completed_stock_orders`, a cancelled order's `fees` is on its first fill row and `0`
  on each later one, so the column sums to the orders' fees; 3.4.0 repeated the order's fee on
  every fill row. In `export_completed_crypto_orders`, an empty `fees` list is written `0.0`, as
  an absent one already was, where 3.4.0 wrote `[]`; a `fees` list that isn't empty raises
  `UnreadableFieldError`, and no file is written. To total the fees, sum the `fees` column
  (#233).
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
  2 from $1 up, on the instrument's tick (#80). `order_buy_fractional_by_price` and
  `order_sell_fractional_by_price` send Robinhood's dollar-based market order: the amount, at
  least $1 and in whole cents, as given, with no quantity, price or collar, where 3.4.0 sent a
  quantity computed from the quote. Robinhood sizes the order when it executes, so read the
  order (`get_stock_order_info`) for the quantity filled; a sale's proceeds can come out
  slightly under the amount. A market buy or a trailing stop whose quote lacks the price it is
  computed from raises `IncompleteResponseError` before any order is sent.
- Breaking: `order_buy_trailing_stop` and `order_sell_trailing_stop` require `trail_type`,
  keyword-only: `"percentage"` for a trail of `trail_amount` percent of the price, `"amount"`
  for a trail in dollars. 3.4.0 defaulted it to `"percentage"`, so
  `order_sell_trailing_stop("AAPL", 10, 5)` placed a 5% trail, not a $5 one. A call without it
  raises `TypeError` before anything is sent; pass `trail_type="percentage"` to keep 3.4.0's
  trail.
- Breaking: single-leg option orders take the symbol first:
  `order_buy_option_limit(symbol, quantity, position_effect, price, *, expiration_date,
  strike, option_type, account_number=None, time_in_force="gfd", ref_id=None)`, and the same
  order for
  `order_sell_option_limit` and, with `limit_price` and `stop_price` in place of `price`, the
  stop-limit methods. The direction follows the side: a buy is sent as a debit and a sell as a
  credit. `option_type` is required, `"call"` or `"put"`; `"both"` is gone. A fractional or
  non-positive number of contracts, a price finer than a cent or off the option's tick, and a
  strike at or below zero, here or on a spread leg, are refused before any order is sent.
- Breaking: option spreads take `symbol, quantity, direction, price` (`symbol, quantity,
  price` for the credit and debit spreads), with `spread` keyword-only. A leg's keys are
  `expiration_date`, `strike`, `option_type`, `effect`, `action` and `ratio_quantity`, or
  `option_id` in place of the contract; `expirationDate` and `optionType` are refused. An
  `option_id` on an opening leg must name an active option, or `InactiveOptionError` is raised
  and no order is sent. A leg's `option_id` must name an option on the chain a leg by contract
  is searched on: its `chain_id` equal, letter case aside, to the `tradable_chain_id` of the
  symbol's instrument, or for an index to one of the chains the index lists. A leg off that
  chain, or with no `chain_id`, raises `ValueError` naming the leg, with no account read and no
  order sent. A spread on a symbol with no tradable option chain raises `NoTradableChainError`,
  whether its legs are named by `option_id` or by contract, with no account read and no order
  sent. A refusal of a leg names it by its position, such as `spread[1].option_id`. The net
  price must be a positive whole number of cents and, at any price, a multiple of the
  multi-leg tick (`min_ticks_multileg`) of each chain its legs sit on, not of the legs' own
  ticks (a chain giving no tick at that price is left out, and with none giving one, whole
  cents is the whole rule). An off-tick price raises `ValueError`, with no account read and no
  order sent; 3.4.0 sent the price as given. Every spread reads its chains after the legs'
  lookups and before the account read: for an index, its record and each chain it lists; for a
  stock, its instrument and its chain. Price a spread on the chain's multi-leg tick (#151).
- Breaking: an option order or spread leg that opens a position, by contract or by id, raises
  `ValueError` when its option's `tradability` isn't `"tradable"`, after the option's lookup and
  before the account read, so no order is sent; 3.4.0 sent it. A record with no `tradability`
  raises `IncompleteResponseError`. A closing order is never refused on its option's
  tradability.
- Breaking: `order_crypto(symbol, quantity_or_price, side, *, amount_in, limit_price,
  time_in_force, ref_id)` takes `side` after the amount, so a 3.4.0 positional call fails instead of
  placing another order.
- Breaking: crypto orders. A login with no crypto account raises `NoCryptoAccountError` and
  sends no order (#90). A limit price or quantity off the pair's increments raises `ValueError`
  instead of being rounded (#70). A `time_in_force` other than `"gtc"` raises `ValueError`
  before any request, where 3.4.0 sent it as given. A crypto order-placement method returns a
  `CryptoOrder`, never `None`: a success reply with no body raises `UnexpectedResponseError`,
  as for stock and option orders, since the order may have been placed. An order is placed on
  the one pair quoted in USD among the pairs its `symbol` names, where 3.4.0 took the first
  pair whose asset code matched; a pair `symbol` quoted in another currency, such as
  `"DOGE-EUR"`, raises `ValueError` before anything is sent. A market order's by-dollar
  quantity is worked out from the ask (buy) or bid (sell) and rounded up to the pair's quantity
  step, on sells too, so a by-dollar sell may ask for a little more than you hold. A pair or
  quote that can't place the order raises `UnusableCryptoDataError` before any order is sent,
  as does a symbol whose pairs hold none quoted in USD, or more than one. The
  `order_crypto_api_` methods raise it too, after the pair read, for a trading pair whose
  `asset_increment` or `quote_increment` is absent, zero or negative. `load_crypto_profile`
  returns `None` for a login with no crypto account. Crypto symbols match without regard to case
  or surrounding spaces, and `UnknownCryptoPairError` and the "has no id"
  `IncompleteResponseError` name the symbol trimmed and upper-cased (`"BTC"` for `" btc "`),
  except from the `order_crypto_api_` methods, which name it as given.
- Breaking: deposits and withdrawals take an amount greater than zero with at most two decimal
  places as written (`"10.500"` is refused), and `ach_relationship` must be a linked bank account's
  URL (`https://api.robinhood.com/ach/relationships/<id>/`); a bare id raises `ValueError`. They
  return a `BankTransfer`, never `None`: a success reply with no body raises
  `UnexpectedResponseError`, since the transfer may have been made. After a failure that isn't a
  `RequestRefusedError`, or a `RequestRefusedError` whose `status` is a 408, a 409 or a status
  that isn't a 4xx, the transfer may have been made: read the bank transfers before trying again.
  After such a failure of `unlink_bank_account`, read the linked bank accounts.
- Breaking: `get_bank_transfers(direction="received")` takes `direction` by keyword, and any
  `str` but `"received"` raises `ValueError`, and a value that is neither `None` nor a `str`
  `TypeError`, instead of reading the other list.
- Breaking: `get_stock_historicals` returns one `StockHistoricalSeries` per symbol, its bars in
  `.historicals`, instead of one flat list of bars; `[bar for entry in result for bar in
  entry.historicals]` gives the old shape once the `UnknownSymbol` entries are filtered out. An
  interval, span or bounds outside the accepted values raises `ValueError` before any request,
  and one that isn't a `str` `TypeError`, here and in `get_crypto_historicals` and
  `get_option_historicals`. `get_option_historicals` also refuses `bounds="trading"` with a
  `span` other than `"day"`, before the option is looked up.
- Breaking: `get_historical_portfolio` reads Robinhood's portfolio performance chart. Its `span`
  adds `ytd`, and a span outside `day`, `week`, `month`, `3month`, `ytd`, `year` and `all`,
  `5year` included, raises `ValueError` before any request, and one that isn't a `str`
  `TypeError`. Its series holds `points`, each a
  `PortfolioHistoricalPoint`, in place of `equity_historicals`. In the reads so far, its `day`
  and `week` histories held points outside regular hours, overnight included. A given
  `account_number` that isn't one of the login's accounts raises `ValueError` before the chart
  is read. The migration guide's rule [read the portfolio history from its points] maps the
  3.4.0 keys and says how to keep regular hours.
- Breaking: `get_option_market_data` returns a flat list of `OptionQuote` instead of a list of
  lists, and `get_option_market_data_by_id` one `OptionQuote`. The `find_options_*` methods
  return a `QuotedOption` for each option found, with `.option`, `.quote` and `.raw`; `.quote`
  is `None` for an option Robinhood has no market data for yet, and `get_option_market_data`
  and `get_option_market_data_by_id` raise `OptionNotFoundError` for such an option, its message
  saying whether the market-data answer left the option out or held `null` for it.
  `QuotedOption.raw` keeps the two payloads apart where 3.4.0 merged the market data over the
  option record: `raw["option"]` is the option record and `raw["quote"]` its market-data entry,
  or `None` with no quote, so a key both carry, such as `state`, keeps each value. Read
  `raw["quote"]["ask_price"]` where you read a 3.4.0 result's `["ask_price"]`. A
  `QuotedOption` can be pickled and deep-copied, with or without a quote.
  `find_options_by_specific_profitability` types its keywords as `ProfitabilityKeywords`, a
  `TypedDict` exported from `greenrobin_stocks`.
- Breaking: `find_stock_orders` refuses a keyword that isn't a field of `StockOrder` or
  `symbol` with `ValueError` before sending, and compares number fields as numbers. A field
  that holds a list or a nested record, such as `executions`, takes only `None`; any other
  value raises `TypeError`. `find_stock_orders` types its keywords as `StockOrderFilters`, a
  `TypedDict` exported from `greenrobin_stocks`.
- Breaking: `get_all_watchlists()` returns a list of `Watchlist` models; drop the
  `["results"]`. `get_watchlist_by_name(name)` requires `name` and returns `WatchlistItem`
  models. `post_symbols_to_watchlist` and `delete_symbols_from_watchlist` require `name` too,
  by keyword, where 3.4.0 defaulted it to `"My First List"`. For an options watchlist,
  `get_watchlist_by_name` and both symbol edits raise `WatchlistKindError` after reading the
  lists, before the items are read or any symbol is posted. Before anything is posted,
  `post_symbols_to_watchlist` raises `UnknownSymbolsError` naming each symbol Robinhood doesn't
  know, and `delete_symbols_from_watchlist` raises `SymbolsNotInWatchlistError`, not an
  `UnknownSymbolError`, naming each symbol the list doesn't hold.
  `delete_symbols_from_watchlist` finds the symbols among the list's own items, so a delisted
  ticker's can be removed, and removes every item the list holds under each symbol. They send
  one request per symbol added or item removed: a failed one raises, the edits before it stay,
  and the rest aren't sent. When an earlier request of the call was answered, the error
  carries a note naming the symbols already added or removed.
- Breaking: `download_document` saves `<file_name>.pdf` inside `dir_path`, and
  `download_all_documents` saves `<date>-<type>-<id>.pdf` there; both return the saved files'
  absolute `pathlib.Path`s. The CSV exports return the
  absolute path of the file they wrote: a given `file_name` under `dir_path`, its last suffix
  replaced by `.csv` (#22), or by default `<kind>_orders_<Mon-DD-YYYY>.csv` there. `dir_path`,
  and any folder in `file_name`, must exist, or the export raises `FileNotFoundError` before
  any request. A failed read or download raises; files saved before it stay.
- Breaking: a download's or an export's `file_name` with a root, a drive or a `..` part, or
  that names no file (`"."`, `".."` or one ending in a separator), raises `ValueError` before
  anything is sent; 3.4.0
  wrote an export to an absolute `file_name` as given. So does a NUL character in `dir_path` or
  `file_name`. An empty `dir_path`, or a download's empty `file_name`, raises `ValueError` too:
  pass `"."` where an export's `dir_path` was `""`, and leave out a download's `dirpath` or
  `name` where it was `""`.
- Breaking: a CSV export or a download needs permission to create a file in its folder, since
  it writes the new file beside the old one and renames it over it. A file you can write, in a
  folder that refuses new files, raises `PermissionError` and keeps its previous content, where
  3.4.0 rewrote it. A hard link to the old file keeps the old content, and the new file belongs
  to the user writing it: only the old file's permission bits are copied.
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
  - `get_notifications` to `get_notification_devices`, which returns the devices registered for
    push notifications (#230).
  - `load_phoenix_account` to `load_unified_account` (#230).
  - `build_user_profile` to `build_account_summary`, which returns one account's
    `AccountSummary` (#230).
  - `get_crypto_quote_from_id` to `get_crypto_quote_by_id`.
  - `download_document`'s `name` and `dirpath` to `file_name` and `dir_path`, and
    `download_all_documents`' `dirpath` to `dir_path`, the names the CSV exports use.
  - Every camelCase parameter not listed under Removed to snake_case, such as `inputSymbols` to
    `input_symbols` and `timeInForce` to `time_in_force`.
  - Each parameter named `id` to the id it takes: `bank_id` (`get_bank_account_info`,
    `unlink_bank_account`), `crypto_id` (`get_crypto_quote_from_id`) and `option_id`
    (`get_option_instrument_data_by_id`, `get_option_market_data_by_id`).
  - `login`'s `expiresIn`, `scope`, `store_session`, `pickle_path` and `pickle_name` are
    client settings: `Client(expires_in=..., scope=..., store_session=...,
    session_dir=..., session_name=...)`, the same on `AsyncClient`. `session_dir` is the
    directory, as `pickle_path` was (#228).
- Breaking: every parameter with a default is keyword-only, except `login`'s `username` and
  `password`, and so are `expiration_date`, `strike` and `option_type` of the single-leg option
  order methods, `trail_type` of the trailing stops and `spread` of the spread methods. A
  positional call raises `TypeError`: pass these by name.
- Breaking: a choice argument that isn't a `str`, `None` included, raises `TypeError` before
  any request. That holds for an order method's choices (`side`, `time_in_force`,
  `market_hours`, `trail_type`, `amount_in` and the like) and for the reads' `interval`, `span`
  and `bounds` of the historicals, `span` of `get_historical_portfolio` and `type_profit` of
  `find_options_by_specific_profitability`. `direction` of `get_bank_transfers` and
  `price_type` of `get_latest_price` take `None`, their default, and raise `TypeError` for any
  other value that isn't a `str`. A `str` an order method doesn't take raises `ValueError`
  listing the values it takes. A choice is matched by its text: a `str` subclass's own equality
  isn't used.
- Breaking: an order lookup (`get_stock_order_info`, `get_option_order_info`,
  `get_crypto_order_info`, `get_crypto_api_order_info`) whose 2xx answer is an object with no
  `id` raises `UnexpectedResponseError`, carrying the answer as `body`, where 3.4.0 returned the
  answer as it came.
- Nothing is cached between calls: instrument, quote and crypto pair lookups ask Robinhood each
  time.
- Every request carries the User-Agent `greenrobin-stocks/<version>`, and a Content-Type only
  when it has a body (#52, #58).
- `download_all_documents` raises `UnexpectedResponseError` before any download when a
  document's `download_url` is not an https URL on `robinhood.com` or a subdomain, or its
  `type`, part of the file's name, holds anything but ASCII letters, digits, `_` and `-`.
- Batched reads split at the limits Robinhood accepts, so they send one request per batch: 17
  options per option market data request (#71), 75 ids per instruments request, 100 symbols per
  fundamentals request, 500 per quotes request and 75 per historicals request.
  `get_instruments_by_symbols` sends its symbols in `instruments/?symbols=` requests of at most
  2, one after another, where 3.4.0 sent one `instruments/?symbol=` request per symbol.
- `find_tradable_options` returns only the options of the expiration date, strike and type you
  give, as the `find_options_*` methods do. It and the `find_options_*` methods return only the
  options Robinhood answers as `"active"` on the chain searched, an index option answered under
  two chains once, under its own; read another option by id with
  `get_option_instrument_data_by_id`. `find_tradable_options` doesn't need a logged-in client,
  as `get_chains` and `get_option_instrument_data` don't; the `find_options_*` methods do.
- `get_latest_price` returns the last non-regular-hours trade only when it is later than the
  last trade or there is no last trade. With `include_extended_hours=False`, it returns the
  last trade (#74). `StockHolding.price` follows the same rule, and both take
  `last_extended_hours_trade_price`, which carries no time, only when the quote has neither a
  last trade nor a non-regular-hours trade; 3.4.0 took it whenever it was present, over a later
  last trade.
- The package is marked `Development Status :: 4 - Beta`: 4.0.0 is a rewrite not yet hardened
  by time in use.
- The package metadata lists its author, Jonathan Carter, and its maintainer, Jartan LLC (#57),
  and describes it as an unofficial client of Robinhood's private API (#53) and of its official
  Crypto Trading API (#86).
- A redirect that would carry a POST, PATCH or DELETE, with its body, to a URL other than an
  `https` Robinhood host raises `RequestRefusedError` with the redirect's status, and nothing is
  sent to that URL: a 307 or 308, or a 301 to a PATCH or DELETE (httpx2 turns a POST answered
  301, and any request answered 302 or 303, into a GET). Every other redirect is followed,
  except by the official Crypto Trading API and the `stream_quotes` opening, which follow none:
  on the official API a redirect raises `RequestRefusedError`.
- A paged read follows a `next` link only to an `https` URL on `robinhood.com` or a subdomain,
  on the default port, and a read of the official Crypto Trading API only to one under
  `https://trading.robinhood.com/api/`; any other `next` link raises `UnexpectedResponseError`,
  and nothing is sent to it. 3.4.0 followed every `next` link. The same holds for the links
  other reads follow: `get_market_today_hours`, `get_market_next_open_hours` and
  `get_market_next_open_hours_after_date` raise it for a `todays_hours` or `next_open_hours`
  link that doesn't parse or isn't `https` on `robinhood.com` or a subdomain, and
  `export_completed_stock_orders` for an order whose `instrument` link isn't an `https`
  instrument URL on a Robinhood host. Wherever a Robinhood URL is required, one naming a port
  other than `:443` is refused, as a URL off Robinhood is.
- A success reply to a stock, option or crypto order's POST, a cancel's, a bank transfer's, an
  unlink's, an internal transfer's or a watchlist creation's that can't be read as its record
  raises `UnexpectedResponseError` with one message form: `the reply can't be read as <record>
  (<reason>); <what may have happened>`. For a cancel, the message says to read the order back
  before cancelling it again, and for a watchlist creation to read the lists before creating it
  again. Its `body` is the reply as received, `None` for a reply with no body. A body that isn't
  JSON raises it with a message ending `body is not JSON` instead.
- A single cancel's `RequestFailedError` (`cancel_stock_order`, `cancel_option_order`,
  `cancel_crypto_order`, `cancel_futures_order` and `cancel_crypto_api_order`) for a POST
  Robinhood may have acted on (a 5xx, a 3xx redirect left unfollowed, a timeout, a connection
  dropped after sending, a 408 or a 409) carries a note that the cancel may have been accepted,
  so read the order back before cancelling it again, as an order placement's failure carries its
  own. Any other 4xx refusal, or a failure before the POST was sent, carries none, and so do the
  cancels a cancel-all sends (#244).
- A bank deposit or withdrawal whose success reply names an account other than the default
  raises `UnexpectedResponseError`, saying in its message that the transfer may have been made;
  the message names no account. The reply's `account_id` and the account segment of its
  `account` URL, read as sent, are compared with the default account's number, ignoring ASCII
  letter case; a value that isn't a string or isn't ASCII, or an account segment that isn't that
  number as written (a percent-encoded one, or one holding a `;`), counts as another account,
  and a reply naming no account returns its `BankTransfer`.
- A stock or option order, spreads and tax-lot sells included, names its account by the URL
  the account listing gives it, and raises `UnreadableFieldError` naming `Account.url`, with no
  order sent, when that URL doesn't name the account's number. 3.4.0 sent the order naming
  whichever account the URL named.
- Loading a session file or a Crypto Trading API key file that group or others can read, or
  that isn't owned by the user the process runs as, logs a WARNING naming the file and the fix,
  `chmod 600`, and still loads it. Windows, which has no POSIX file modes, gets no check.
- An exception that stops a cancel-all (`cancel_all_stock_orders`, `cancel_all_option_orders`,
  `cancel_all_crypto_orders` and `cancel_all_crypto_api_orders`) once it has tried a cancel
  carries a note: what stopped it, the orders cancelled, failed and not attempted, then to run
  the cancel-all again or which read shows the orders left. A `KeyboardInterrupt` or a task
  cancellation that stops one after it has tried a cancel carries the note too, and propagates
  unchanged. For the stock and option cancel-alls, the note adds that `get_all_stock_orders` and
  `get_all_option_orders` raise `UnreadableFieldError` if any order in the history can't be read,
  and that running the cancel-all again still works then.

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
  - `creditOrDebit`, from the single-leg option order methods: a buy is sent as a debit and a
    sell as a credit.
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
  secret, device token or request or response body. In a logged URL, and in a request
  exception's `url` and message, a path segment holding a digit, such as an account number or
  an order id, reads `{id}`, except the library's endpoint words `v1`, `v2`, `sp500` and
  `oauth2`. 3.4.0 printed account numbers, session headers and response bodies (#9)
- `order_option_credit_spread` and `order_option_debit_spread` use the `time_in_force` and
  `account_number` you pass. Before, they looked up account `gtc` and sent no time in force
  (#13)
- `login` raises `RequestRefusedError` with Robinhood's status and body when Robinhood refuses
  the login with a reply that isn't JSON. Before, it raised `UnboundLocalError` (#16)
- `download_document` saves `<file_name>.pdf` inside `dir_path`, and `download_all_documents`
  saves its files there too. Before, a statement was saved as `<name> .pdf`, and a
  `dirpath` without a trailing separator became part of the file name (#17, #92)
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
- A crypto market order is sent at the ask plus 1% (buy) or the bid less 5% (sell), the collar
  Robinhood documents for crypto market orders, rounded down (buy) or up (sell) to the pair's
  price increment. Where the increment is too coarse to put a price between the quote and its
  collar, a buy is sent at the ask rounded up and a sell at the bid rounded down, which can be
  further from the quote than 1% or 5%. Robinhood takes the price sent as the order's limit.
  Before, the price was the ask or bid with no collar, so Robinhood refused the order ("the ask
  price has risen by more than 1 percent since submission", or the bid "has fallen by more than
  5 percent") whenever the price moved against it before it filled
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
- `export_completed_stock_orders`, `export_completed_option_orders`,
  `export_completed_crypto_orders`, `download_document` and `download_all_documents` replace
  their file whole: a write that fails, on a full disk or by an interrupt, leaves the previous
  file as it was, or no file. A file already there keeps its permission bits, a new one gets
  the default mode for a new file, and a symlink stays a link to the new content. A FIFO,
  socket, device or directory at the path raises an `OSError` (`IsADirectoryError` for a
  directory) and is left as it was; an export checks this, and that you can write a file
  already there, before its first request. Before, the file was emptied when opened, so a
  failed write left it empty or partial, and a FIFO blocked the call until a reader opened it
- A spread whose net price is off the multi-leg tick of a chain its legs sit on raises
  `ValueError` before any order is sent, as the Breaking entry on option spreads under Changed
  says. Before, the price was sent as given, and Robinhood refused an off-tick SPX spread at the
  POST (#151)

[Unreleased]: https://github.com/Jartan-LLC/greenrobin-stocks/compare/v4.0.1...HEAD
[4.0.1]: https://github.com/Jartan-LLC/greenrobin-stocks/releases/tag/v4.0.1
[4.0.0]: https://github.com/Jartan-LLC/greenrobin-stocks/releases/tag/v4.0.0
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
