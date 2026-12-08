# Migrating from robin_stocks 3.4.0

<!--
For later writers: add one entry or one rule section, and change no other.

A new breaking behaviour is one level-3 section appended at the end of "Rules". It says what
changed, shows a complete 3.4.0 snippet to find and a complete 4.0.0 snippet to write, each in a
fenced python block, and names every exception it mentions. Its heading is plain text, unique,
with no vertical bar and no semicolon followed by a space.

A renamed or removed function is one list item under "Functions"; a renamed, removed or newly
required argument is one list item under "Arguments". Place it in 3.4.0 name order, as Python's
sorted() orders the function name, then the argument name. Use one of these forms:

    - `old_name`: renamed to `new_name`.
    - `old_name`: removed; use `rh.replacement(...)` instead, with the reason.
    - `old_name`: removed; nothing replaces it.
    - `function`, argument `old`: renamed to `new`.
    - `function`, argument `old`: renamed to `new`, keyword-only.
    - `function`, argument `old`: renamed to `new` and now required: what to pass.
    - `function`, argument `old`: renamed to `new`, keyword-only and now required: what to pass.
    - `function`, argument `old`: removed; what to use instead.
    - `function`, argument `old`: now required; what to pass.

Nothing else goes under those two headings.
-->

This page moves code written for robin_stocks 3.4.0 (`import robin_stocks.robinhood as rh`) to
greenrobin-stocks 4.0.0. It is written so that you, or an AI agent you point at it, can apply each
rule mechanically across a codebase: each rule says what to find in 3.4.0 code and what to write
instead, and the two lists at the end give every renamed and removed function and argument under
its 3.4.0 name.

robin_stocks's Gemini (`robin_stocks.gemini`) and TD Ameritrade (`robin_stocks.tda`) modules
aren't carried over: greenrobin-stocks covers Robinhood only.

4.0.0 renames and removes names without deprecated aliases, so a 3.4.0 name that changed fails at
once instead of warning first. The [deprecation rule](support.md#deprecations) applies from 4.0.0
on.

The [changelog](https://github.com/Jartan-LLC/greenrobin-stocks/blob/main/CHANGELOG.md) lists every
change in 4.0.0, new methods included. [API changes](api-diff.md) gives what became of each name the
private 3.4.16 build exported, with the reason and the issue for each one removed or renamed, and
the signature of every 4.0.0 method.

In the snippets, `rh` is `robin_stocks.robinhood` in 3.4.0 code, and in 4.0.0 code a logged-in
`greenrobin_stocks.Client`, created as the first rule shows. Every username, password, account
number and amount in them is made up.

## Rules

### Create a Client and call its methods

Install `greenrobin-stocks` on Python 3.11 or later: `pip install greenrobin-stocks`. It installs
`httpx2` with its `ws` extra, `httpcore2` and `wsproto`, which httpx2 and that extra require
anyway, and `PyNaCl`, which signs requests to the official Crypto Trading API; `requests`, `pyotp`,
`python-dotenv` and `cryptography`, which 3.4.0 installed, are no longer installed with it, so
install any of them your own code imports.

4.0.0 no longer trusts certifi's certificate bundle or reads `REQUESTS_CA_BUNDLE`. The httpx2 client
a `Client` or `AsyncClient` builds trusts the certificates in `SSL_CERT_FILE` or `SSL_CERT_DIR` when
either is set, and otherwise the system's certificate store. Where you set `REQUESTS_CA_BUNDLE`, set
`SSL_CERT_FILE` instead, or pass an `http_client` built with `verify=` set to an `ssl.SSLContext`.

Replace `import robin_stocks.robinhood as rh` with `import greenrobin_stocks`, create one client
with `rh = greenrobin_stocks.Client()` before the first call, and call each 3.4.0 function as a
method of that client, under the name the lists below give it. Several clients in one process are
independent: each holds its own login and session.

The package has no module-level functions and no public submodules. A name the private 3.4.16
build exported, used on the package, such as `greenrobin_stocks.login(...)` or
`from greenrobin_stocks import get_quotes`, raises an `ImportError` (also a
`GreenrobinStocksError`) naming `Client` and this page. Since that error is not an
`AttributeError`, `hasattr(greenrobin_stocks, name)` and
`getattr(greenrobin_stocks, name, default)` raise it for such a name instead of returning `False`
or the default. Any other missing name, such as `set_output` or `get_output`, raises an
`AttributeError`. The submodules `robin_stocks.robinhood.account`, `authentication`, `crypto`,
`export`, `globals`, `helper`, `markets`, `options`, `orders`, `profiles`, `stocks` and `urls`
have no counterpart. Where you called a submodule helper, `id_for_stock`, `id_for_chain`,
`id_for_option` or `id_for_group`, read the id from what a lookup returns, such as
`rh.get_stock_quote_by_symbol("AAPL").instrument_id` or `rh.get_chains("AAPL").id`.

`AsyncClient` has the same methods, arguments and results as `Client`, as coroutines: create
`rh = greenrobin_stocks.AsyncClient()` and `await` each call.

Find:

```python
import robin_stocks.robinhood as rh
from robin_stocks.robinhood.helper import id_for_stock

rh.login("<username>", "<password>")
quotes = rh.get_quotes("AAPL")
instrument_id = id_for_stock("AAPL")
```

Write:

```python
import greenrobin_stocks

rh = greenrobin_stocks.Client()
rh.login("<username>", "<password>")
quotes = rh.get_quotes("AAPL")
instrument_id = rh.get_stock_quote_by_symbol("AAPL").instrument_id
```

### Pass login and session settings to the Client

`login`'s `expiresIn`, `scope`, `store_session`, `pickle_path` and `pickle_name` are settings of
the client now: pass `expires_in`, `scope`, `store_session`, `session_path` and `session_name` to
`greenrobin_stocks.Client(...)`, the same on `AsyncClient`. A setting of the wrong type raises
`TypeError`, and an unusable value `ValueError`, when the client is built.

The session file is JSON now: `robinhood<session_name>.session.json` in `session_path`
(`~/.tokens` by default), readable only by you. An old `robinhood*.pickle` file is ignored, so the
first login after upgrading is a full one, with the app approval or SMS code; delete the old file
afterwards.

3.4.0's `login(store_session=False)` deleted an existing session file. In 4.0.0, a client with
`store_session=False` keeps its session in memory and leaves any session file as it is: it neither
reads, writes nor deletes it, so every login is a full one.

3.4.0 reused a stored session whatever username `login` was given. In 4.0.0 the session file records
the username of the full login that wrote it, compared without regard to case or surrounding
spaces, and `login` given a username raises
`SessionUsernameMismatchError` when the file records another username or none, such as a file
`login_with_tokens` wrote, before it sends anything and leaving the client logged out and the file
as it is.
A client logged in with a username raises it too at a renewal that finds in the file a pair saved
for another username or for none. Each account needs its own session file: where your code logs in
to several accounts, give each account's client its own `session_name` or `session_path`.

With storing on, a session file, lock file or directory that can't be read, created or locked makes
`login()`, `refresh_token()` and a call due for renewal raise `OSError` before Robinhood issues or
rotates any token. A session that can't be written after Robinhood issued it only logs a WARNING
naming the file, and the client stays logged in.

When Robinhood answers a session refresh 429 or 503, the client holds that session's renewals off
as long as `Retry-After` asks, at least 60 seconds: meanwhile each call that needs a renewal,
before its request or after a 401, raises `RetryLaterError` without sending the refresh, its
`retry_after` the time left. `refresh_token()` and `login()` still send the refresh, and the pair
it brings ends the hold. [Renewal during use](authentication.md#renewal-during-use) gives the
details.

Find:

```python
rh.login(
    "<username>",
    "<password>",
    expiresIn=3600,
    scope="internal",
    store_session=True,
    pickle_path="/home/me/robinhood-sessions",
    pickle_name="-work",
)
```

Write:

```python
import greenrobin_stocks

rh = greenrobin_stocks.Client(
    expires_in=3600,
    scope="internal",
    store_session=True,
    session_path="/home/me/robinhood-sessions",
    session_name="-work",
)
rh.login("<username>", "<password>")
```

### Log in without mfa_code

Robinhood no longer offers TOTP login, so `login` takes no `mfa_code`: passing it raises
`TypeError` and sends nothing. Drop it, and the TOTP secret and `pyotp` code that produced it.
When Robinhood asks to verify the login, `login` logs a WARNING asking you to approve it in the
Robinhood app and waits up to 120 seconds; with no approval, it asks on standard input for the
code Robinhood sends by SMS. `force_sms=True` asks for the SMS code from the start. `login` also
asks on standard input for a username or password you leave out.

A login from a stored session Robinhood accepts needs no approval, so an unattended script logs in
once by hand and reuses the session file after that.

Find:

```python
import pyotp

totp = pyotp.TOTP("<authenticator secret>").now()
rh.login("<username>", "<password>", mfa_code=totp)
```

Write:

```python
rh.login("<username>", "<password>")
```

### Read the login state instead of the result of login

`login` returns `None`, where 3.4.0 returned a dictionary of the token and its type. Read the
client's state with `rh.get_login_state()`: its `logged_in`, its `kind` (a `LoginKind`) and its
`session_file`. A login that fails raises, and leaves the client logged out with no session file
written: `RequestRefusedError` when Robinhood refuses it (its `status` and `body` hold
Robinhood's answer), another `RequestFailedError`, such as `RequestTimeoutError`, when a request
of the login fails, or `VerificationTimeoutError` when the verification isn't completed in time
(its `step` names the step that ran out, such as `"app approval"` or `"verification code"`).
`VerificationTimeoutError` is not a `RequestFailedError`: catch both,
or `GreenrobinStocksError` for any of them. `logout()` sends nothing, keeps the session file, and
raises `LoginRequiredError` on a client that isn't logged in.

Find:

```python
result = rh.login("<username>", "<password>")
if not result or "access_token" not in result:
    print("login failed")
```

Write:

```python
from greenrobin_stocks import RequestFailedError, VerificationTimeoutError

try:
    rh.login("<username>", "<password>")
except (RequestFailedError, VerificationTimeoutError) as error:
    print("login failed:", error)
print(rh.get_login_state().logged_in)
```

### Read results as attributes, not dictionary keys

Results are models with attribute access instead of dictionaries: read `quote.ask_price`, not
`quote["ask_price"]`. A list result is a list of models. A field that is absent, null or `""`
reads `None`. Each model keeps the payload as Robinhood sent it in `.raw`, fields the model doesn't
declare included. A value the library can't read raises `UnreadableFieldError` naming the model and
the field. A call that keeps some of the records it reads, such as an open-order read, a cancel-all
or a lookup by name, builds only those, so another record holding such a value doesn't stop it; a
read that returns a whole list, such as `get_all_stock_orders`, raises on any record it can't read.

The `info=` argument is gone from every method that had it: read the field as an attribute of the
result instead.

Find:

```python
quote = rh.get_stock_quote_by_symbol("AAPL")
ask = quote["ask_price"]
bid = rh.get_stock_quote_by_symbol("AAPL", info="bid_price")
symbols = rh.get_quotes(["AAPL", "MSFT"], info="symbol")
```

Write:

```python
quote = rh.get_stock_quote_by_symbol("AAPL")
ask = quote.ask_price
bid = quote.bid_price
symbols = [entry.symbol for entry in rh.get_quotes(["AAPL", "MSFT"])]
payload = quote.raw
```

### Use Decimal numbers and int counts as they are

Every number in a result is an exact `decimal.Decimal`, and every count, such as a volume, an
`int`, never a string or a float. Dates read as `datetime.date`, timestamps as aware
`datetime.datetime` and booleans as `bool`. Totals the library computes, such as
`get_total_dividends()`, are `Decimal` too. Drop the `float(...)` and `int(...)` conversions of
values you read; a field Robinhood leaves out is `None`, so check for it before doing arithmetic.

Find:

```python
quote = rh.get_stock_quote_by_symbol("AAPL")
spread = float(quote["ask_price"]) - float(quote["bid_price"])
volume = int(float(rh.get_fundamentals("AAPL")[0]["volume"]))
```

Write:

```python
quote = rh.get_stock_quote_by_symbol("AAPL")
spread = quote.ask_price - quote.bid_price
volume = rh.get_fundamentals("AAPL")[0].volume
```

### Catch exceptions instead of checking for None

Every failure raises, where 3.4.0 returned `None`, `[None]`, a partial list or Robinhood's
rejection body. The exceptions come in three levels:

- `RequestFailedError`: the request failed, or its answer as a whole was unusable. A status
  outside 200 to 299 raises `RequestRefusedError`, with Robinhood's `status` and `body`; a 2xx
  answer the call can't use, such as one that isn't JSON or is a page without its `results` list,
  raises `UnexpectedResponseError`; a timeout `RequestTimeoutError`; any other transport failure
  `ConnectionFailedError`. A cancel-all with a failed cancel, or an open order it couldn't
  cancel, raises `CancelAllError`, except that an official Crypto Trading API cancel answered 401
  stops `cancel_all_crypto_api_orders` with `CryptoApiKeysRefusedError` instead. A read over
  several pages returns every page or raises.
- `IncompleteResponseError`, for a record that lacks a field the call needs, and
  `UnreadableFieldError`, for a field whose value the library can't read or an answer that should
  be one record and isn't a JSON object: Robinhood's data changed shape. Retrying won't help;
  report it on the [issue tracker](https://github.com/Jartan-LLC/greenrobin-stocks/issues).
  Neither is a `RequestFailedError`.
- `GreenrobinStocksError`: every error the library defines, the two levels above included.

The order methods' `jsonify` argument is gone: an order answered with a status outside 200 to 299
raises `RequestRefusedError`, and only one with a `status` below 500 is a refusal. After any other
`RequestFailedError` from an order method (a `status` of 500 or more, a timeout, a dropped
connection or an unreadable reply), the order may have been placed: read the orders before placing
it again, as
[Look before sending an order or transfer again](#look-before-sending-an-order-or-transfer-again)
says.

Find:

```python
order = rh.order_buy_market("AAPL", 1, jsonify=True)
if order is None or "id" not in order:
    print("order failed:", order)
```

Write:

```python
from greenrobin_stocks import RequestFailedError, RequestRefusedError

try:
    order = rh.order_buy_market("AAPL", 1)
except RequestFailedError as error:
    if isinstance(error, RequestRefusedError) and (error.status is None or error.status < 500):
        print("order refused:", error.status, error.body)
    else:
        print("order may have been placed; read the orders first:", error)
```

### Expect an exception when a lookup finds nothing

A call that looks up what you name raises when nothing matches: `UnknownSymbolError` for a symbol,
`OptionNotFoundError` or `AmbiguousOptionError` for an option, `NoTradableChainError` for a
symbol without an option chain, `UnknownCryptoPairError` for a crypto pair, `UnknownMarketError`
for a market, and `UnknownWatchlistError` or `AmbiguousWatchlistError` for a watchlist.
`get_ratings`, `get_events`, `get_splits`, `get_earnings` and `get_news` raise
`UnknownSymbolError` instead of returning `""`, `None` or an empty list.

A read for several symbols keeps going: each symbol Robinhood doesn't know is an `UnknownSymbol`
entry, with its `symbol`, in its place in the order asked, instead of being dropped.
`get_latest_price` returns `list[Decimal | UnknownSymbol | NoPrice]`: a symbol whose quote lacks the
price read gets `NoPrice(symbol, field)` in its place, where 3.4.0 returned `None` there. A search
that filters, such as the `find_options_*` methods, returns `[]` when nothing matches.

Find:

```python
quote = rh.get_stock_quote_by_symbol("ZZZZ")
if not quote:
    print("unknown symbol")
prices = rh.get_latest_price(["AAPL", "ZZZZ"])
```

Write:

```python
from greenrobin_stocks import NoPrice, UnknownSymbol, UnknownSymbolError

try:
    quote = rh.get_stock_quote_by_symbol("ZZZZ")
except UnknownSymbolError:
    print("unknown symbol")
prices = rh.get_latest_price(["AAPL", "ZZZZ"])
known = [price for price in prices if not isinstance(price, (UnknownSymbol, NoPrice))]
```

### Pass numbers as str, Decimal or int

A number sent to Robinhood (a price, quantity, amount, strike or trail) takes a `decimal.Decimal`,
a `str` or an `int`. A `float` or a `bool` raises `TypeError` saying how to pass it, and zero or a
negative number raises `ValueError`, before anything is sent. Write a literal number as a string,
`"150.25"`, or as `Decimal("150.25")`.

Find:

```python
rh.order_buy_limit("AAPL", 2, 150.25)
rh.order_buy_crypto_by_price("BTC", 25.0)
```

Write:

```python
from decimal import Decimal

rh.order_buy_limit("AAPL", 2, "150.25")
rh.order_buy_crypto_by_price("BTC", Decimal("25"))
```

### Decide what to do with a price or quantity off its increment

4.0.0 never rounds a price or quantity you pass. One that isn't on the increment Robinhood accepts
raises `ValueError` before anything is sent, where 3.4.0 rounded it or sent it as given. A stock
price takes at most 4 decimal places below $1 and 2 from $1 up, on the instrument's tick; a stock
quantity at most 6 decimal places, and a fractional quantity only on a market order in regular
hours. An option price must be on the option's tick, never finer than a cent. A crypto price and
quantity must be on the pair's increments.

There is no mechanical fix: decide, for each such call, whether to place the order at a price or
quantity on the increment that you choose, or not to place it, and handle the `ValueError` that
reports it.

Find:

```python
rh.order_buy_limit("OCGN", 100, 0.38005)
```

Write:

```python
try:
    rh.order_buy_limit("OCGN", 100, "0.38005")
except ValueError as error:
    # Decide: place it at a price on the increment you choose, or don't place it.
    print("price refused:", error)
```

### Expect arguments to be checked before anything is sent

A malformed symbol, id, date, account number or choice raises `TypeError` or `ValueError` naming the
argument, before any request. A crypto order id or pair id that is empty or holds anything but ASCII
letters, digits and `-` counts as malformed. An interval, span or bounds outside the accepted values
raises `ValueError` in `get_stock_historicals`, `get_historical_portfolio`, `get_crypto_historicals`
and `get_option_historicals`, and so do extended or trading bounds without `span="day"` in the first
two. `get_instrument_by_url`, `get_name_by_url` and `get_symbol_by_url` take only an https
instrument URL on a Robinhood host, and `download_document` only an https URL on `robinhood.com`
or a subdomain. `find_stock_orders` refuses a keyword that isn't a field of `StockOrder` with
`ValueError`, and compares number fields as numbers, so `quantity="1"` matches a quantity Robinhood
sends as `"1.00000000"`.

A calendar day, the `date` of `get_market_hours` and `get_market_next_open_hours_after_date` and
every option `expiration_date`, a spread leg's included, takes a `"YYYY-MM-DD"` string or a
`datetime.date`; a `datetime.datetime` raises `TypeError`, so pass its `.date()`. The `start_date`
of `get_all_stock_orders` and `get_all_option_orders` takes a string, sent with surrounding spaces
removed, an aware `datetime.datetime`, sent in UTC, or a `datetime.date`, meaning midnight UTC that
day. A naive `datetime` raises `TypeError`: give it a `tzinfo`. An empty or blank `start_date`
raises `ValueError`: to read the whole history, as `start_date=""` did in 3.4.0, leave it out.

Find:

```python
orders = rh.find_stock_orders(symbol="AAPL", quantity="1.00000000")
```

Write:

```python
orders = rh.find_stock_orders(symbol="AAPL", quantity="1")
```

### Pass options by keyword

Every argument that has a default is keyword-only, except `login`'s `username` and `password`, and
so are `expiration_date`, `strike` and `option_type` of the single-leg option order methods,
`trail_type` of the trailing-stop methods and `spread` of the spread methods. A positional call
raises `TypeError`. Pass each of these by its 4.0.0 name, as the "Arguments" list gives it.

Find:

```python
rh.order_buy_limit("AAPL", 1, 150, None, "gfd")
rh.get_stock_historicals("AAPL", "day", "year")
rh.load_account_profile("5RX00001")
```

Write:

```python
rh.order_buy_limit("AAPL", 1, "150", time_in_force="gfd")
rh.get_stock_historicals("AAPL", interval="day", span="year")
rh.load_account_profile(account_number="5RX00001")
```

### Name the account where the default account isn't the one you mean

A method that acts on one account and is given no `account_number` acts on the account Robinhood
marks as the default, wherever it is listed, instead of the first listed account. It raises
`DefaultAccountError` when Robinhood marks none or several. Positions and dividends read without
an `account_number` cover every account; with one, that account only. `rh.get_all_accounts()`
lists every account, several individual accounts and IRAs included.

Find:

```python
rh.order_buy_market("AAPL", 1)
```

Write:

```python
for account in rh.get_all_accounts():
    print(account.account_number, account.type, account.is_default)
rh.order_buy_market("AAPL", 1, account_number="5RX00001")
```

### Read holdings and account profiles as models of one account

`build_holdings` returns a dictionary of `Holding` models keyed by symbol, with unrounded
`Decimal` values, for one account (the given or the default). A delisted stock is kept, with
`instrument_state` `"inactive"` and no market values, instead of being dropped.
`percent_change` and `intraday_percent_change` are `None` instead of `0.00` when
`average_buy_price`, or the average price paid today, is `0`: a position with no shares bought
today has no `intraday_percent_change`, so check for `None` before comparing either.
`build_user_profile` measures the same one account. `load_account_profile` and
`load_portfolio_profile` return one `Account` or `Portfolio`; where you passed `dataType` to list
the accounts, call `rh.get_all_accounts()`. `get_total_dividends` counts paid and reinvested
dividends only. `get_dividends_by_instrument(instrument, dividend_data)` takes the `Dividend`
models `rh.get_dividends()` returns and sends no request. The investment profile's net-worth and
income ranges are text, as Robinhood sends them.

Find:

```python
for symbol, holding in rh.build_holdings().items():
    print(symbol, float(holding["quantity"]), float(holding["equity"]))
accounts = rh.load_account_profile(dataType="results")
buying_power = rh.load_account_profile(info="buying_power")
```

Write:

```python
for symbol, holding in rh.build_holdings().items():
    print(symbol, holding.quantity, holding.equity)
accounts = rh.get_all_accounts()
buying_power = rh.load_account_profile().buying_power
```

### Expect open-order reads to cover 365 days and cancel-all to try every open order

`get_all_open_stock_orders` and `get_all_open_option_orders` read only the orders updated in the
last 365 days, instead of every order the account ever placed: an open order last updated before
that isn't listed. `cancel_all_stock_orders`, `cancel_all_option_orders` and
`cancel_all_crypto_orders` read the whole order history and cancel each open order by its id. A
cancel that raises `RequestFailedError` doesn't stop the rest, and an open order with no id, an id
that can't name an order or a record the library can't read is counted, not cancelled: every
other open order is tried, then `CancelAllError` (a `RequestFailedError`) names the ids cancelled
in `cancelled_ids` and the ids that failed in `failed_ids`, such as an order that filled before
its cancel, and gives in `uncancelled` how many open orders it couldn't cancel; cancel those in
the Robinhood app. When a cancel failed, the first failure is its `__cause__`; when none did,
`cancel_all_stock_orders`' `CancelAllError` holds the records of the orders it couldn't cancel in
`body`. Any other exception, such as a session that can't be renewed, stops the run at once, and
the orders cancelled before it stay cancelled: read the open orders to see what is left. Given an
`account_number`, `cancel_all_stock_orders` and `cancel_all_option_orders` raise
`UnexpectedResponseError` before any cancel when an open order they read is in another account or
names no account. A single cancel, such as `cancel_stock_order`, returns `None` for an empty
answer, else the order Robinhood sends back.

Find:

```python
rh.cancel_all_stock_orders()
```

Write:

```python
from greenrobin_stocks import CancelAllError

try:
    rh.cancel_all_stock_orders()
except CancelAllError as error:
    print("cancelled:", error.cancelled_ids, "failed:", error.failed_ids)
    print("open orders it couldn't name, to cancel in the app:", error.uncancelled)
```

### Look before sending an order or transfer again

An order, transfer, cancel or other request that changes something is sent once, never again after a
timeout, a dropped connection or an error status. The one resend is after a 401 that renewed the
session. After `RequestTimeoutError`, `ConnectionFailedError` or a `RequestRefusedError` whose
`status` is 500 or more, the order or transfer may have been made: read the bank transfers, or the
open orders and the recent order history (`get_all_stock_orders`, `get_all_option_orders`,
`get_all_crypto_orders`), before placing it again. An order that filled meanwhile is no longer
open, so only the history shows it. The same holds for a stock, option or crypto order whose POST
went through but whose reply can't be read: it raises `UnexpectedResponseError`, whose message
says the order may have been placed.
From a stock, option or crypto order method, each of the first three carries a note saying the
order may have been placed, in `__notes__` and printed with the traceback but not in `str(error)`,
as a transfer's does; one raised before the POST was sent, such as for a refused connection,
carries none.
A crypto order-placement method returns `None` when Robinhood accepted the order with an empty
reply: the order is placed, so read its id from the open orders, or from the order history once
filled, and don't place it again.

Find:

```python
for attempt in range(3):
    order = rh.order_buy_market("AAPL", 1)
    if order:
        break
```

Write:

```python
from greenrobin_stocks import (
    ConnectionFailedError,
    RequestRefusedError,
    RequestTimeoutError,
    UnexpectedResponseError,
)

try:
    order = rh.order_buy_market("AAPL", 1)
except (
    RequestTimeoutError,
    ConnectionFailedError,
    UnexpectedResponseError,
    RequestRefusedError,
) as error:
    if isinstance(error, RequestRefusedError) and (error.status is None or error.status < 500):
        raise
    open_orders = rh.get_all_open_stock_orders()
    order_history = rh.get_all_stock_orders()
    # Place the order again only if neither list holds it.
```

### Use market_hours for stock orders outside regular hours

`market_hours` is the one argument for the session a stock order trades in: `"regular_hours"`, the
default, `"extended_hours"` or `"all_day_hours"`. Only a limit order takes a session other than
`"regular_hours"`: `order_buy_limit`, `order_sell_limit`, or `order` given `limit_price` without
`stop_price`. On those, pass `market_hours="extended_hours"` where you passed `extendedHours=True`.
Any other stock order raises `ValueError` for another session before anything is sent: drop
`extendedHours=True` there, and place a limit order where the order must trade outside regular
hours. Drop `extendedHours=False` everywhere. `order_sell_market` defaults to `time_in_force="gfd"`,
and `"gtc"` on a market sell is refused. A by-dollar amount must be at least $1, and its quantity is
rounded up to 6 decimal places. Stop-loss and stop-limit buys no longer carry the market-buy price
collar, and trailing stops are computed from the last regular-hours trade price.

Find:

```python
rh.order_buy_limit("AAPL", 1, 150, extendedHours=True)
rh.order_sell_market("AAPL", 1, timeInForce="gtc")
```

Write:

```python
rh.order_buy_limit("AAPL", 1, "150", market_hours="extended_hours")
rh.order_sell_market("AAPL", 1)
```

### Pass trail_type to trailing stops

`order_buy_trailing_stop`, `order_sell_trailing_stop` and `order_trailing_stop` require
`trail_type`, keyword-only: `"percentage"` for a trail of `trail_amount` percent of the price,
or `"amount"` for a trail of `trail_amount` dollars. 3.4.0 defaulted it to `"percentage"`, so
`order_sell_trailing_stop("AAPL", 10, 5)` placed a 5% trail, not a $5 one. A call without
`trail_type` raises `TypeError` before anything is sent. Pass `trail_type="percentage"` to keep
3.4.0's trail.

Find:

```python
rh.order_sell_trailing_stop("AAPL", 10, 5)
rh.order_buy_trailing_stop("AAPL", 10, 2.5, trailType="amount")
```

Write:

```python
rh.order_sell_trailing_stop("AAPL", 10, "5", trail_type="percentage")
rh.order_buy_trailing_stop("AAPL", 10, "2.5", trail_type="amount")
```

### Put the symbol first in single-leg option orders

The single-leg option order methods take the symbol and quantity first:
`order_buy_option_limit(symbol, quantity, position_effect, credit_or_debit, price, *,
expiration_date, strike, option_type, account_number=None, time_in_force="gfd")`, the same order
for `order_sell_option_limit`, and, with `limit_price` and `stop_price` in place of `price`, for
`order_buy_option_stop_limit` and `order_sell_option_stop_limit`. `option_type` is required,
`"call"` or `"put"`; `"both"` is gone. A buy marked credit, a sell marked debit, a fractional or
non-positive number of contracts, and a price finer than a cent or off the option's tick raise
before anything is sent. An option that isn't found raises `OptionNotFoundError`.

Find:

```python
rh.order_buy_option_limit("open", "debit", 1.25, "AAPL", 1, "2026-12-18", 200, "call")
```

Write:

```python
rh.order_buy_option_limit(
    "AAPL",
    1,
    "open",
    "debit",
    "1.25",
    expiration_date="2026-12-18",
    strike="200",
    option_type="call",
)
```

### Put the symbol first in option spreads

`order_option_spread` takes `symbol, quantity, direction, price`, and `order_option_credit_spread`
and `order_option_debit_spread` take `symbol, quantity, price`, each with `spread` keyword-only. A
leg's keys are `expiration_date`, `strike`, `option_type`, `effect`, `action` and
`ratio_quantity`, or `option_id` in place of the contract; `expirationDate` and `optionType` are
refused. An `option_id` on an opening leg must name an active option, or `InactiveOptionError` is
raised and no order is sent. The net price must be a positive whole number of cents.

Find:

```python
legs = [
    {
        "expirationDate": "2026-12-18",
        "strike": "200",
        "optionType": "call",
        "effect": "open",
        "action": "buy",
    },
    {
        "expirationDate": "2026-12-18",
        "strike": "210",
        "optionType": "call",
        "effect": "open",
        "action": "sell",
    },
]
rh.order_option_debit_spread(3.10, "AAPL", 1, legs)
```

Write:

```python
legs = [
    {
        "expiration_date": "2026-12-18",
        "strike": "200",
        "option_type": "call",
        "effect": "open",
        "action": "buy",
        "ratio_quantity": 1,
    },
    {
        "expiration_date": "2026-12-18",
        "strike": "210",
        "option_type": "call",
        "effect": "open",
        "action": "sell",
        "ratio_quantity": 1,
    },
]
rh.order_option_debit_spread("AAPL", 1, "3.10", spread=legs)
```

### Pass side after the amount to order_crypto

`order_crypto(symbol, quantity_or_price, side, *, amount_in="quantity", limit_price=None,
time_in_force="gtc")` takes `side` after the amount, so a 3.4.0 positional call fails instead of
placing another order. A login with no crypto account raises `NoCryptoAccountError` on a crypto
order, and sends no order; `load_crypto_profile` returns `None` for it. A pair or quote that can't
place the order raises `UnusableCryptoDataError` before any order is sent. A market order's price
is the ask rounded up (buy) or the bid rounded down (sell) to the pair's price increment, and a
by-dollar quantity is rounded up to the pair's quantity step, on sells too, so a by-dollar sell may
ask for a little more than you hold. Crypto symbols match without regard to case or surrounding
spaces.

Find:

```python
rh.order_crypto("BTC", "buy", 0.001)
```

Write:

```python
from greenrobin_stocks import NoCryptoAccountError

try:
    rh.order_crypto("BTC", "0.001", "buy")
except NoCryptoAccountError:
    print("this login has no crypto account")
```

### Pass transfer amounts with two decimal places and the bank account URL

`deposit_funds_to_robinhood_account` and `withdraw_funds_to_bank_account` (3.4.0's
`withdrawl_funds_to_bank_account`) take an amount greater than zero with at most two decimal places
as written (`"10.500"` is refused), and `ach_relationship` must be a linked bank account's URL,
`https://api.robinhood.com/ach/relationships/<id>/`, which is the `url` of a `BankAccount`; a bare
id raises `ValueError`. They return a `BankTransfer`, or `None` when Robinhood sends no record.
Once a transfer's request was sent, any failure of it except a 4xx refusal (a timeout, a dropped
connection and a 5xx included) means it may have been made: read the bank transfers before trying
again. Such an exception carries a note saying so, in `__notes__` and printed with the traceback
but not in `str(error)`. A success reply whose body isn't JSON is one such failure: its
`UnexpectedResponseError` says the body is not JSON and carries the note. A JSON reply that isn't
an object, holds a value a field can't read or has no id raises `UnexpectedResponseError` with no
note; its message says the transfer may have been made. `unlink_bank_account` works the same way:
after such a failure, read the linked bank accounts before trying again. `get_bank_transfers` takes
`direction` by keyword, and any value but `None` or `"received"` raises `ValueError`.

Find:

```python
bank = rh.get_linked_bank_accounts()[0]
rh.deposit_funds_to_robinhood_account(bank["url"], 100.0)
rh.withdrawl_funds_to_bank_account(bank["url"], 50)
received = rh.get_bank_transfers("received")
```

Write:

```python
bank = rh.get_linked_bank_accounts()[0]
rh.deposit_funds_to_robinhood_account(bank.url, "100.00")
rh.withdraw_funds_to_bank_account(bank.url, "50")
received = rh.get_bank_transfers(direction="received")
```

### Read stock historicals as one series per symbol

`get_stock_historicals` returns one `StockHistoricalSeries` per symbol, its bars in
`.historicals`, instead of one flat list of bars; an unknown symbol is an `UnknownSymbol` entry in
its place.

Find:

```python
bars = rh.get_stock_historicals(["AAPL", "MSFT"], interval="day", span="year")
closes = [float(bar["close_price"]) for bar in bars]
```

Write:

```python
from greenrobin_stocks import StockHistoricalSeries

series = rh.get_stock_historicals(["AAPL", "MSFT"], interval="day", span="year")
bars = [
    bar for entry in series if isinstance(entry, StockHistoricalSeries) for bar in entry.historicals
]
closes = [bar.close_price for bar in bars]
```

### Read option market data as a flat list

`get_option_market_data` returns a flat list of `OptionQuote`, instead of a list of lists, and
`get_option_market_data_by_id` one `OptionQuote`. The `find_options_*` methods return a
`QuotedOption` for each option found, with `.option` (the `OptionInstrument`), `.quote` (its
`OptionQuote`, or `None` when Robinhood has no market data for the option yet, such as one listed
ahead of its issue date) and `.raw`, the option record updated with its market data, and an
`UnknownSymbol` in the place of a ticker Robinhood doesn't know. Check `.quote` for `None` before
reading its prices. `find_options_by_specific_profitability` leaves such an option out, and
`get_option_market_data` and `get_option_market_data_by_id` raise `OptionNotFoundError` for it.
`find_options_by_specific_profitability` types its keywords as `ProfitabilityKeywords`, a
`TypedDict` exported from `greenrobin_stocks`, so a type checker refuses an unknown keyword or a
value of the wrong type; at run time it raises `ValueError` for an unknown `type_profit` and
`TypeError` for an unknown keyword. The `find_options_*` methods draw no spinner on the terminal.

Find:

```python
data = rh.get_option_market_data("AAPL", "2026-12-18", "200", "call")
mark = float(data[0][0]["mark_price"])
options = rh.find_options_by_expiration("AAPL", "2026-12-18", optionType="call")
strikes = [option["strike_price"] for option in options]
```

Write:

```python
from greenrobin_stocks import QuotedOption

quotes = rh.get_option_market_data("AAPL", "2026-12-18", "200", "call")
mark = quotes[0].mark_price
options = rh.find_options_by_expiration("AAPL", "2026-12-18", option_type="call")
strikes = [found.option.strike_price for found in options if isinstance(found, QuotedOption)]
```

### Name the watchlist

`get_all_watchlists()` returns a list of `Watchlist` models: drop the `["results"]`.
`get_watchlist_by_name(name)` requires `name`, where 3.4.0 defaulted to `"My First List"`, and
returns `WatchlistItem` models. A name no list has raises `UnknownWatchlistError`, and one two lists
share `AmbiguousWatchlistError`, before anything is sent. `post_symbols_to_watchlist` and
`delete_symbols_from_watchlist` take `name` by keyword and resolve the list and every symbol before
sending: an unknown symbol raises `UnknownSymbolsError` naming each one, and nothing is sent. They
send one request per symbol; a failed one raises, the edits before it stay, and the symbols after
it aren't sent.

Find:

```python
lists = rh.get_all_watchlists()["results"]
items = rh.get_watchlist_by_name()
rh.post_symbols_to_watchlist(["AAPL", "MSFT"], "My First List")
```

Write:

```python
lists = rh.get_all_watchlists()
items = rh.get_watchlist_by_name("My First List")
rh.post_symbols_to_watchlist(["AAPL", "MSFT"], name="My First List")
```

### Use the path a download or export returns

`download_document` and `download_all_documents` save `<name>.pdf` inside `dirpath`, with or
without a trailing separator, and return the saved files' absolute `pathlib.Path`s; `name`,
`doctype` and `dirpath` are keyword-only. A failed list read or download raises; files saved before
it stay. The CSV exports, `export_completed_stock_orders`, `export_completed_option_orders` and
`export_completed_crypto_orders`, return the absolute path of the file they wrote. A given
`file_name`, keyword-only, lands under `dir_path`, its last suffix replaced by `.csv`; with none,
the file is `<kind>_orders_<Mon-DD-YYYY>.csv` there. `dir_path`, and any folder in `file_name`,
must exist: otherwise the export raises `FileNotFoundError` before any request. A failed read
raises with no file written.

A `file_name`, or a download's `name`, with a root, a drive or a `..` part raises `ValueError`
before anything is sent, where 3.4.0 wrote an export to an absolute `file_name` as given: pass its
directory as `dir_path` and its last part as `file_name`. A download's `name` ending in a separator,
and an empty `dir_path`, `dirpath` or `name`, raise `ValueError` too. Where an export's `dir_path`
was `""`, which 3.4.0 read as the current directory, pass `"."`; where a download's `dirpath` or
`name` was `""`, leave it out, which saves in `robin_documents` and names the file from the URL, as
3.4.0 did.

Find:

```python
rh.export_completed_stock_orders("exports", "stock_orders.csv")
rh.export_completed_crypto_orders("", "/home/me/exports/crypto.csv")
rh.download_all_documents("account_statement", "statements/")
```

Write:

```python
csv_path = rh.export_completed_stock_orders("exports", file_name="stock_orders.csv")
crypto_path = rh.export_completed_crypto_orders("/home/me/exports", file_name="crypto.csv")
pdf_paths = rh.download_all_documents(doctype="account_statement", dirpath="statements")
```

### Configure logging instead of set_output

Messages go to the `greenrobin_stocks` logger (Python's `logging`), or a child named after its
module, instead of being printed, and `set_output` and `get_output` are gone. The library attaches
no handler, sets no level and configures no root logger. Unconfigured, Python writes WARNING and
above, such as the app-approval prompt during `login`, to standard error. To see the rest, attach
a handler, such as `logging.basicConfig(level=logging.INFO)`; to quiet the library, set the level
of its logger. A quieter level than WARNING also hides the app-approval prompt.

Find:

```python
import os

rh.set_output(open(os.devnull, "w"))
```

Write:

```python
import logging

logging.getLogger("greenrobin_stocks").setLevel(logging.WARNING)
```

### Pass gtc to keep an order open after the close

Every stock and option order method defaults to `time_in_force="gfd"` (good for the day), where
3.4.0 defaulted to `"gtc"` (good till cancelled), except in `order_buy_fractional_by_quantity`,
`order_buy_fractional_by_price`, `order_sell_fractional_by_quantity` and
`order_sell_fractional_by_price`, which already defaulted to `"gfd"`. A stock or option order placed
without `time_in_force` expires at the close: a stop-loss, stop-limit or trailing stop, or a limit
order, that stayed in place across days in 3.4.0 is gone the next morning. To keep an order open
until it fills or you cancel it, pass `time_in_force="gtc"` to its method. A stock or option market
order given `"gtc"` raises `ValueError` before anything is sent. The crypto orders that replace
3.4.0's, `order_crypto` and the `order_buy_crypto_` and `order_sell_crypto_` methods, keep `"gtc"`
as their default, as in 3.4.0, a crypto market order included, and take no other value: such an
order given another `time_in_force`, such as `"gfd"`, raises `ValueError` before anything is sent,
where 3.4.0 sent it. Drop the argument or pass `"gtc"`; `"GTC"` is taken too. A crypto call that
passes no `time_in_force`, or `"gtc"`, needs no change.

Find:

```python
rh.order_sell_stop_loss("AAPL", 10, 140)
rh.order_sell_trailing_stop("AAPL", 10, 5)
rh.order_sell_option_limit("close", "credit", 2.50, "AAPL", 1, "2026-12-18", 200, "call")
```

Write:

```python
rh.order_sell_stop_loss("AAPL", 10, "140", time_in_force="gtc")
rh.order_sell_trailing_stop("AAPL", 10, "5", trail_type="percentage", time_in_force="gtc")
rh.order_sell_option_limit(
    "AAPL",
    1,
    "close",
    "credit",
    "2.50",
    expiration_date="2026-12-18",
    strike="200",
    option_type="call",
    time_in_force="gtc",
)
```

## Renamed and removed names

### Functions

- `filter_data`: removed; read the attribute of the model a method returns instead, such as
  `rh.get_stock_quote_by_symbol("AAPL").ask_price`, since `info=` is gone with it.
- `get_all_stocks_from_market_tag`: removed; nothing replaces it. Robinhood's midlands/tags
  endpoint it read answers 404.
- `get_currency_pairs`: removed; use `rh.get_crypto_currency_pairs()` instead, which reads the same
  pairs as `CurrencyPair` models.
- `get_latest_notification`: removed; nothing replaces it. Its endpoint answers 404.
  `rh.get_notifications()` reads other data: the devices registered for push notifications.
- `get_market_options`: removed; use `rh.get_all_option_orders()` instead, which reads the same
  data as `OptionOrder` models: despite its name, it read the account's option orders.
- `get_output`: removed; nothing replaces it. Messages go to the `greenrobin_stocks` logger:
  configure Python's `logging` instead, as the rule "Configure logging instead of set_output"
  shows.
- `get_top_100`: removed; nothing replaces it. Robinhood's midlands/tags endpoint it read answers
  404.
- `get_top_movers`: removed; nothing replaces it. Robinhood's midlands/tags endpoint it read
  answers 404; `rh.get_top_movers_sp500(direction)` reads other data: the S&P 500 movers.
- `get_wire_transfers`: removed; nothing replaces it. Its endpoint answers 404.
- `load_phoenix_account`: removed; use `rh.load_account_profile()` and
  `rh.load_portfolio_profile()` instead, for buying power, cash and equity, as `Account` and
  `Portfolio` models with their own field names. Its host, phoenix.robinhood.com, no longer
  answers.
- `request_delete`: removed; nothing public replaces it. Call the client method for what you
  deleted; a failed request raises with Robinhood's status and body.
- `request_document`: removed; use `rh.download_document(url, name=..., dirpath=...)` instead,
  which saves the document and returns its path.
- `request_get`: removed; nothing public replaces it. Call the client method that reads that data;
  a failed request raises with Robinhood's status and body.
- `request_post`: removed; nothing public replaces it. Call the client method for the order or
  transfer; a refused one raises `RequestRefusedError` with Robinhood's status and body.
- `set_output`: removed; nothing replaces it. Messages go to the `greenrobin_stocks` logger:
  configure Python's `logging` instead, as the rule "Configure logging instead of set_output"
  shows.
- `update_session`: removed; nothing replaces it. Each client holds its own session; for your own
  headers, proxies or hooks, pass an `httpx2.Client` as
  `greenrobin_stocks.Client(http_client=...)`.
- `withdrawl_funds_to_bank_account`: renamed to `withdraw_funds_to_bank_account`.

### Arguments

- `cancel_crypto_order`, argument `orderID`: renamed to `order_id`.
- `cancel_option_order`, argument `orderID`: renamed to `order_id`.
- `cancel_stock_order`, argument `orderID`: renamed to `order_id`.
- `delete_symbols_from_watchlist`, argument `inputSymbols`: renamed to `input_symbols`.
- `deposit_funds_to_robinhood_account`, argument `info`: removed; read the field as an attribute of
  the `BankTransfer` it returns, or from its `.raw`, instead of passing `info=`.
- `find_options_by_expiration`, argument `expirationDate`: renamed to `expiration_date`.
- `find_options_by_expiration`, argument `info`: removed; read the field as an attribute of the
  `QuotedOption` models it returns, or from their `.raw`, instead of passing `info=`.
- `find_options_by_expiration`, argument `inputSymbols`: renamed to `input_symbols`.
- `find_options_by_expiration`, argument `optionType`: renamed to `option_type`, keyword-only.
- `find_options_by_expiration_and_strike`, argument `expirationDate`: renamed to `expiration_date`.
- `find_options_by_expiration_and_strike`, argument `info`: removed; read the field as an attribute
  of the `QuotedOption` models it returns, or from their `.raw`, instead of passing `info=`.
- `find_options_by_expiration_and_strike`, argument `inputSymbols`: renamed to `input_symbols`.
- `find_options_by_expiration_and_strike`, argument `optionType`: renamed to `option_type`,
  keyword-only.
- `find_options_by_expiration_and_strike`, argument `strikePrice`: renamed to `strike_price`.
- `find_options_by_specific_profitability`, argument `expirationDate`: renamed to
  `expiration_date`, keyword-only.
- `find_options_by_specific_profitability`, argument `info`: removed; read the field as an
  attribute of the `QuotedOption` models it returns, or from their `.raw`, instead of passing
  `info=`.
- `find_options_by_specific_profitability`, argument `inputSymbols`: renamed to `input_symbols`.
- `find_options_by_specific_profitability`, argument `optionType`: renamed to `option_type`,
  keyword-only.
- `find_options_by_specific_profitability`, argument `profitCeiling`: renamed to `profit_ceiling`,
  keyword-only.
- `find_options_by_specific_profitability`, argument `profitFloor`: renamed to `profit_floor`,
  keyword-only.
- `find_options_by_specific_profitability`, argument `strikePrice`: renamed to `strike_price`,
  keyword-only.
- `find_options_by_specific_profitability`, argument `typeProfit`: renamed to `type_profit`,
  keyword-only.
- `find_options_by_strike`, argument `info`: removed; read the field as an attribute of the
  `QuotedOption` models it returns, or from their `.raw`, instead of passing `info=`.
- `find_options_by_strike`, argument `inputSymbols`: renamed to `input_symbols`.
- `find_options_by_strike`, argument `optionType`: renamed to `option_type`, keyword-only.
- `find_options_by_strike`, argument `strikePrice`: renamed to `strike_price`.
- `find_tradable_options`, argument `expirationDate`: renamed to `expiration_date`, keyword-only.
- `find_tradable_options`, argument `info`: removed; read the field as an attribute of the
  `OptionInstrument` models it returns, or from their `.raw`, instead of passing `info=`.
- `find_tradable_options`, argument `optionType`: renamed to `option_type`, keyword-only.
- `find_tradable_options`, argument `strikePrice`: renamed to `strike_price`, keyword-only.
- `get_aggregate_open_positions`, argument `info`: removed; read the field as an attribute of the
  `OptionAggregatePosition` models it returns, or from their `.raw`, instead of passing `info=`.
- `get_aggregate_positions`, argument `info`: removed; read the field as an attribute of the
  `OptionAggregatePosition` models it returns, or from their `.raw`, instead of passing `info=`.
- `get_all_crypto_orders`, argument `info`: removed; read the field as an attribute of the
  `CryptoOrder` models it returns, or from their `.raw`, instead of passing `info=`.
- `get_all_open_crypto_orders`, argument `info`: removed; read the field as an attribute of the
  `CryptoOrder` models it returns, or from their `.raw`, instead of passing `info=`.
- `get_all_open_option_orders`, argument `info`: removed; read the field as an attribute of the
  `OptionOrder` models it returns, or from their `.raw`, instead of passing `info=`.
- `get_all_open_stock_orders`, argument `info`: removed; read the field as an attribute of the
  `StockOrder` models it returns, or from their `.raw`, instead of passing `info=`.
- `get_all_option_orders`, argument `info`: removed; read the field as an attribute of the
  `OptionOrder` models it returns, or from their `.raw`, instead of passing `info=`.
- `get_all_option_positions`, argument `info`: removed; read the field as an attribute of the
  `OptionPosition` models it returns, or from their `.raw`, instead of passing `info=`.
- `get_all_positions`, argument `info`: removed; read the field as an attribute of the
  `StockPosition` models it returns, or from their `.raw`, instead of passing `info=`.
- `get_all_stock_orders`, argument `info`: removed; read the field as an attribute of the
  `StockOrder` models it returns, or from their `.raw`, instead of passing `info=`.
- `get_all_watchlists`, argument `info`: removed; read the field as an attribute of the `Watchlist`
  models it returns, or from their `.raw`, instead of passing `info=`.
- `get_bank_account_info`, argument `id`: renamed to `bank_id`.
- `get_bank_account_info`, argument `info`: removed; read the field as an attribute of the
  `BankAccount` it returns, or from its `.raw`, instead of passing `info=`.
- `get_bank_transfers`, argument `info`: removed; read the field as an attribute of the
  `BankTransfer` models it returns, or from their `.raw`, instead of passing `info=`.
- `get_card_transactions`, argument `cardType`: removed; it had no effect, so drop it.
- `get_card_transactions`, argument `info`: removed; read the field as an attribute of the
  `CardTransaction` models it returns, or from their `.raw`, instead of passing `info=`.
- `get_chains`, argument `info`: removed; read the field as an attribute of the `OptionChain` it
  returns, or from its `.raw`, instead of passing `info=`.
- `get_crypto_currency_pairs`, argument `info`: removed; read the field as an attribute of the
  `CurrencyPair` models it returns, or from their `.raw`, instead of passing `info=`.
- `get_crypto_historicals`, argument `info`: removed; read the field as an attribute of the
  `CryptoHistoricalBar` models it returns, or from their `.raw`, instead of passing `info=`.
- `get_crypto_info`, argument `info`: removed; read the field as an attribute of the `CurrencyPair`
  it returns, or from its `.raw`, instead of passing `info=`.
- `get_crypto_positions`, argument `info`: removed; read the field as an attribute of the
  `CryptoPosition` models it returns, or from their `.raw`, instead of passing `info=`.
- `get_crypto_quote`, argument `info`: removed; read the field as an attribute of the `CryptoQuote`
  it returns, or from its `.raw`, instead of passing `info=`.
- `get_crypto_quote_from_id`, argument `id`: renamed to `crypto_id`.
- `get_crypto_quote_from_id`, argument `info`: removed; read the field as an attribute of the
  `CryptoQuote` it returns, or from its `.raw`, instead of passing `info=`.
- `get_day_trades`, argument `info`: removed; read the field as an attribute of the
  `DayTradeHistory` it returns, or from its `.raw`, instead of passing `info=`.
- `get_dividends`, argument `info`: removed; read the field as an attribute of the `Dividend`
  models it returns, or from their `.raw`, instead of passing `info=`.
- `get_documents`, argument `info`: removed; read the field as an attribute of the `Document`
  models it returns, or from their `.raw`, instead of passing `info=`.
- `get_earnings`, argument `info`: removed; read the field as an attribute of the `Earnings` models
  it returns, or from their `.raw`, instead of passing `info=`.
- `get_events`, argument `info`: removed; read the field as an attribute of the `OptionEvent`
  models it returns, or from their `.raw`, instead of passing `info=`.
- `get_fundamentals`, argument `info`: removed; read the field as an attribute of the
  `Fundamentals` models it returns, or from their `.raw`, instead of passing `info=`.
- `get_fundamentals`, argument `inputSymbols`: renamed to `input_symbols`.
- `get_historical_portfolio`, argument `info`: removed; read the field as an attribute of the
  `PortfolioHistoricalSeries` it returns, or from its `.raw`, instead of passing `info=`.
- `get_instrument_by_url`, argument `info`: removed; read the field as an attribute of the
  `StockInstrument` it returns, or from its `.raw`, instead of passing `info=`.
- `get_instruments_by_symbols`, argument `info`: removed; read the field as an attribute of the
  `StockInstrument` models it returns, or from their `.raw`, instead of passing `info=`.
- `get_instruments_by_symbols`, argument `inputSymbols`: renamed to `input_symbols`.
- `get_interest_payments`, argument `info`: removed; read the field as an attribute of the
  `InterestPayment` models it returns, or from their `.raw`, instead of passing `info=`.
- `get_latest_price`, argument `includeExtendedHours`: renamed to `include_extended_hours`,
  keyword-only.
- `get_latest_price`, argument `inputSymbols`: renamed to `input_symbols`.
- `get_latest_price`, argument `priceType`: renamed to `price_type`, keyword-only.
- `get_linked_bank_accounts`, argument `info`: removed; read the field as an attribute of the
  `BankAccount` models it returns, or from their `.raw`, instead of passing `info=`.
- `get_margin_interest`, argument `info`: removed; read the field as an attribute of the
  `MarginInterestCharge` models it returns, or from their `.raw`, instead of passing `info=`.
- `get_market_hours`, argument `info`: removed; read the field as an attribute of the `MarketHours`
  it returns, or from its `.raw`, instead of passing `info=`.
- `get_market_next_open_hours`, argument `info`: removed; read the field as an attribute of the
  `MarketHours` it returns, or from its `.raw`, instead of passing `info=`.
- `get_market_next_open_hours_after_date`, argument `info`: removed; read the field as an attribute
  of the `MarketHours` it returns, or from its `.raw`, instead of passing `info=`.
- `get_market_today_hours`, argument `info`: removed; read the field as an attribute of the
  `MarketHours` it returns, or from its `.raw`, instead of passing `info=`.
- `get_markets`, argument `info`: removed; read the field as an attribute of the `Market` models it
  returns, or from their `.raw`, instead of passing `info=`.
- `get_news`, argument `info`: removed; read the field as an attribute of the `NewsArticle` models
  it returns, or from their `.raw`, instead of passing `info=`.
- `get_notifications`, argument `info`: removed; read the field as an attribute of the
  `NotificationDevice` models it returns, or from their `.raw`, instead of passing `info=`.
- `get_open_option_positions`, argument `info`: removed; read the field as an attribute of the
  `OptionPosition` models it returns, or from their `.raw`, instead of passing `info=`.
- `get_open_stock_positions`, argument `info`: removed; read the field as an attribute of the
  `StockPosition` models it returns, or from their `.raw`, instead of passing `info=`.
- `get_option_historicals`, argument `expirationDate`: renamed to `expiration_date`.
- `get_option_historicals`, argument `info`: removed; read the field as an attribute of the
  `OptionHistoricalBar` models it returns, or from their `.raw`, instead of passing `info=`.
- `get_option_historicals`, argument `optionType`: renamed to `option_type`.
- `get_option_historicals`, argument `strikePrice`: renamed to `strike_price`.
- `get_option_instrument_data`, argument `expirationDate`: renamed to `expiration_date`.
- `get_option_instrument_data`, argument `info`: removed; read the field as an attribute of the
  `OptionInstrument` it returns, or from its `.raw`, instead of passing `info=`.
- `get_option_instrument_data`, argument `optionType`: renamed to `option_type`.
- `get_option_instrument_data`, argument `strikePrice`: renamed to `strike_price`.
- `get_option_instrument_data_by_id`, argument `id`: renamed to `option_id`.
- `get_option_instrument_data_by_id`, argument `info`: removed; read the field as an attribute of
  the `OptionInstrument` it returns, or from its `.raw`, instead of passing `info=`.
- `get_option_market_data`, argument `expirationDate`: renamed to `expiration_date`.
- `get_option_market_data`, argument `info`: removed; read the field as an attribute of the
  `OptionQuote` models it returns, or from their `.raw`, instead of passing `info=`.
- `get_option_market_data`, argument `inputSymbols`: renamed to `input_symbols`.
- `get_option_market_data`, argument `optionType`: renamed to `option_type`.
- `get_option_market_data`, argument `strikePrice`: renamed to `strike_price`.
- `get_option_market_data_by_id`, argument `id`: renamed to `option_id`.
- `get_option_market_data_by_id`, argument `info`: removed; read the field as an attribute of the
  `OptionQuote` it returns, or from its `.raw`, instead of passing `info=`.
- `get_pricebook_by_id`, argument `info`: removed; read the field as an attribute of the
  `Pricebook` it returns, or from its `.raw`, instead of passing `info=`.
- `get_pricebook_by_symbol`, argument `info`: removed; read the field as an attribute of the
  `Pricebook` it returns, or from its `.raw`, instead of passing `info=`.
- `get_quotes`, argument `info`: removed; read the field as an attribute of the `StockQuote` models
  it returns, or from their `.raw`, instead of passing `info=`.
- `get_quotes`, argument `inputSymbols`: renamed to `input_symbols`.
- `get_ratings`, argument `info`: removed; read the field as an attribute of the `RatingOverview`
  it returns, or from its `.raw`, instead of passing `info=`.
- `get_referrals`, argument `info`: removed; read the field as an attribute of the `Referral`
  models it returns, or from their `.raw`, instead of passing `info=`.
- `get_splits`, argument `info`: removed; read the field as an attribute of the `Split` models it
  returns, or from their `.raw`, instead of passing `info=`.
- `get_stock_historicals`, argument `info`: removed; read the field as an attribute of the
  `StockHistoricalSeries` models it returns, or from their `.raw`, instead of passing `info=`.
- `get_stock_historicals`, argument `inputSymbols`: renamed to `input_symbols`.
- `get_stock_loan_payments`, argument `info`: removed; read the field as an attribute of the
  `StockLoanPayment` models it returns, or from their `.raw`, instead of passing `info=`.
- `get_stock_order_info`, argument `orderID`: renamed to `order_id`.
- `get_stock_quote_by_id`, argument `info`: removed; read the field as an attribute of the
  `StockQuote` it returns, or from its `.raw`, instead of passing `info=`.
- `get_stock_quote_by_symbol`, argument `info`: removed; read the field as an attribute of the
  `StockQuote` it returns, or from its `.raw`, instead of passing `info=`.
- `get_subscription_fees`, argument `info`: removed; read the field as an attribute of the
  `SubscriptionFee` models it returns, or from their `.raw`, instead of passing `info=`.
- `get_top_movers_sp500`, argument `info`: removed; read the field as an attribute of the `Mover`
  models it returns, or from their `.raw`, instead of passing `info=`.
- `get_watchlist_by_name`, argument `info`: removed; read the field as an attribute of the
  `WatchlistItem` models it returns, or from their `.raw`, instead of passing `info=`.
- `get_watchlist_by_name`, argument `name`: now required; pass the list's name, such as
  `rh.get_watchlist_by_name("My First List")` for the list 3.4.0 read by default.
- `load_account_profile`, argument `dataType`: removed; `load_account_profile` returns one
  `Account`, and `rh.get_all_accounts()` lists every account where you passed `dataType` for the
  list.
- `load_account_profile`, argument `info`: removed; read the field as an attribute of the `Account`
  it returns, or from its `.raw`, instead of passing `info=`.
- `load_basic_profile`, argument `info`: removed; read the field as an attribute of the
  `BasicProfile` it returns, or from its `.raw`, instead of passing `info=`.
- `load_crypto_profile`, argument `info`: removed; read the field as an attribute of the
  `CryptoAccount` it returns, or from its `.raw`, instead of passing `info=`.
- `load_investment_profile`, argument `info`: removed; read the field as an attribute of the
  `InvestmentProfile` it returns, or from its `.raw`, instead of passing `info=`.
- `load_portfolio_profile`, argument `info`: removed; read the field as an attribute of the
  `Portfolio` it returns, or from its `.raw`, instead of passing `info=`.
- `load_security_profile`, argument `info`: removed; read the field as an attribute of the
  `SecurityProfile` it returns, or from its `.raw`, instead of passing `info=`.
- `load_user_profile`, argument `info`: removed; read the field as an attribute of the
  `UserProfile` it returns, or from its `.raw`, instead of passing `info=`.
- `login`, argument `expiresIn`: removed; pass `expires_in` to the client instead:
  `greenrobin_stocks.Client(expires_in=86400)`.
- `login`, argument `mfa_code`: removed; Robinhood no longer offers TOTP login, and passing it
  raises `TypeError`. Drop it: approve the login in the Robinhood app, or type the SMS code when
  `login` asks for it.
- `login`, argument `pickle_name`: removed; pass it as `session_name` to the client instead:
  `greenrobin_stocks.Client(session_name="-work")`.
- `login`, argument `pickle_path`: removed; pass the directory as `session_path` to the client
  instead: `greenrobin_stocks.Client(session_path="/home/me/robinhood-sessions")`.
- `login`, argument `scope`: removed; pass `scope` to the client instead:
  `greenrobin_stocks.Client(scope="internal")`.
- `login`, argument `store_session`: removed; pass `store_session` to the client instead:
  `greenrobin_stocks.Client(store_session=False)`.
- `order`, argument `extendedHours`: removed; drop it, and on a limit order (`limit_price` without
  `stop_price`) pass `market_hours="extended_hours"` where you passed `extendedHours=True`. Any
  other order takes only `"regular_hours"`.
- `order`, argument `jsonify`: removed; drop it. A refused order raises `RequestRefusedError` with
  Robinhood's `status` and `body`.
- `order`, argument `limitPrice`: renamed to `limit_price`, keyword-only.
- `order`, argument `stopPrice`: renamed to `stop_price`, keyword-only.
- `order`, argument `timeInForce`: renamed to `time_in_force`, keyword-only.
- `order_buy_crypto_by_price`, argument `amountInDollars`: renamed to `amount_in_dollars`.
- `order_buy_crypto_by_price`, argument `jsonify`: removed; drop it. A refused order raises
  `RequestRefusedError` with Robinhood's `status` and `body`.
- `order_buy_crypto_by_price`, argument `timeInForce`: renamed to `time_in_force`, keyword-only.
- `order_buy_crypto_by_quantity`, argument `jsonify`: removed; drop it. A refused order raises
  `RequestRefusedError` with Robinhood's `status` and `body`.
- `order_buy_crypto_by_quantity`, argument `timeInForce`: renamed to `time_in_force`, keyword-only.
- `order_buy_crypto_limit`, argument `jsonify`: removed; drop it. A refused order raises
  `RequestRefusedError` with Robinhood's `status` and `body`.
- `order_buy_crypto_limit`, argument `limitPrice`: renamed to `limit_price`.
- `order_buy_crypto_limit`, argument `timeInForce`: renamed to `time_in_force`, keyword-only.
- `order_buy_crypto_limit_by_price`, argument `amountInDollars`: renamed to `amount_in_dollars`.
- `order_buy_crypto_limit_by_price`, argument `jsonify`: removed; drop it. A refused order raises
  `RequestRefusedError` with Robinhood's `status` and `body`.
- `order_buy_crypto_limit_by_price`, argument `limitPrice`: renamed to `limit_price`.
- `order_buy_crypto_limit_by_price`, argument `timeInForce`: renamed to `time_in_force`,
  keyword-only.
- `order_buy_fractional_by_price`, argument `amountInDollars`: renamed to `amount_in_dollars`.
- `order_buy_fractional_by_price`, argument `extendedHours`: removed; drop it. The method takes only
  `market_hours="regular_hours"` and raises `ValueError` for another session; to trade outside
  regular hours, use `order_buy_limit` with whole shares.
- `order_buy_fractional_by_price`, argument `jsonify`: removed; drop it. A refused order raises
  `RequestRefusedError` with Robinhood's `status` and `body`.
- `order_buy_fractional_by_price`, argument `timeInForce`: renamed to `time_in_force`,
  keyword-only.
- `order_buy_fractional_by_quantity`, argument `extendedHours`: removed; drop it. The method takes
  only `market_hours="regular_hours"` and raises `ValueError` for another session; to trade outside
  regular hours, use `order_buy_limit` with whole shares.
- `order_buy_fractional_by_quantity`, argument `jsonify`: removed; drop it. A refused order raises
  `RequestRefusedError` with Robinhood's `status` and `body`.
- `order_buy_fractional_by_quantity`, argument `timeInForce`: renamed to `time_in_force`,
  keyword-only.
- `order_buy_limit`, argument `extendedHours`: removed; pass `market_hours="extended_hours"` where
  you passed `extendedHours=True`, and drop `extendedHours=False`.
- `order_buy_limit`, argument `jsonify`: removed; drop it. A refused order raises
  `RequestRefusedError` with Robinhood's `status` and `body`.
- `order_buy_limit`, argument `limitPrice`: renamed to `limit_price`.
- `order_buy_limit`, argument `timeInForce`: renamed to `time_in_force`, keyword-only.
- `order_buy_market`, argument `extendedHours`: removed; drop it. The method takes only
  `market_hours="regular_hours"` and raises `ValueError` for another session; to trade outside
  regular hours, use `order_buy_limit`.
- `order_buy_market`, argument `jsonify`: removed; drop it. A refused order raises
  `RequestRefusedError` with Robinhood's `status` and `body`.
- `order_buy_market`, argument `timeInForce`: renamed to `time_in_force`, keyword-only.
- `order_buy_option_limit`, argument `creditOrDebit`: renamed to `credit_or_debit`.
- `order_buy_option_limit`, argument `expirationDate`: renamed to `expiration_date`, keyword-only.
- `order_buy_option_limit`, argument `jsonify`: removed; drop it. A refused order raises
  `RequestRefusedError` with Robinhood's `status` and `body`.
- `order_buy_option_limit`, argument `optionType`: renamed to `option_type`, keyword-only and now
  required: pass `option_type="call"` or `option_type="put"`; `"both"` is refused.
- `order_buy_option_limit`, argument `positionEffect`: renamed to `position_effect`.
- `order_buy_option_limit`, argument `timeInForce`: renamed to `time_in_force`, keyword-only.
- `order_buy_option_stop_limit`, argument `creditOrDebit`: renamed to `credit_or_debit`.
- `order_buy_option_stop_limit`, argument `expirationDate`: renamed to `expiration_date`,
  keyword-only.
- `order_buy_option_stop_limit`, argument `jsonify`: removed; drop it. A refused order raises
  `RequestRefusedError` with Robinhood's `status` and `body`.
- `order_buy_option_stop_limit`, argument `limitPrice`: renamed to `limit_price`.
- `order_buy_option_stop_limit`, argument `optionType`: renamed to `option_type`, keyword-only and
  now required: pass `option_type="call"` or `option_type="put"`; `"both"` is refused.
- `order_buy_option_stop_limit`, argument `positionEffect`: renamed to `position_effect`.
- `order_buy_option_stop_limit`, argument `stopPrice`: renamed to `stop_price`.
- `order_buy_option_stop_limit`, argument `timeInForce`: renamed to `time_in_force`, keyword-only.
- `order_buy_stop_limit`, argument `extendedHours`: removed; drop it. The method takes only
  `market_hours="regular_hours"` and raises `ValueError` for another session; to trade outside
  regular hours, use `order_buy_limit`.
- `order_buy_stop_limit`, argument `jsonify`: removed; drop it. A refused order raises
  `RequestRefusedError` with Robinhood's `status` and `body`.
- `order_buy_stop_limit`, argument `limitPrice`: renamed to `limit_price`.
- `order_buy_stop_limit`, argument `stopPrice`: renamed to `stop_price`.
- `order_buy_stop_limit`, argument `timeInForce`: renamed to `time_in_force`, keyword-only.
- `order_buy_stop_loss`, argument `extendedHours`: removed; drop it. The method takes only
  `market_hours="regular_hours"` and raises `ValueError` for another session; to trade outside
  regular hours, use `order_buy_limit`.
- `order_buy_stop_loss`, argument `jsonify`: removed; drop it. A refused order raises
  `RequestRefusedError` with Robinhood's `status` and `body`.
- `order_buy_stop_loss`, argument `stopPrice`: renamed to `stop_price`.
- `order_buy_stop_loss`, argument `timeInForce`: renamed to `time_in_force`, keyword-only.
- `order_buy_trailing_stop`, argument `extendedHours`: removed; drop it. The method takes only
  `market_hours="regular_hours"` and raises `ValueError` for another session; to trade outside
  regular hours, use `order_buy_limit`.
- `order_buy_trailing_stop`, argument `jsonify`: removed; drop it. A refused order raises
  `RequestRefusedError` with Robinhood's `status` and `body`.
- `order_buy_trailing_stop`, argument `timeInForce`: renamed to `time_in_force`, keyword-only.
- `order_buy_trailing_stop`, argument `trailAmount`: renamed to `trail_amount`.
- `order_buy_trailing_stop`, argument `trailType`: renamed to `trail_type`, keyword-only and now
  required: pass `trail_type="percentage"` for 3.4.0's default, a trail of `trail_amount` percent,
  or `trail_type="amount"` for a trail in dollars.
- `order_crypto`, argument `amountIn`: renamed to `amount_in`, keyword-only.
- `order_crypto`, argument `jsonify`: removed; drop it. A refused order raises
  `RequestRefusedError` with Robinhood's `status` and `body`.
- `order_crypto`, argument `limitPrice`: renamed to `limit_price`, keyword-only.
- `order_crypto`, argument `quantityOrPrice`: renamed to `quantity_or_price`.
- `order_crypto`, argument `timeInForce`: renamed to `time_in_force`, keyword-only.
- `order_option_credit_spread`, argument `jsonify`: removed; drop it. A refused order raises
  `RequestRefusedError` with Robinhood's `status` and `body`.
- `order_option_credit_spread`, argument `timeInForce`: renamed to `time_in_force`, keyword-only.
- `order_option_debit_spread`, argument `jsonify`: removed; drop it. A refused order raises
  `RequestRefusedError` with Robinhood's `status` and `body`.
- `order_option_debit_spread`, argument `timeInForce`: renamed to `time_in_force`, keyword-only.
- `order_option_spread`, argument `jsonify`: removed; drop it. A refused order raises
  `RequestRefusedError` with Robinhood's `status` and `body`.
- `order_option_spread`, argument `timeInForce`: renamed to `time_in_force`, keyword-only.
- `order_sell_crypto_by_price`, argument `amountInDollars`: renamed to `amount_in_dollars`.
- `order_sell_crypto_by_price`, argument `jsonify`: removed; drop it. A refused order raises
  `RequestRefusedError` with Robinhood's `status` and `body`.
- `order_sell_crypto_by_price`, argument `timeInForce`: renamed to `time_in_force`, keyword-only.
- `order_sell_crypto_by_quantity`, argument `jsonify`: removed; drop it. A refused order raises
  `RequestRefusedError` with Robinhood's `status` and `body`.
- `order_sell_crypto_by_quantity`, argument `timeInForce`: renamed to `time_in_force`,
  keyword-only.
- `order_sell_crypto_limit`, argument `jsonify`: removed; drop it. A refused order raises
  `RequestRefusedError` with Robinhood's `status` and `body`.
- `order_sell_crypto_limit`, argument `limitPrice`: renamed to `limit_price`.
- `order_sell_crypto_limit`, argument `timeInForce`: renamed to `time_in_force`, keyword-only.
- `order_sell_crypto_limit_by_price`, argument `amountInDollars`: renamed to `amount_in_dollars`.
- `order_sell_crypto_limit_by_price`, argument `jsonify`: removed; drop it. A refused order raises
  `RequestRefusedError` with Robinhood's `status` and `body`.
- `order_sell_crypto_limit_by_price`, argument `limitPrice`: renamed to `limit_price`.
- `order_sell_crypto_limit_by_price`, argument `timeInForce`: renamed to `time_in_force`,
  keyword-only.
- `order_sell_fractional_by_price`, argument `amountInDollars`: renamed to `amount_in_dollars`.
- `order_sell_fractional_by_price`, argument `extendedHours`: removed; drop it. The method takes
  only `market_hours="regular_hours"` and raises `ValueError` for another session; to trade outside
  regular hours, use `order_sell_limit` with whole shares.
- `order_sell_fractional_by_price`, argument `jsonify`: removed; drop it. A refused order raises
  `RequestRefusedError` with Robinhood's `status` and `body`.
- `order_sell_fractional_by_price`, argument `timeInForce`: renamed to `time_in_force`,
  keyword-only.
- `order_sell_fractional_by_quantity`, argument `extendedHours`: removed; drop it. The method takes
  only `market_hours="regular_hours"` and raises `ValueError` for another session; to trade outside
  regular hours, use `order_sell_limit` with whole shares.
- `order_sell_fractional_by_quantity`, argument `jsonify`: removed; drop it. A refused order raises
  `RequestRefusedError` with Robinhood's `status` and `body`.
- `order_sell_fractional_by_quantity`, argument `priceType`: removed; it had no effect, so drop it.
- `order_sell_fractional_by_quantity`, argument `timeInForce`: renamed to `time_in_force`,
  keyword-only.
- `order_sell_limit`, argument `extendedHours`: removed; pass `market_hours="extended_hours"` where
  you passed `extendedHours=True`, and drop `extendedHours=False`.
- `order_sell_limit`, argument `jsonify`: removed; drop it. A refused order raises
  `RequestRefusedError` with Robinhood's `status` and `body`.
- `order_sell_limit`, argument `limitPrice`: renamed to `limit_price`.
- `order_sell_limit`, argument `timeInForce`: renamed to `time_in_force`, keyword-only.
- `order_sell_market`, argument `extendedHours`: removed; drop it. The method takes only
  `market_hours="regular_hours"` and raises `ValueError` for another session; to trade outside
  regular hours, use `order_sell_limit`.
- `order_sell_market`, argument `jsonify`: removed; drop it. A refused order raises
  `RequestRefusedError` with Robinhood's `status` and `body`.
- `order_sell_market`, argument `timeInForce`: renamed to `time_in_force`, keyword-only.
- `order_sell_option_limit`, argument `creditOrDebit`: renamed to `credit_or_debit`.
- `order_sell_option_limit`, argument `expirationDate`: renamed to `expiration_date`, keyword-only.
- `order_sell_option_limit`, argument `jsonify`: removed; drop it. A refused order raises
  `RequestRefusedError` with Robinhood's `status` and `body`.
- `order_sell_option_limit`, argument `optionType`: renamed to `option_type`, keyword-only and now
  required: pass `option_type="call"` or `option_type="put"`; `"both"` is refused.
- `order_sell_option_limit`, argument `positionEffect`: renamed to `position_effect`.
- `order_sell_option_limit`, argument `timeInForce`: renamed to `time_in_force`, keyword-only.
- `order_sell_option_stop_limit`, argument `creditOrDebit`: renamed to `credit_or_debit`.
- `order_sell_option_stop_limit`, argument `expirationDate`: renamed to `expiration_date`,
  keyword-only.
- `order_sell_option_stop_limit`, argument `jsonify`: removed; drop it. A refused order raises
  `RequestRefusedError` with Robinhood's `status` and `body`.
- `order_sell_option_stop_limit`, argument `limitPrice`: renamed to `limit_price`.
- `order_sell_option_stop_limit`, argument `optionType`: renamed to `option_type`, keyword-only and
  now required: pass `option_type="call"` or `option_type="put"`; `"both"` is refused.
- `order_sell_option_stop_limit`, argument `positionEffect`: renamed to `position_effect`.
- `order_sell_option_stop_limit`, argument `stopPrice`: renamed to `stop_price`.
- `order_sell_option_stop_limit`, argument `timeInForce`: renamed to `time_in_force`, keyword-only.
- `order_sell_stop_limit`, argument `extendedHours`: removed; drop it. The method takes only
  `market_hours="regular_hours"` and raises `ValueError` for another session; to trade outside
  regular hours, use `order_sell_limit`.
- `order_sell_stop_limit`, argument `jsonify`: removed; drop it. A refused order raises
  `RequestRefusedError` with Robinhood's `status` and `body`.
- `order_sell_stop_limit`, argument `limitPrice`: renamed to `limit_price`.
- `order_sell_stop_limit`, argument `stopPrice`: renamed to `stop_price`.
- `order_sell_stop_limit`, argument `timeInForce`: renamed to `time_in_force`, keyword-only.
- `order_sell_stop_loss`, argument `extendedHours`: removed; drop it. The method takes only
  `market_hours="regular_hours"` and raises `ValueError` for another session; to trade outside
  regular hours, use `order_sell_limit`.
- `order_sell_stop_loss`, argument `jsonify`: removed; drop it. A refused order raises
  `RequestRefusedError` with Robinhood's `status` and `body`.
- `order_sell_stop_loss`, argument `stopPrice`: renamed to `stop_price`.
- `order_sell_stop_loss`, argument `timeInForce`: renamed to `time_in_force`, keyword-only.
- `order_sell_trailing_stop`, argument `extendedHours`: removed; drop it. The method takes only
  `market_hours="regular_hours"` and raises `ValueError` for another session; to trade outside
  regular hours, use `order_sell_limit`.
- `order_sell_trailing_stop`, argument `jsonify`: removed; drop it. A refused order raises
  `RequestRefusedError` with Robinhood's `status` and `body`.
- `order_sell_trailing_stop`, argument `timeInForce`: renamed to `time_in_force`, keyword-only.
- `order_sell_trailing_stop`, argument `trailAmount`: renamed to `trail_amount`.
- `order_sell_trailing_stop`, argument `trailType`: renamed to `trail_type`, keyword-only and now
  required: pass `trail_type="percentage"` for 3.4.0's default, a trail of `trail_amount` percent,
  or `trail_type="amount"` for a trail in dollars.
- `post_symbols_to_watchlist`, argument `inputSymbols`: renamed to `input_symbols`.
- `unlink_bank_account`, argument `id`: renamed to `bank_id`.
- `withdrawl_funds_to_bank_account`, argument `info`: removed; read the field as an attribute of
  the `BankTransfer` it returns, or from its `.raw`, instead of passing `info=`.
