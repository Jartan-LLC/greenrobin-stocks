# Migrating from robin_stocks 3.4.0

<!--
For later writers: add one list entry, or one rule section and its links in "Which rules
apply", and change nothing else.

A new breaking behaviour is one level-3 section under "Rules", placed after the other rules of
its topic and linked from the line of every topic whose calls it covers in "Which rules apply".
It leads with what to change,
shows a complete 3.4.0 snippet to find and a complete 4.0.0 snippet to write, each in a fenced
python block, puts further detail after the snippets, and names every exception it mentions. Its
heading is plain text, unique, with no vertical bar and no semicolon followed by a space.
tests/migration/trial.md's rule map names rule headings: rename one there too.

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

When the name the entry says changed (the function of a function entry, the argument of an
argument entry) has a row in the API convention's "Public names" table, the entry ends with a
link to that row's anchor, `name-` and the name with each `_` as `-`, one space after its last
full stop:

    - `request_get`: removed; nothing public replaces it. [Reason](api-convention.md#name-request-get).

tests/test_convention_pages.py checks that every such entry has its link and no other entry
has one.

For a removed `info` argument, "what to use instead" takes one of three forms, here for a
function that returns a list; for one model, "models it returns" becomes "it returns" and "their"
becomes "its":

    read the field as an attribute of the `Model` models it returns.
    read the field as an attribute of the `Model` models it returns, except `a` and `b`, which are only in their `.raw`.
    read the field as an attribute of the `Model` models it returns; the keys `Model`'s docstring names as not modelled are only in their `.raw`.

Use the first when the model's docstring keeps no key in `.raw`. The second lists exactly the
keys the docstring keeps there, those of a nested model as "except a quote's `a`, which is only in
that quote's `.raw`", and ends "when the answer holds them" for keys no read has shown. Use the
third when that list would be long; it may name a key a reader will look for as ", `a` among
them," after "not modelled". Every entry for one model reads the same. tests/migration/test_guide.py
checks each entry against the model's docstring.

Nothing else goes under those two headings.
-->

This page moves code written for robin_stocks 3.4.0 (`import robin_stocks.robinhood as rh`) to
greenrobin-stocks 4.0.0. Each rule says what to find in 3.4.0 code and what to write instead, so
you, or an AI agent you point at this page, can apply it across a codebase.
[Renamed and removed names](#renamed-and-removed-names) gives every renamed and removed function
and argument under its 3.4.0 name.

4.0.0 keeps no deprecated aliases: a 3.4.0 name that changed fails at once instead of warning
first. The [deprecation rule](support.md#deprecations) applies from 4.0.0 on. robin_stocks's
Gemini (`robin_stocks.gemini`) and TD Ameritrade (`robin_stocks.tda`) modules aren't carried
over: greenrobin-stocks covers Robinhood only.

In the snippets, `rh` is `robin_stocks.robinhood` in 3.4.0 code, and a logged-in
`greenrobin_stocks.Client` in 4.0.0 code. Every username, password, account number and amount in
them is made up.

The [changelog](https://github.com/Jartan-LLC/greenrobin-stocks/blob/main/CHANGELOG.md) lists every
change in 4.0.0, new methods included. [API changes](api-diff.md) gives what became of each name
the private 3.4.16 build exported, with the reason and the issue for each one removed or renamed,
and the signature of every 4.0.0 method.

## Which rules apply

Read the rules for the calls your code makes.

- **Setup and login**: [Create a Client and call its methods](#create-a-client-and-call-its-methods),
  [Pass login and session settings to the Client](#pass-login-and-session-settings-to-the-client),
  [Log in without mfa_code](#log-in-without-mfa_code),
  [Read the login state instead of the result of login](#read-the-login-state-instead-of-the-result-of-login),
  [Configure logging instead of set_output](#configure-logging-instead-of-set_output).
- **Results, errors and arguments**:
  [Read results as attributes, not dictionary keys](#read-results-as-attributes-not-dictionary-keys),
  [Use Decimal numbers and int counts as they are](#use-decimal-numbers-and-int-counts-as-they-are),
  [Catch exceptions instead of checking for None](#catch-exceptions-instead-of-checking-for-none),
  [Expect an exception when a lookup finds nothing](#expect-an-exception-when-a-lookup-finds-nothing),
  [Expect arguments to be checked before anything is sent](#expect-arguments-to-be-checked-before-anything-is-sent),
  [Pass options by keyword](#pass-options-by-keyword),
  [Pass numbers as str, Decimal or int](#pass-numbers-as-str-decimal-or-int).
- **Accounts**:
  [Name the account where the default account isn't the one you mean](#name-the-account-where-the-default-account-isnt-the-one-you-mean),
  [Read holdings and account profiles as models of one account](#read-holdings-and-account-profiles-as-models-of-one-account),
  [Read the portfolio history from its points](#read-the-portfolio-history-from-its-points).
- **Stock and option orders**:
  [Look before sending an order or transfer again](#look-before-sending-an-order-or-transfer-again),
  [Pass gtc to keep an order open after the close](#pass-gtc-to-keep-an-order-open-after-the-close),
  [Decide what to do with a price or quantity off its increment](#decide-what-to-do-with-a-price-or-quantity-off-its-increment),
  [Use market_hours for stock orders outside regular hours](#use-market_hours-for-stock-orders-outside-regular-hours),
  [Pass trail_type to trailing stops](#pass-trail_type-to-trailing-stops),
  [Expect open-order reads to cover 365 days and cancel-all to try every open order](#expect-open-order-reads-to-cover-365-days-and-cancel-all-to-try-every-open-order).
- **Options**:
  [Put the symbol first in single-leg option orders](#put-the-symbol-first-in-single-leg-option-orders),
  [Put the symbol first in option spreads](#put-the-symbol-first-in-option-spreads),
  [Read option market data as a flat list](#read-option-market-data-as-a-flat-list).
- **Crypto**: [Pass side after the amount to order_crypto](#pass-side-after-the-amount-to-order_crypto),
  [Look before sending an order or transfer again](#look-before-sending-an-order-or-transfer-again),
  [Pass gtc to keep an order open after the close](#pass-gtc-to-keep-an-order-open-after-the-close),
  [Decide what to do with a price or quantity off its increment](#decide-what-to-do-with-a-price-or-quantity-off-its-increment),
  [Expect open-order reads to cover 365 days and cancel-all to try every open order](#expect-open-order-reads-to-cover-365-days-and-cancel-all-to-try-every-open-order).
- **Bank transfers**:
  [Pass transfer amounts with two decimal places and the bank account URL](#pass-transfer-amounts-with-two-decimal-places-and-the-bank-account-url),
  [Look before sending an order or transfer again](#look-before-sending-an-order-or-transfer-again).
- **Market data, watchlists and files**:
  [Read stock historicals as one series per symbol](#read-stock-historicals-as-one-series-per-symbol),
  [Name the watchlist](#name-the-watchlist),
  [Use the path a download or export returns](#use-the-path-a-download-or-export-returns).

## Rules

### Create a Client and call its methods

Install `greenrobin-stocks` on Python 3.11 or later: `pip install greenrobin-stocks`. `requests`,
`pyotp`, `python-dotenv` and `cryptography`, which 3.4.0 installed, are no longer installed with
it, so install any of them your own code imports.

Replace `import robin_stocks.robinhood as rh` with `import greenrobin_stocks`, create one client
with `rh = greenrobin_stocks.Client()` before the first call, and call each 3.4.0 function as a
method of that client, under the name the lists below give it. For asyncio code, create
`rh = greenrobin_stocks.AsyncClient()` instead and `await` each call: it has the same methods,
arguments and results.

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

- **Certificates.** 4.0.0 no longer trusts certifi's certificate bundle or reads
  `REQUESTS_CA_BUNDLE`. The client trusts the certificates in `SSL_CERT_FILE` or `SSL_CERT_DIR`
  when either is set, and otherwise the system's certificate store. Where you set
  `REQUESTS_CA_BUNDLE`, set `SSL_CERT_FILE` instead, or pass an `http_client` built with
  `verify=` set to an `ssl.SSLContext`.
- **Submodules.** The package has no module-level functions and no public submodules:
  `robin_stocks.robinhood.account`, `authentication`, `crypto`, `export`, `globals`, `helper`,
  `markets`, `options`, `orders`, `profiles`, `stocks` and `urls` have no counterpart. Where you
  called `id_for_stock`, `id_for_chain`, `id_for_option` or `id_for_group`, read the id from what
  a lookup returns, such as `rh.get_stock_quote_by_symbol("AAPL").instrument_id` or
  `rh.get_chains("AAPL").id`.
- **Names on the package.** A name the private 3.4.16 build exported, used on the package, such
  as `greenrobin_stocks.login(...)` or `from greenrobin_stocks import get_quotes`, raises an
  `ImportError` (also a `GreenrobinStocksError`) naming `Client` and this page.
  `hasattr(greenrobin_stocks, name)` and `getattr(greenrobin_stocks, name, default)` raise it too
  for such a name, instead of returning `False` or the default. Any other missing name, such as
  `set_output`, raises an `AttributeError`.
- **Several clients.** Clients in one process are independent: each holds its own login and
  session.

### Pass login and session settings to the Client

Pass `login`'s `expiresIn`, `scope`, `store_session`, `pickle_path` and `pickle_name` to
`greenrobin_stocks.Client(...)`, or to `AsyncClient`, as `expires_in`, `scope`, `store_session`,
`session_dir` and `session_name`. A setting of the wrong type raises `TypeError`, and an unusable
value `ValueError`, when the client is built.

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
    session_dir="/home/me/robinhood-sessions",
    session_name="-work",
)
rh.login("<username>", "<password>")
```

- **The session file is JSON.** It is `robinhood<session_name>.session.json` in `session_dir`
  (`~/.tokens` by default), readable only by you. An old `robinhood*.pickle` file is ignored, so
  the first login after upgrading is a full one, with the app approval or SMS code; delete the
  old file afterwards.
- **`store_session=False` no longer deletes the file.** The client keeps its session in memory
  and neither reads, writes nor deletes a session file, so every login is a full one.
- **A session file others can read warns; `session_name` is a name, not a path.** Loading a
  session file that group or others can read, or that you don't own, logs a WARNING naming the
  file and `chmod 600`, and still loads it. A `pickle_name` holding `/`, `..` or the system's
  path separator (`\` on Windows) passed on as `session_name` raises `ValueError` when the
  client is built: keep the directory in `session_dir`.
- **One session file per account.** 3.4.0 reused a stored session whatever username `login` was
  given. In 4.0.0 the file records the username of the full login that wrote it, and `login`
  given a username raises `SessionUsernameMismatchError` before sending anything when the file
  records another username (compared without regard to case or surrounding spaces) or none, such
  as a file `login_with_tokens` wrote. Where your code logs in to several accounts, give each
  account's client its own `session_name` or `session_dir`.
  [SessionUsernameMismatchError](error-handling.md#sessionusernamemismatcherror) lists every
  case that raises it.
- **New session errors.** With storing on, a session file, lock file or directory that can't be
  read, created or locked makes `login()`, `refresh_token()` and a call due for renewal raise
  `OSError` before Robinhood issues or rotates any token. When Robinhood answers a session
  refresh 429 or 503, calls that need a renewal raise `RetryLaterError` for as long as
  `Retry-After` asks, at least 60 seconds and at most 900 seconds (15 minutes).
  [The session file](authentication.md#the-session-file) and
  [Renewal during use](authentication.md#renewal-during-use) give the details.
- **A leading `~` is the home directory.** In 3.4.0 a `pickle_path` starting with `~`, such as
  `"~/.tokens"`, named a directory called `~` in the working directory. `session_dir` expands a
  leading `~` or `~user` to that home directory, and one that can't be expanded raises
  `RuntimeError` when the client is built. A session file under the old `./~` directory is not
  read, so the first login after upgrading is a full one. That old file holds the account's
  tokens: delete it.

### Log in without mfa_code

Drop `mfa_code` from `login`, and the TOTP secret and `pyotp` code that produced it: passing
`mfa_code` raises `TypeError` and sends nothing. Users of the upstream robin_stocks library report
that Robinhood has dropped authenticator apps (TOTP); greenrobin-stocks hasn't checked this
against Robinhood.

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

When Robinhood asks to verify the login, `login` logs a WARNING asking you to approve it in the
Robinhood app and waits up to 120 seconds; with no approval, it asks on standard input for the
code Robinhood sends by SMS. `force_sms=True` asks for the SMS code from the start. `login` also
asks on standard input for a username or password you leave out.

An unattended script logs in once by hand and reuses the session file after that: a login from a
stored session Robinhood accepts needs no approval.

### Read the login state instead of the result of login

`login` returns `None`, where 3.4.0 returned a dictionary of the token and its type. Catch the
exception a failed login raises, and read the client's state with `rh.get_login_state()`: its
`logged_in`, its `kind` (a `LoginKind`) and its `session_file`.

Find:

```python
result = rh.login("<username>", "<password>")
if not result or "access_token" not in result:
    print("login failed")
```

Write:

```python
from greenrobin_stocks import GreenrobinStocksError

try:
    rh.login("<username>", "<password>")
except (GreenrobinStocksError, OSError, EOFError) as error:
    print("login failed:", error)
print(rh.get_login_state().logged_in)
```

A failed login raises, and except for a `TypeError` leaves the client logged out with no session
file written:

- `TypeError` when `username`, `password` or `gr_token` isn't a `str` or `None`, or `force_sms`
  isn't a `bool`; the message names the argument, and nothing is sent or changed.
- `SessionUsernameMismatchError` when, with `store_session` on, the session file records
  another username than the one given, or none; the file is left as it is.
- `RequestRefusedError` when Robinhood refuses it; its `status` and `body` hold Robinhood's
  answer.
- `VerificationTimeoutError` when the verification isn't completed in time; its `step` names the
  step that ran out: `"challenge read"`, `"app approval"`, `"verification code"`,
  `"workflow completion"` or `"re-login"`. It is not a `RequestFailedError`.
- `UnexpectedResponseError` when Robinhood's answer is one the login can't use.
- `RetryLaterError` when Robinhood answers a request of the login 429 or 503.
- Another `RequestFailedError`, such as `RequestTimeoutError`, when another request of the login
  fails.
- `OSError` when, with `store_session` on, the session file, its lock file or their directory
  can't be read, created or locked.
- `EOFError` when standard input ends while `login` asks for the username, the password or a
  code, as in a job with nothing on standard input.

`GreenrobinStocksError` catches each of these except `TypeError`, `OSError` and `EOFError`.
`OSError` and `EOFError` are built-in, so the snippet names them too; a `TypeError` means an
argument of the wrong type and is left uncaught.

`logout()` sends nothing, keeps the session file, and raises `LoginRequiredError` on a client that
isn't logged in.

### Configure logging instead of set_output

`set_output` and `get_output` are gone: messages go to the `greenrobin_stocks` logger (Python's
`logging`), or a child named after its module, instead of being printed. To quiet the library, set
the level of its logger. A quieter level than WARNING also hides the app-approval prompt during
`login`.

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

The library attaches no handler, sets no level and configures no root logger, so unconfigured
Python writes WARNING and above, such as the app-approval prompt, to standard error. To see the
rest, attach a handler, such as `logging.basicConfig(level=logging.INFO)`. [Logging](logging.md)
describes the loggers and levels.

### Read results as attributes, not dictionary keys

Results are models instead of dictionaries: read `quote.ask_price`, not `quote["ask_price"]`. A
list result is a list of models. The `info=` argument is gone from every method that had it: read
the field as an attribute of the result instead.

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

- A field that is absent, null or `""` reads `None`.
- `.raw` keeps the payload as Robinhood sent it, fields the model doesn't declare included.
- A value the library can't read raises `UnreadableFieldError` naming the model and the field. A
  read that returns a whole list, such as `get_all_stock_orders`, raises it for any record it
  can't read.

### Use Decimal numbers and int counts as they are

Drop the `float(...)` and `int(...)` conversions of values you read: every number in a result is
an exact `decimal.Decimal`, and every count an `int`. A stock's or an option's volume, such as
`get_fundamentals`', is an `int`; a watchlist item's volume is a `Decimal`, since the item may
not be a stock. A field Robinhood leaves out is `None`, so check for it before doing arithmetic.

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

Dates read as `datetime.date`, timestamps as aware `datetime.datetime` and booleans as `bool`.
Totals the library computes, such as `get_total_dividends()`, are `Decimal` too.

### Catch exceptions instead of checking for None

Every failure raises, where 3.4.0 returned `None`, `[None]`, a partial list or Robinhood's
rejection body: replace those checks with `try` and `except`. The order methods' `jsonify`
argument is gone: drop it.

An order whose `RequestRefusedError` has no `status`, or a 4xx `status` other than 408 or 409, was
refused and not placed. After any other `RequestFailedError` from an order method (another
`status`, a timeout, a dropped connection or an unreadable reply), the order may have been placed:
read the orders before placing it again, as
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
    if isinstance(error, RequestRefusedError) and (
        error.status is None or (400 <= error.status < 500 and error.status not in (408, 409))
    ):
        print("order refused:", error.status, error.body)
    else:
        print("order may have been placed; read the orders first:", error)
```

| Exception | Raised when |
| --- | --- |
| `RequestRefusedError` | Robinhood answers with a status outside 200 to 299; `status` and `body` hold its answer. |
| `UnexpectedResponseError` | A 2xx answer the call can't use, such as one that isn't JSON or a page without its `results` list. |
| `RequestTimeoutError` | A request times out. |
| `ConnectionFailedError` | Any other transport failure. |
| `CancelAllError` | A cancel-all had a failed cancel, or an open order it couldn't cancel. |
| `IncompleteResponseError` | A record lacks a field the call needs. |
| `UnreadableFieldError` | A field's value can't be read, or an answer that should be one record isn't a JSON object. |

- The first five are `RequestFailedError`s. `IncompleteResponseError` and
  `UnreadableFieldError` are not: Robinhood's data changed shape, and retrying won't help. Report
  it on the [issue tracker](https://github.com/Jartan-LLC/greenrobin-stocks/issues).
- `GreenrobinStocksError` catches every error the library defines.

The order lookups (`get_stock_order_info`, `get_option_order_info`, `get_crypto_order_info`
and `get_crypto_api_order_info`) raise `UnexpectedResponseError` when Robinhood's 2xx answer is
an object with no order id: catch it instead of checking the order's `id` for `None`.

[Error handling](error-handling.md) describes each exception.

### Expect an exception when a lookup finds nothing

A call that looks up what you name raises when nothing matches. Catch the error where your code
checked for an empty result.

| Looked up | Raises |
| --- | --- |
| A symbol | `UnknownSymbolError` |
| An option | `OptionNotFoundError` or `AmbiguousOptionError` |
| A symbol's option chain, for a symbol without one | `NoTradableChainError`; the `find_options_by_*` methods give a `NoTradableChain` entry instead |
| A crypto pair | `UnknownCryptoPairError` |
| A market | `UnknownMarketError` |
| A watchlist | `UnknownWatchlistError` or `AmbiguousWatchlistError` |

`get_ratings`, `get_events`, `get_splits`, `get_earnings` and `get_news` raise
`UnknownSymbolError` instead of returning `""`, `None` or an empty list.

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

- A read for several symbols keeps going: each symbol Robinhood doesn't know is an
  `UnknownSymbol` entry, with its `symbol`, in its place in the order asked, instead of being
  dropped.
- `get_latest_price` returns `list[Decimal | UnknownSymbol | NoPrice]`: a symbol whose quote lacks
  the price read gets `NoPrice(symbol, field)` in its place, where 3.4.0 returned `None` there.
- A search that filters, such as the `find_options_*` methods, returns `[]` when nothing matches.

### Expect arguments to be checked before anything is sent

A malformed symbol, id, date, account number or choice raises `TypeError` or `ValueError` naming
the argument, before any request. `find_stock_orders` refuses a keyword that isn't a field of
`StockOrder` with `ValueError`, and compares number fields as numbers, so `quantity="1"` matches a
quantity Robinhood sends as `"1.00000000"`. A field that holds a list or a nested record, such as
`executions` or `executed_notional`, takes only `None`: any other value raises `TypeError`.

Find:

```python
orders = rh.find_stock_orders(symbol="AAPL", quantity="1.00000000")
```

Write:

```python
orders = rh.find_stock_orders(symbol="AAPL", quantity="1")
```

- **Calendar days.** The `date` of `get_market_hours` and `get_market_next_open_hours_after_date`
  and every option `expiration_date`, a spread leg's included, take a `"YYYY-MM-DD"` string or a
  `datetime.date`. A `datetime.datetime` raises `TypeError`, so pass its `.date()`.
- **Order history start.** The `start_date` of `get_all_stock_orders` and `get_all_option_orders`
  takes a string, an aware `datetime.datetime`, sent in UTC, or a `datetime.date`, meaning
  midnight UTC that day. A naive `datetime` raises `TypeError`: give it a `tzinfo`. An empty or
  blank `start_date` raises `ValueError`: to read the whole history, as `start_date=""` did in
  3.4.0, leave it out.
- **Historicals.** In `get_stock_historicals`, `get_crypto_historicals` and
  `get_option_historicals`, an `interval`, `span` or `bounds` that isn't a `str`, `None` included,
  raises `TypeError`, and one outside the accepted values raises `ValueError`. Extended or trading
  bounds without `span="day"` raise `ValueError` in `get_stock_historicals` and
  `get_crypto_historicals`; `get_option_historicals` refuses only `bounds="trading"` without
  `span="day"`, and takes `bounds="extended"` with every span. A `span` of
  `get_historical_portfolio` that isn't a `str`, `None` included, raises `TypeError`, and one
  outside the values it takes raises `ValueError`.
- **URLs.** `get_instrument_by_url`, `get_name_by_url` and `get_symbol_by_url` take only an https
  instrument URL on a Robinhood host, and `download_document` only an https URL on
  `robinhood.com` or a subdomain.
- **Choices.** A choice argument of an order method, such as `side`, `time_in_force`,
  `market_hours` or `amount_in`, that isn't a `str` raises `TypeError`; a `str` the method doesn't
  take raises `ValueError`, which lists the values it takes.
- **Option tradability.** A single-leg option order or spread leg that opens a position raises
  `ValueError` when its option's `tradability` isn't `"tradable"`, after the option's lookup and
  before the order is sent; 3.4.0 sent it. A closing order is sent whatever the tradability.
- **Read choices.** A choice argument of a method that reads follows the rule **Choices** gives
  for an order method: one that isn't a `str` raises `TypeError`, `None` included unless `None` is
  its default, and a `str` the method doesn't take raises `ValueError`. So `price_type` of
  `get_latest_price` raises `TypeError` for a value that is neither `None` nor a `str`, and
  `type_profit` of `find_options_by_specific_profitability` for a value that isn't a `str`, `None`
  included.
- **Option strikes.** The `strike` of a single-leg option order or of a spread leg must be
  greater than zero: a strike at or below zero raises `ValueError` naming it, `strike` or
  `spread[i].strike`, before any request.
- **Option read strikes.** The `strike_price` of `find_tradable_options`,
  `get_option_instrument_data`, `get_option_market_data`, `get_option_historicals` and the
  `find_options_by_*` methods taking one must be greater than zero: one at or below zero raises
  `ValueError` naming `strike_price`, before any request.
- **Profit bounds.** `profit_floor` and `profit_ceiling` of
  `find_options_by_specific_profitability` are fractions from 0 to 1, as the `OptionQuote`
  chances are: write `0.2`, not `20`. A bound outside that range raises `ValueError` naming it,
  before any request.
- **Flags.** `with_dividends` of `build_holdings` and `build_all_holdings`, and
  `include_extended_hours` of `get_latest_price`, take a `bool` only: another value, `0`, `1`,
  `"false"` and `None` included, raises `TypeError` before any request.

### Pass options by keyword

Every argument that has a default is keyword-only, except `login`'s `username` and `password`, and
so are `expiration_date`, `strike` and `option_type` of the single-leg option order methods,
`trail_type` of the trailing-stop methods and `spread` of the spread methods. A positional call
raises `TypeError`. Pass each of these by its 4.0.0 name, as the [Arguments](#arguments) list
gives it.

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

### Pass numbers as str, Decimal or int

Pass a number sent to Robinhood (a price, quantity, amount, strike or trail) as a `str`, such as
`"150.25"`, a `decimal.Decimal`, such as `Decimal("150.25")`, or an `int`. A `float` or a `bool`
raises `TypeError` saying how to pass it, and zero or a negative number raises `ValueError`, before
anything is sent.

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

### Name the account where the default account isn't the one you mean

Every method that takes `account_number` and is given none reads or acts on the default account: the
one Robinhood marks as the default, wherever it is listed. The CHANGELOG's Breaking entries say,
method by method, what 3.4.0 did given none. With only one listed account, that account is used
whether or not Robinhood marks it, so the `is_default` printed below can show `False` for the
account used. It raises `DefaultAccountError` when Robinhood lists no account, or lists several and
marks none or several. Where you meant another account, pass its `account_number`;
`rh.get_all_accounts()` lists every account, several individual accounts and IRAs included. A
number the listing doesn't hold raises `ValueError`.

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

The list reads, the exports and the cancel-alls read the default account too. To read several
accounts, pass them as a list, tuple or other sequence.

Find:

```python
documents = rh.get_documents()
```

Write:

```python
documents = rh.get_documents(
    account_number=[a.account_number for a in rh.get_all_accounts() if a.account_number]
)
```

`Account.account_number` can be `None`, so the list leaves those out. Documents are the one family
known to narrow: 3.4.0's `get_documents()` and `download_all_documents()` gave and saved every
account's documents, and give and save the default account's only now. For option positions, option
orders, option events and dividends, pass every account to be sure of reading them all.

`get_events` takes `account_number` too, and now needs a logged-in client: it raises
`LoginRequiredError` without one (not a `RequestFailedError`, so `except RequestFailedError` doesn't
catch it). The CHANGELOG's `get_events` entry gives the rest.

A stock or option order, spreads and tax-lot sells included, names its account by the URL
Robinhood's account listing gives it. When that URL doesn't name the account's number, the order
raises `UnreadableFieldError` naming `Account.url` after reading the listing, and no order is
sent.

### Read holdings and account profiles as models of one account

`build_holdings` returns a dictionary of `StockHolding` models keyed by symbol, for one account (the
given or the default). `load_account_profile` and `load_portfolio_profile` return one `Account` or
`Portfolio`; where you passed `dataType` to list the accounts, call `rh.get_all_accounts()`.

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

- `StockHolding` values are unrounded `Decimal`s. A delisted stock is kept, with `instrument_state`
  `"inactive"` and no market values, instead of being dropped.
- `percent_change` and `intraday_percent_change` are `None` instead of `0.00` when
  `average_buy_price`, or the average price paid today, is `0`: a position with no shares bought
  today has no `intraday_percent_change`, so check for `None` before comparing either.
- `build_account_summary`, 3.4.0's `build_user_profile`, measures the same one account.
- `get_total_dividends` counts paid and reinvested dividends only.
- `get_dividends_by_instrument(instrument, dividend_data)` takes the `Dividend` models
  `rh.get_dividends()` returns and sends no request. `instrument` is the instrument URL a
  dividend names (`Dividend.instrument`), checked first: a symbol such as `"AAPL"` or another URL
  raises `ValueError`, and a value that isn't a `str` raises `TypeError`.
- The investment profile's net-worth and income ranges are text, as Robinhood sends them.
- `rh.load_unified_account()`, 3.4.0's `load_phoenix_account`, reads Robinhood's bonfire host
  instead of phoenix.robinhood.com, which no longer answers, and returns one account's
  `UnifiedAccount` (the default account's, or `account_number=`'s) instead of the answer's
  dictionaries; amounts are `Money` models whose `amount` is a `Decimal`.
- The `total_dividend` key of `build_holdings(with_dividends=True)` and
  `get_dividends_by_instrument` is now `first_dividend_amount`, on `StockHolding` and
  `DividendSummary`: it holds the amount of the stock's first listed dividend, not a total. The
  total of the paid and reinvested dividends is `amount_paid_to_date`.
- `StockHolding.price`, like `get_latest_price` by default, takes
  `last_extended_hours_trade_price`, which carries no time, only when the quote has no last trade
  and no non-regular-hours trade. 3.4.0 took it whenever it was present, over a later last trade.

### Read the portfolio history from its points

`get_historical_portfolio` reads Robinhood's portfolio performance chart. It takes `span` and
`account_number` only, and its series holds `points`, each a `PortfolioHistoricalPoint`, instead
of `equity_historicals`. Each amount on a point is a `Money`: read its `.amount`.

Find:

```python
history = rh.get_historical_portfolio(interval="hour", span="week", bounds="regular")
equities = [float(bar["close_equity"]) for bar in history["equity_historicals"]]
previous_close = float(history["previous_close_equity"])
```

Write:

```python
history = rh.get_historical_portfolio(span="week")
equities = [point.dollar_value.amount for point in history.points]
previous_close = rh.load_portfolio_profile().equity_previous_close
```

- Where you read these keys of 3.4.0's answer, read instead:
  - `equity_historicals`: `points`.
  - `span`: `display_span`, Robinhood's echo of the span asked.
  - `previous_close_equity`: `load_portfolio_profile(account_number=…).equity_previous_close`,
    for the same account.
  - `adjusted_previous_close_equity`:
    `load_portfolio_profile(account_number=…).adjusted_equity_previous_close`, for the same
    account.
  - `total_return`: the last point's `dollar_value_for_return.amount`, Robinhood's return.
    [Limitations](project:limitations.md#portfolio-history) says how it compared with the
    equity and the previous close in the reads so far.
  - A bar's `begins_at`: the point's `timestamp`. Whether it marks the start of an interval, as
    `begins_at` did, is unknown.
  - A bar's `close_equity`: the point's `dollar_value.amount`, one equity per point.
  - `interval`, `bounds`, `open_time`, `open_equity`, `adjusted_open_equity`, and a bar's
    `open_equity`, `adjusted_open_equity`, `adjusted_close_equity`, `net_return`,
    `open_market_value`, `close_market_value` and `session`: no counterpart. The chart's first
    point is `points[0]`; in the reads so far, on `day` it was about midnight New York time, not
    the open. The change between two points is the difference of their `dollar_value.amount`,
    and in the reads so far `dollar_value` was the account's equity, cash included, not the
    market value of its positions.
- `span` takes `day`, `week`, `month`, `3month`, `ytd`, `year` and `all`. `5year` raises
  `ValueError` before any request: in the reads so far, Robinhood answered it with one day's
  chart.
- 3.4.0's default `bounds="regular"` asked for regular hours. In the reads so far, the `day`
  and `week` histories held points outside the regular session, overnight included. To keep
  regular hours, keep the points from 09:30 to 16:00 New York time. On a half day the market
  closes at 13:00; `get_market_hours(market, date).closes_at` gives each day's close.
- `timestamp` is an aware `datetime` in UTC.

### Look before sending an order or transfer again

An order, transfer, cancel or other request that changes something is sent once, never again
after a timeout, a dropped connection or an error status; the one resend is after a 401 that
renewed the session. Replace a retry loop around an order with a look at the orders.

After `RequestTimeoutError`, `ConnectionFailedError`, `UnexpectedResponseError` (an order whose POST
went through but whose reply can't be read), or a `RequestRefusedError` with a `status` other than
a 4xx, or with a 408 or 409, the order or transfer may have been made. Before placing it again,
read the bank transfers, or the open orders and the recent order history (`get_all_stock_orders`
or `get_all_option_orders`, called with the `account_number` the order was placed with, or
`get_all_crypto_orders`). An order that filled meanwhile is no longer open, so only the history
shows it.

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
    if isinstance(error, RequestRefusedError) and (
        error.status is None or (400 <= error.status < 500 and error.status not in (408, 409))
    ):
        raise
    open_orders = rh.get_all_open_stock_orders()
    order_history = rh.get_all_stock_orders()
    # Place the order again only if neither list holds it.
```

- From a stock, option or crypto order method, `RequestTimeoutError`, `ConnectionFailedError` and a
  `RequestRefusedError` with a status other than a 4xx, or with a 408 or 409, carry a note saying
  the order may have been placed, in `__notes__` and printed with the traceback but not in
  `str(error)`. One raised before the POST was sent, such as for a refused connection, carries
  none, nor does a `RequestRefusedError` with no status, whose order was refused. An
  `UnexpectedResponseError` from an order says so in its message.
- A crypto order-placement method, like every other order method, raises
  `UnexpectedResponseError` for a success reply with no body: the order may have been placed, so
  read the open orders and the recent order history before placing it again.
- A redirect that keeps the method (a 307 or 308, or a 301 to a PATCH or DELETE) and would
  send an order's or transfer's POST, PATCH or DELETE, with its body, to a URL other than an
  `https` Robinhood host raises `RequestRefusedError` with the redirect's status, and nothing is
  sent to that URL. Robinhood got the request first, so the
  order or transfer may have been made: look as above before sending it again.
- A bank deposit, bank withdrawal or internal transfer whose success reply names an account other
  than the one asked for raises `UnexpectedResponseError`, and the transfer may have been made:
  read the bank transfers, or `get_unified_transfers()` for an internal transfer, before sending
  it again.
- A single cancel (`cancel_stock_order`, `cancel_option_order` or `cancel_crypto_order`) that
  fails once its POST was sent, other than by a 4xx refusal that isn't a 408 or 409, carries
  the note "The cancel may have been accepted, so read the order back before cancelling it
  again." in `__notes__`. Read the order back, with `get_stock_order_info`,
  `get_option_order_info` or `get_crypto_order_info`, before cancelling it again. The cancels a
  cancel-all sends carry no note: its `CancelAllError` counts each one that failed.
- Each stock, option and app crypto order method, `deposit_funds_to_robinhood_account` and
  `withdraw_funds_to_bank_account` take a keyword-only `ref_id`, a UUID in lower case with
  hyphens; without one, the library draws one. The exception after which the order may
  have been placed or the transfer made holds the `ref_id` sent as its `ref_id`, and its note or
  message now ends "; its ref_id is <ref_id>". Look the order or transfer up by that `ref_id`
  before sending it again: `find_stock_orders(ref_id=...)`, the `ref_id` of each `OptionOrder`,
  `CryptoOrder` or `BankTransfer` read. Whether Robinhood deduplicates a resent or reused
  `ref_id` is unknown, so don't rely on it.

### Pass gtc to keep an order open after the close

Every stock and option order method defaults to `time_in_force="gfd"` (good for the day), where
3.4.0 defaulted to `"gtc"` (good till cancelled). A stock or option order placed without
`time_in_force` expires at the close: a stop-loss, stop-limit or trailing stop, or a limit order,
that stayed in place across days in 3.4.0 is gone the next morning. To keep an order open until it
fills or you cancel it, pass `time_in_force="gtc"` to its method.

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
    "2.50",
    expiration_date="2026-12-18",
    strike="200",
    option_type="call",
    time_in_force="gtc",
)
```

- `order_buy_fractional_by_quantity`, `order_buy_fractional_by_price`,
  `order_sell_fractional_by_quantity` and `order_sell_fractional_by_price` already defaulted to
  `"gfd"` in 3.4.0.
- A stock or option market order given `"gtc"` raises `ValueError` before anything is sent.
- Crypto orders, `order_crypto` and the `order_buy_crypto_` and `order_sell_crypto_` methods, keep
  `"gtc"` as their default, a crypto market order included, and take no other value: another
  `time_in_force`, such as `"gfd"`, raises `ValueError` before anything is sent, where 3.4.0 sent
  it. Drop the argument or pass `"gtc"`; `"GTC"` is taken too. A crypto call that passes no
  `time_in_force`, or `"gtc"`, needs no change.

### Decide what to do with a price or quantity off its increment

4.0.0 never rounds a price or quantity you pass. One that isn't on the increment Robinhood accepts
raises `ValueError` before anything is sent, where 3.4.0 rounded it or sent it as given.

There is no mechanical fix: decide, for each such call, whether to place the order at a price or
quantity on the increment that you choose, or not to place it, and handle the `ValueError` that
reports it.

| Value | Increment |
| --- | --- |
| Stock price | At most 4 decimal places below $1 and 2 from $1 up, on the instrument's tick. |
| Stock quantity | At most 6 decimal places; a fractional quantity only on a market order in regular hours. |
| `order_buy_fractional_by_price` and `order_sell_fractional_by_price` amount | Whole cents. |
| Option price | The option's tick, never finer than a cent. |
| Crypto price and quantity | The pair's increments. |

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

A spread's net price below $3.00 must also be a multiple of the multi-leg tick
(`min_ticks_multileg`) of each chain its legs sit on, not of its legs' ticks, or whole cents where
no chain gives one, where 3.4.0 sent any net price; one off it raises `ValueError` after the
chains are read, and no order is sent. At or above $3.00 it must be a multiple of the multi-leg
tick (`min_ticks_multileg`) of each chain its legs sit on, or whole cents where no chain gives
one; one off it raises `ValueError` after the chains are read, and no order is sent.

### Use market_hours for stock orders outside regular hours

`market_hours` is the one argument for the session a stock order trades in: `"regular_hours"`, the
default, `"extended_hours"` or `"all_day_hours"`. Only a limit order takes a session other than
`"regular_hours"`: `order_buy_limit`, `order_sell_limit`, or `order` given `limit_price` without
`stop_price`.

- On those, pass `market_hours="extended_hours"` where you passed `extendedHours=True`.
- On any other stock order, drop `extendedHours=True`: another session raises `ValueError` before
  anything is sent. Place a limit order where the order must trade outside regular hours.
- Drop `extendedHours=False` everywhere.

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

- `order_sell_market` defaults to `time_in_force="gfd"`, and `"gtc"` on a market sell is refused.
- A by-dollar amount must be at least $1. `order_buy_fractional_by_price` and
  `order_sell_fractional_by_price` send Robinhood's dollar-based order: the amount, in whole
  cents, and no quantity; Robinhood sizes the order. Read the order with `get_stock_order_info`
  for the quantity it filled.
- Stop-loss and stop-limit buys no longer carry the market-buy price collar, and trailing stops
  are computed from the last regular-hours trade price.

### Pass trail_type to trailing stops

`order_buy_trailing_stop`, `order_sell_trailing_stop` and `order_trailing_stop` require
`trail_type`, keyword-only: `"percentage"` for a trail of `trail_amount` percent of the price,
or `"amount"` for a trail of `trail_amount` dollars. A call without `trail_type` raises
`TypeError` before anything is sent. 3.4.0 defaulted it to `"percentage"`, so
`order_sell_trailing_stop("AAPL", 10, 5)` placed a 5% trail, not a $5 one: pass
`trail_type="percentage"` to keep 3.4.0's trail.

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

### Expect open-order reads to cover 365 days and cancel-all to try every open order

`get_all_open_stock_orders` and `get_all_open_option_orders` read only the orders updated in the
last 365 days, instead of every order the account ever placed: an open order last updated before
that isn't listed.

`cancel_all_stock_orders`, `cancel_all_option_orders` and `cancel_all_crypto_orders` read the whole
order history and cancel each open order by its id. When every cancel succeeds, each returns the
open orders it cancelled, as read before cancelling, or `[]` when none was open. A failed cancel
doesn't stop the rest: every open order is tried, then `CancelAllError` (a `RequestFailedError`)
reports the cancels that failed and the open orders it couldn't cancel. Catch it, and cancel what
is left in the Robinhood app.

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

- `cancelled_ids` names the orders cancelled and `failed_ids` the ones whose cancel failed, such
  as an order that filled before its cancel. `uncancelled` counts the open orders it couldn't
  cancel: one with no id, an id that can't name an order, or a record the library can't read.
  [CancelAllError](error-handling.md#cancelallerror) gives the rest of what it carries.
- Any other exception, such as a session that can't be renewed, stops the run at once, and the
  orders cancelled before it stay cancelled. Call the cancel-all again with the same
  `account_number` to cancel the rest, or read `get_all_stock_orders` or `get_all_option_orders`,
  whichever applies, with the same `account_number`, for the orders that still have a cancel URL
  (`cancel` on a stock order, `cancel_url` on an option order); that read raises
  `UnreadableFieldError` if any order in the history can't be read. `get_all_open_stock_orders`
  and `get_all_open_option_orders` reach back only about 365 days, while a cancel-all reads the
  whole order history. For `cancel_all_crypto_orders`, the open orders cover the whole history:
  read `get_all_open_crypto_orders` to see what is left.
- Given no `account_number`, `cancel_all_stock_orders` and `cancel_all_option_orders` cancel the
  default account's open orders, as [Name the account where the default account isn't the one you
  mean](#name-the-account-where-the-default-account-isnt-the-one-you-mean) says. The CHANGELOG's
  cancel-all entry gives the account check they make before the first cancel.
- A single cancel, such as `cancel_stock_order`, returns `None` for an empty answer, else the
  order Robinhood sends back.
- An exception that stops a cancel-all once a cancel was sent, a `KeyboardInterrupt` or a
  cancelled `AsyncClient` task included, carries a note in `__notes__` counting the orders
  cancelled, failed and not attempted, and saying what to run or read next.

### Put the symbol first in single-leg option orders

The single-leg option order methods take the symbol and quantity first, and the contract by
keyword: `order_buy_option_limit(symbol, quantity, position_effect, price, *, expiration_date,
strike, option_type, account_number=None, time_in_force="gfd")`. The same order holds for
`order_sell_option_limit`, and, with `limit_price` and `stop_price` in place of `price`, for
`order_buy_option_stop_limit` and `order_sell_option_stop_limit`. `option_type` is required,
`"call"` or `"put"`; `"both"` is gone. `credit_or_debit` is gone too: the direction follows the
side, so a buy is sent as a debit and a sell as a credit. Drop the word.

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

### Read option market data as a flat list

`get_option_market_data` returns a flat list of `OptionQuote`, instead of a list of lists, and
`get_option_market_data_by_id` one `OptionQuote`. The `find_options_*` methods return a
`QuotedOption` for each option found, with `.option` (the `OptionInstrument`), `.quote` (its
`OptionQuote`, or `None`) and `.raw`, an `UnknownSymbol` in the place of a ticker Robinhood
doesn't know, and a `NoTradableChain` in the place of a ticker with no tradable option chain.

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

- `.quote` is `None` when Robinhood has no market data for the option yet, such as one listed
  ahead of its issue date: check it before reading its prices.
  `find_options_by_specific_profitability` leaves such an option out, and
  `get_option_market_data` and `get_option_market_data_by_id` raise `OptionNotFoundError` for it.
- `.raw` holds the two payloads under their own keys: `.raw["option"]` is the option record
  and `.raw["quote"]` its market data, or `None` when `.quote` is `None`.

### Pass side after the amount to order_crypto

`order_crypto(symbol, quantity_or_price, side, *, amount_in="quantity", limit_price=None,
time_in_force="gtc")` takes `side` after the amount, so a 3.4.0 positional call fails instead of
placing another order.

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

- A login with no crypto account raises `NoCryptoAccountError` on a crypto order, and sends no
  order; `load_crypto_profile` returns `None` for it.
- A login with several crypto accounts raises `MultipleProductAccountsError` on a crypto order,
  and sends nothing after the account read; `load_crypto_profile`, the crypto position, order and
  export reads, and `cancel_all_crypto_orders` raise it too.
- A market order's price is the ask plus 1% (buy) or the bid less 5% (sell), the collar Robinhood
  documents for crypto market orders, rounded down (buy) or up (sell) to the pair's price
  increment. Where the increment is too coarse to put a price between the quote and its collar,
  it is the ask rounded up (buy) or the bid rounded down (sell), which can be further from the
  quote than 1% or 5%. 3.4.0 sent the ask or bid with no collar, and Robinhood refused the order
  whenever the price moved against it before it filled. A by-dollar quantity is worked out from
  the ask or bid, not that price, and rounded up to the pair's quantity step, on sells too, so a
  by-dollar sell may ask for a little more than you hold.
- `order_crypto` returns a `CryptoOrder`. For a success reply with no body, see
  [Look before sending an order or transfer again](#look-before-sending-an-order-or-transfer-again).
- Account, pair or quote data that can't place a crypto order raises `UnusableCryptoDataError`
  before the order is sent, from the app's crypto orders and the `order_crypto_api_*` methods
  alike; its `crypto_id` names the app pair, or is `None`.
- A crypto `symbol` is the asset code, such as `"DOGE"`, or the pair, such as
  `"DOGE-USD"`. An order is placed on the one pair quoted in USD that the symbol names: when
  Robinhood lists none or more than one, it raises `UnusableCryptoDataError` before the quote
  read and the order, and a pair quoted in another currency, such as `"DOGE-EUR"`, raises
  `ValueError` before anything is sent.

### Pass transfer amounts with two decimal places and the bank account URL

`deposit_funds_to_robinhood_account` and `withdraw_funds_to_bank_account` (3.4.0's
`withdrawl_funds_to_bank_account`) take:

- an amount greater than zero with at most two decimal places as written (`"10.500"` is refused);
- as `ach_relationship`, a linked bank account's URL,
  `https://api.robinhood.com/ach/relationships/<id>/`, which is the `url` of a `BankAccount`; a
  bare id raises `ValueError`.

They return a `BankTransfer`. `get_bank_transfers` takes
`direction` by keyword: a value that is neither `None` nor a `str` raises `TypeError`, and a `str`
other than `"received"` raises `ValueError`.

Once a transfer's request was sent, any failure of it except a 4xx refusal other than a 408 or 409
(a timeout, a dropped connection, a 5xx, a success reply with no body or one whose body isn't JSON
included) means it may have been made: read the bank transfers before trying again.
`unlink_bank_account` works the same way: after such a failure, read the linked bank accounts before
trying again; a success reply with no body is not a failure there, and it returns `None`. Such an
exception carries a note saying so, in `__notes__` and printed with the traceback but not in
`str(error)`; for a reply with no body or a JSON reply the call can't use, the
`UnexpectedResponseError`'s message says so instead.

With no `account_number`, a transfer names the default account. Once the listing is read, and
before the transfer is sent, it raises `ValueError` when that account is an IRA or Robinhood
doesn't send its type, and `DefaultAccountError` when the listing has no single default. A
transfer can only use the default account: an `account_number` naming another listed account
raises `ValueError` before anything is sent, and when the default is an IRA no bank transfer can be
made. Reaching another account relies on a deposit landing in the default account and a
withdrawal leaving it: Robinhood recorded every live bank transfer checked up to 2026-12-08
against the default account, but which account the money moves through isn't verified
([limitations](limitations.md#bank-deposits-and-withdrawals)). To move cash into another of your
accounts, deposit, then move the cash from the default with `transfer_funds_between_accounts`; to
withdraw from another account, move the cash into the default first, then withdraw.
`transfer_funds_between_accounts` moves only cash, and only between individual accounts
([limitations](limitations.md)).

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
its place. One symbol given as a `str` still returns a list, of one entry.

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

### Name the watchlist

`get_watchlist_by_name(name)` requires `name`, where 3.4.0 defaulted to `"My First List"`.
`post_symbols_to_watchlist` and `delete_symbols_from_watchlist` require `name` too, by keyword,
where 3.4.0 defaulted it to `"My First List"` as well: a call without it raises `TypeError` and
sends nothing.
`get_all_watchlists()` returns a list of `Watchlist` models: drop the `["results"]`.

Find:

```python
lists = rh.get_all_watchlists()["results"]
items = rh.get_watchlist_by_name()
rh.post_symbols_to_watchlist(["AAPL", "MSFT"], "My First List")
rh.delete_symbols_from_watchlist(["TSLA"])
```

Write:

```python
lists = rh.get_all_watchlists()
items = rh.get_watchlist_by_name("My First List")
rh.post_symbols_to_watchlist(["AAPL", "MSFT"], name="My First List")
rh.delete_symbols_from_watchlist(["TSLA"], name="My First List")
```

- `get_watchlist_by_name` returns `WatchlistItem` models. A name no list has raises
  `UnknownWatchlistError`, and one two lists share `AmbiguousWatchlistError`, before anything is
  sent. An options watchlist raises `WatchlistKindError`; read it with
  `get_option_watchlist_by_name`.
- `post_symbols_to_watchlist` and `delete_symbols_from_watchlist` resolve the list and every
  symbol before sending. An addition reads the symbols' quotes: an unknown symbol raises
  `UnknownSymbolsError` naming each one, and nothing is sent. A removal reads the list's own
  items instead and removes every item the list holds under each symbol, a delisted ticker's
  included: a symbol the list doesn't hold raises `SymbolsNotInWatchlistError` naming each one,
  and nothing is posted. An options watchlist raises `WatchlistKindError`, and nothing is posted.
  They send one request per symbol, a removal one per item held; a failed one raises, the edits
  before it stay, and the ones after it aren't sent. When an earlier request was answered, the
  error carries a note, added last, naming the symbols already added or removed, and a symbol
  only some of whose items were removed as partly removed.

### Use the path a download or export returns

The CSV exports, `export_completed_stock_orders`, `export_completed_option_orders` and
`export_completed_crypto_orders`, return the absolute path of the file they wrote, and take
`file_name` by keyword. `download_document` and `download_all_documents` return the saved files'
absolute `pathlib.Path`s, and take `file_name`, `doctype` and `dir_path` by keyword, the exports'
names for a file and its directory.

A `file_name` with a root, a drive or a `..` part raises `ValueError` before anything is sent, where
3.4.0 wrote an export to an absolute `file_name` as given: pass its directory as `dir_path` and its
last part as `file_name`. Given no `account_number`, a download saves the default account's
documents only; [Name the account where the default account isn't the one you
mean](#name-the-account-where-the-default-account-isnt-the-one-you-mean) shows how to pass every
account.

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
pdf_paths = rh.download_all_documents(doctype="account_statement", dir_path="statements")
```

- **Empty paths.** An empty `dir_path`, and a download's `file_name` that is empty or ends in a
  separator, raise `ValueError`. Where an export's `dir_path` was `""`, which 3.4.0 read as the
  current directory, pass `"."`. Where a download's `dirpath` or `name` was `""`, leave out its
  `dir_path` or `file_name`, which saves in `robin_documents` and names the file from the URL, as
  3.4.0 did.
- **Export file names.** A given `file_name` lands under `dir_path`, its last suffix replaced by
  `.csv`; with none, the file is `<kind>_orders_<Mon-DD-YYYY>.csv` there. `dir_path`, and any
  folder in `file_name`, must exist: otherwise the export raises `FileNotFoundError` before any
  request.
- **Replacing an existing file.** An export, and a download, writes the new file beside the one
  at its path and renames it over it, so the folder must accept a new file. In a folder that
  refuses one, a CSV or PDF you can write raises `PermissionError` and keeps its content, where
  3.4.0 rewrote it: save to a folder where you can create files. A directory, a FIFO or another
  file that isn't a regular file at the path raises an `OSError` and is left as it was.
- **Option rows and fees.** The option CSV writes every order with fills that can no longer be
  cancelled, whatever its `state`, such as one cancelled after part of it filled: one row per leg,
  each with the order's `processed_quantity`. 3.4.0 wrote `filled` orders only. A cancelled stock
  order's `fees` is on its first fill row and `0` on each later one, where 3.4.0 repeated the
  order's fee on every fill row: to total the fees, sum the column. A crypto order's `fees` is `0.0` when Robinhood sends an
  empty list, where 3.4.0 wrote `[]`; a list that isn't empty raises `UnreadableFieldError`, and no
  file is written.

## Renamed and removed names

### Functions

- `build_user_profile`: renamed to `build_account_summary`.
- `filter_data`: removed; read the attribute of the model a method returns instead, such as
  `rh.get_stock_quote_by_symbol("AAPL").ask_price`, since `info=` is gone with it.
  [Reason](api-convention.md#name-filter-data).
- `get_all_stocks_from_market_tag`: removed; nothing replaces it. Robinhood's midlands/tags
  endpoint it read answers 404.
- `get_crypto_quote_from_id`: renamed to `get_crypto_quote_by_id`.
- `get_currency_pairs`: removed; use `rh.get_crypto_currency_pairs()` instead, which reads the same
  pairs as `CryptoCurrencyPair` models.
- `get_latest_notification`: removed; nothing replaces it. Its endpoint answers 404.
  `rh.get_notification_devices()` reads other data: the devices registered for push
  notifications.
- `get_market_options`: removed; use `rh.get_all_option_orders()` instead, which reads the same
  data as `OptionOrder` models: despite its name, it read the account's option orders. 3.4.0 sent
  no account filter; `get_all_option_orders()` reads the default account's, so pass the accounts
  as a list to read them all.
- `get_notifications`: renamed to `get_notification_devices`.
- `get_output`: removed; nothing replaces it. Messages go to the `greenrobin_stocks` logger:
  configure Python's `logging` instead, as [Configure logging instead of
  set_output](#configure-logging-instead-of-set_output) shows.
- `get_top_100`: removed; nothing replaces it. Robinhood's midlands/tags endpoint it read answers
  404.
- `get_top_movers`: removed; nothing replaces it. Robinhood's midlands/tags endpoint it read
  answers 404; `rh.get_top_movers_sp500(direction)` reads other data: the S&P 500 movers.
- `get_wire_transfers`: removed; nothing replaces it. Its endpoint answers 404.
- `load_phoenix_account`: renamed to `load_unified_account`.
- `request_delete`: removed; nothing public replaces it. Call the client method for what you
  deleted; a failed request raises with Robinhood's status and body.
  [Reason](api-convention.md#name-request-delete).
- `request_document`: removed; use `rh.download_document(url, file_name=..., dir_path=...)`
  instead, which saves the document and returns its path. [Reason](api-convention.md#name-request-document).
- `request_get`: removed; nothing public replaces it. Call the client method that reads that data;
  a failed request raises with Robinhood's status and body.
  [Reason](api-convention.md#name-request-get).
- `request_post`: removed; nothing public replaces it. Call the client method for the order or
  transfer; a refused one raises `RequestRefusedError` with Robinhood's status and body.
  [Reason](api-convention.md#name-request-post).
- `set_output`: removed; nothing replaces it. Messages go to the `greenrobin_stocks` logger:
  configure Python's `logging` instead, as [Configure logging instead of
  set_output](#configure-logging-instead-of-set_output) shows.
- `update_session`: removed; nothing replaces it. Each client holds its own session; for your own
  headers, proxies or hooks, pass an `httpx2.Client` as
  `greenrobin_stocks.Client(http_client=...)`. [Reason](api-convention.md#name-update-session).
- `withdrawl_funds_to_bank_account`: renamed to `withdraw_funds_to_bank_account`.
  [Reason](api-convention.md#name-withdrawl-funds-to-bank-account).

### Arguments

- `cancel_crypto_order`, argument `orderID`: renamed to `order_id`.
- `cancel_option_order`, argument `orderID`: renamed to `order_id`.
- `cancel_stock_order`, argument `orderID`: renamed to `order_id`.
- `delete_symbols_from_watchlist`, argument `inputSymbols`: renamed to `input_symbols`.
- `delete_symbols_from_watchlist`, argument `name`: now required; pass the list's name by keyword,
  such as `name="My First List"` for the list 3.4.0 edited by default.
- `deposit_funds_to_robinhood_account`, argument `info`: removed; read the field as an attribute of
  the `BankTransfer` it returns.
- `download_all_documents`, argument `dirpath`: renamed to `dir_path`.
- `download_document`, argument `dirpath`: renamed to `dir_path`.
- `download_document`, argument `name`: renamed to `file_name`.
- `find_options_by_expiration`, argument `expirationDate`: renamed to `expiration_date`.
- `find_options_by_expiration`, argument `info`: removed; read the field as an attribute of the
  `QuotedOption` models it returns, except a quote's `high_fill_rate_buy_price`,
  `high_fill_rate_sell_price`, `low_fill_rate_buy_price` and `low_fill_rate_sell_price`, which are
  only in that quote's `.raw`.
- `find_options_by_expiration`, argument `inputSymbols`: renamed to `input_symbols`.
- `find_options_by_expiration`, argument `optionType`: renamed to `option_type`, keyword-only.
- `find_options_by_expiration_and_strike`, argument `expirationDate`: renamed to `expiration_date`.
- `find_options_by_expiration_and_strike`, argument `info`: removed; read the field as an attribute
  of the `QuotedOption` models it returns, except a quote's `high_fill_rate_buy_price`,
  `high_fill_rate_sell_price`, `low_fill_rate_buy_price` and `low_fill_rate_sell_price`, which are
  only in that quote's `.raw`.
- `find_options_by_expiration_and_strike`, argument `inputSymbols`: renamed to `input_symbols`.
- `find_options_by_expiration_and_strike`, argument `optionType`: renamed to `option_type`,
  keyword-only.
- `find_options_by_expiration_and_strike`, argument `strikePrice`: renamed to `strike_price`.
- `find_options_by_specific_profitability`, argument `expirationDate`: renamed to
  `expiration_date`, keyword-only.
- `find_options_by_specific_profitability`, argument `info`: removed; read the field as an attribute
  of the `QuotedOption` models it returns, except a quote's `high_fill_rate_buy_price`,
  `high_fill_rate_sell_price`, `low_fill_rate_buy_price` and `low_fill_rate_sell_price`, which are
  only in that quote's `.raw`.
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
  `QuotedOption` models it returns, except a quote's `high_fill_rate_buy_price`,
  `high_fill_rate_sell_price`, `low_fill_rate_buy_price` and `low_fill_rate_sell_price`, which are
  only in that quote's `.raw`.
- `find_options_by_strike`, argument `inputSymbols`: renamed to `input_symbols`.
- `find_options_by_strike`, argument `optionType`: renamed to `option_type`, keyword-only.
- `find_options_by_strike`, argument `strikePrice`: renamed to `strike_price`.
- `find_tradable_options`, argument `expirationDate`: renamed to `expiration_date`, keyword-only.
- `find_tradable_options`, argument `info`: removed; read the field as an attribute of the
  `OptionInstrument` models it returns.
- `find_tradable_options`, argument `optionType`: renamed to `option_type`, keyword-only.
- `find_tradable_options`, argument `strikePrice`: renamed to `strike_price`, keyword-only.
- `get_aggregate_open_positions`, argument `info`: removed; read the field as an attribute of the
  `OptionAggregatePosition` models it returns.
- `get_aggregate_positions`, argument `info`: removed; read the field as an attribute of the
  `OptionAggregatePosition` models it returns.
- `get_all_crypto_orders`, argument `info`: removed; read the field as an attribute of the
  `CryptoOrder` models it returns; the keys `CryptoOrder`'s docstring names as not modelled, `fees`
  among them, are only in their `.raw`.
- `get_all_open_crypto_orders`, argument `info`: removed; read the field as an attribute of the
  `CryptoOrder` models it returns; the keys `CryptoOrder`'s docstring names as not modelled, `fees`
  among them, are only in their `.raw`.
- `get_all_open_option_orders`, argument `info`: removed; read the field as an attribute of the
  `OptionOrder` models it returns, except an execution's `trade_date`, which is only in that
  execution's `.raw`.
- `get_all_open_stock_orders`, argument `info`: removed; read the field as an attribute of the
  `StockOrder` models it returns; the keys `StockOrder`'s docstring names as not modelled,
  `reject_reason` among them, are only in their `.raw`.
- `get_all_option_orders`, argument `info`: removed; read the field as an attribute of the
  `OptionOrder` models it returns, except an execution's `trade_date`, which is only in that
  execution's `.raw`.
- `get_all_option_positions`, argument `info`: removed; read the field as an attribute of the
  `OptionPosition` models it returns.
- `get_all_positions`, argument `info`: removed; read the field as an attribute of the
  `StockPosition` models it returns, except `clearing_interday_close_quantity`,
  `clearing_interday_net_proceeds` and `clearing_intraday_realized_gain_loss`, which are only in
  their `.raw`.
- `get_all_stock_orders`, argument `info`: removed; read the field as an attribute of the
  `StockOrder` models it returns; the keys `StockOrder`'s docstring names as not modelled,
  `reject_reason` among them, are only in their `.raw`.
- `get_all_watchlists`, argument `info`: removed; read the field as an attribute of the `Watchlist`
  models it returns, except `display_description`, which is only in their `.raw`.
- `get_bank_account_info`, argument `id`: renamed to `bank_id`.
- `get_bank_account_info`, argument `info`: removed; read the field as an attribute of the
  `BankAccount` it returns; the keys `BankAccount`'s docstring names as not modelled are only in its
  `.raw`.
- `get_bank_transfers`, argument `info`: removed; read the field as an attribute of the
  `BankTransfer` models it returns.
- `get_card_transactions`, argument `cardType`: removed; it had no effect, so drop it.
- `get_card_transactions`, argument `info`: removed; read the field as an attribute of the
  `CardTransaction` models it returns, except `category`, `completed_at`, `description`, `id` and
  `initiated_at`, which are only in their `.raw`, when the answer holds them.
- `get_chains`, argument `info`: removed; read the field as an attribute of the `OptionChain` it
  returns.
- `get_crypto_currency_pairs`, argument `info`: removed; read the field as an attribute of the
  `CryptoCurrencyPair` models it returns; the keys `CryptoCurrencyPair`'s docstring names as not
  modelled are only in their `.raw`.
- `get_crypto_historicals`, argument `info`: removed; read the field as an attribute of the
  `CryptoHistoricalBar` models it returns.
- `get_crypto_info`, argument `info`: removed; read the field as an attribute of the
  `CryptoCurrencyPair` it returns; the keys `CryptoCurrencyPair`'s docstring names as not modelled
  are only in its `.raw`.
- `get_crypto_positions`, argument `info`: removed; read the field as an attribute of the
  `CryptoPosition` models it returns.
- `get_crypto_quote`, argument `info`: removed; read the field as an attribute of the `CryptoQuote`
  it returns.
- `get_crypto_quote_from_id`, argument `id`: renamed to `crypto_id`.
- `get_crypto_quote_from_id`, argument `info`: removed; read the field as an attribute of the
  `CryptoQuote` it returns.
- `get_day_trades`, argument `info`: removed; read the field as an attribute of the
  `DayTradeHistory` it returns.
- `get_dividends`, argument `info`: removed; read the field as an attribute of the `Dividend`
  models it returns.
- `get_documents`, argument `info`: removed; read the field as an attribute of the `Document`
  models it returns.
- `get_earnings`, argument `info`: removed; read the field as an attribute of the `Earnings` models
  it returns, except a call's `broadcast_url`, which is only in that call's `.raw`.
- `get_events`, argument `info`: removed; read the field as an attribute of the `OptionEvent` models
  it returns; the keys `OptionEvent`'s docstring names as not modelled are only in their `.raw`.
- `get_fundamentals`, argument `info`: removed; read the field as an attribute of the
  `Fundamentals` models it returns.
- `get_fundamentals`, argument `inputSymbols`: renamed to `input_symbols`.
- `get_historical_portfolio`, argument `bounds`: removed; drop it. The query the method sends
  the chart, the web app's, has no bounds; see
  [Read the portfolio history from its points](#read-the-portfolio-history-from-its-points).
- `get_historical_portfolio`, argument `info`: removed; read the field as an attribute of the
  `PortfolioHistoricalSeries` it returns; the keys `PortfolioHistoricalSeries`'s docstring names as
  not modelled are only in its `.raw`.
- `get_historical_portfolio`, argument `interval`: removed; drop it. The query the method sends
  the chart, the web app's, has no interval; in the reads so far, the chart set its own for
  each span.
- `get_instrument_by_url`, argument `info`: removed; read the field as an attribute of the
  `StockInstrument` it returns; the keys `StockInstrument`'s docstring names as not modelled are
  only in its `.raw`.
- `get_instruments_by_symbols`, argument `info`: removed; read the field as an attribute of the
  `StockInstrument` models it returns; the keys `StockInstrument`'s docstring names as not modelled
  are only in their `.raw`.
- `get_instruments_by_symbols`, argument `inputSymbols`: renamed to `input_symbols`.
- `get_interest_payments`, argument `info`: removed; read the field as an attribute of the
  `InterestPayment` models it returns.
- `get_latest_price`, argument `includeExtendedHours`: renamed to `include_extended_hours`,
  keyword-only.
- `get_latest_price`, argument `inputSymbols`: renamed to `input_symbols`.
- `get_latest_price`, argument `priceType`: renamed to `price_type`, keyword-only.
- `get_linked_bank_accounts`, argument `info`: removed; read the field as an attribute of the
  `BankAccount` models it returns; the keys `BankAccount`'s docstring names as not modelled are only
  in their `.raw`.
- `get_margin_interest`, argument `info`: removed; read the field as an attribute of the
  `MarginInterestCharge` models it returns.
- `get_market_hours`, argument `info`: removed; read the field as an attribute of the `MarketHours`
  it returns.
- `get_market_next_open_hours`, argument `info`: removed; read the field as an attribute of the
  `MarketHours` it returns.
- `get_market_next_open_hours_after_date`, argument `info`: removed; read the field as an attribute
  of the `MarketHours` it returns.
- `get_market_today_hours`, argument `info`: removed; read the field as an attribute of the
  `MarketHours` it returns.
- `get_markets`, argument `info`: removed; read the field as an attribute of the `Market` models it
  returns.
- `get_news`, argument `info`: removed; read the field as an attribute of the `NewsArticle` models
  it returns, except `updated_at`, which is only in their `.raw`.
- `get_notifications`, argument `info`: removed; read the field as an attribute of the
  `NotificationDevice` models it returns, except `arn` and `token`, which are only in their `.raw`.
- `get_open_option_positions`, argument `info`: removed; read the field as an attribute of the
  `OptionPosition` models it returns.
- `get_open_stock_positions`, argument `info`: removed; read the field as an attribute of the
  `StockPosition` models it returns, except `clearing_interday_close_quantity`,
  `clearing_interday_net_proceeds` and `clearing_intraday_realized_gain_loss`, which are only in
  their `.raw`.
- `get_option_historicals`, argument `expirationDate`: renamed to `expiration_date`.
- `get_option_historicals`, argument `info`: removed; read the field as an attribute of the
  `OptionHistoricalBar` models it returns.
- `get_option_historicals`, argument `optionType`: renamed to `option_type`.
- `get_option_historicals`, argument `strikePrice`: renamed to `strike_price`.
- `get_option_instrument_data`, argument `expirationDate`: renamed to `expiration_date`.
- `get_option_instrument_data`, argument `info`: removed; read the field as an attribute of the
  `OptionInstrument` it returns.
- `get_option_instrument_data`, argument `optionType`: renamed to `option_type`.
- `get_option_instrument_data`, argument `strikePrice`: renamed to `strike_price`.
- `get_option_instrument_data_by_id`, argument `id`: renamed to `option_id`.
- `get_option_instrument_data_by_id`, argument `info`: removed; read the field as an attribute of
  the `OptionInstrument` it returns.
- `get_option_market_data`, argument `expirationDate`: renamed to `expiration_date`.
- `get_option_market_data`, argument `info`: removed; read the field as an attribute of the
  `OptionQuote` models it returns, except `high_fill_rate_buy_price`, `high_fill_rate_sell_price`,
  `low_fill_rate_buy_price` and `low_fill_rate_sell_price`, which are only in their `.raw`.
- `get_option_market_data`, argument `inputSymbols`: renamed to `input_symbols`.
- `get_option_market_data`, argument `optionType`: renamed to `option_type`.
- `get_option_market_data`, argument `strikePrice`: renamed to `strike_price`.
- `get_option_market_data_by_id`, argument `id`: renamed to `option_id`.
- `get_option_market_data_by_id`, argument `info`: removed; read the field as an attribute of the
  `OptionQuote` it returns, except `high_fill_rate_buy_price`, `high_fill_rate_sell_price`,
  `low_fill_rate_buy_price` and `low_fill_rate_sell_price`, which are only in its `.raw`.
- `get_pricebook_by_id`, argument `info`: removed; read the field as an attribute of the
  `Pricebook` it returns.
- `get_pricebook_by_symbol`, argument `info`: removed; read the field as an attribute of the
  `Pricebook` it returns.
- `get_quotes`, argument `info`: removed; read the field as an attribute of the `StockQuote` models
  it returns.
- `get_quotes`, argument `inputSymbols`: renamed to `input_symbols`.
- `get_ratings`, argument `info`: removed; read the field as an attribute of the `RatingOverview`
  it returns.
- `get_referrals`, argument `info`: removed; read the field as an attribute of the `Referral`
  models it returns, except `other_user`, which is only in their `.raw`.
- `get_splits`, argument `info`: removed; read the field as an attribute of the `Split` models it
  returns.
- `get_stock_historicals`, argument `info`: removed; read the field as an attribute of the
  `StockHistoricalSeries` models it returns.
- `get_stock_historicals`, argument `inputSymbols`: renamed to `input_symbols`.
- `get_stock_loan_payments`, argument `info`: removed; read the field as an attribute of the
  `StockLoanPayment` models it returns.
- `get_stock_order_info`, argument `orderID`: renamed to `order_id`.
- `get_stock_quote_by_id`, argument `info`: removed; read the field as an attribute of the
  `StockQuote` it returns.
- `get_stock_quote_by_symbol`, argument `info`: removed; read the field as an attribute of the
  `StockQuote` it returns.
- `get_subscription_fees`, argument `info`: removed; read the field as an attribute of the
  `SubscriptionFee` models it returns.
- `get_top_movers_sp500`, argument `info`: removed; read the field as an attribute of the `Mover`
  models it returns.
- `get_watchlist_by_name`, argument `info`: removed; read the field as an attribute of the
  `WatchlistItem` models it returns, except `open_price` and `total_return_percentage`, which are
  only in their `.raw`.
- `get_watchlist_by_name`, argument `name`: now required; pass the list's name, such as
  `rh.get_watchlist_by_name("My First List")` for the list 3.4.0 read by default.
- `load_account_profile`, argument `dataType`: removed; `load_account_profile` returns one
  `Account`, and `rh.get_all_accounts()` lists every account where you passed `dataType` for the
  list.
- `load_account_profile`, argument `info`: removed; read the field as an attribute of the `Account`
  it returns; the keys `Account`'s docstring names as not modelled are only in its `.raw`.
- `load_basic_profile`, argument `info`: removed; read the field as an attribute of the
  `BasicProfile` it returns.
- `load_crypto_profile`, argument `info`: removed; read the field as an attribute of the
  `CryptoAccount` it returns.
- `load_investment_profile`, argument `info`: removed; read the field as an attribute of the
  `InvestmentProfile` it returns, except `interested_in_options`, which is only in its `.raw`.
- `load_phoenix_account`, argument `info`: removed; read the field as an attribute of the
  `UnifiedAccount` it returns, except `advisory_account_variant`,
  `buying_power_display_currency` and `off_intraday_account_buying_power`, which are only in its
  `.raw`.
- `load_portfolio_profile`, argument `info`: removed; read the field as an attribute of the
  `Portfolio` it returns, except `intraday_excess_maintenance`, `is_primary_account` and
  `non_usd_currency_equity`, which are only in its `.raw`, when the answer holds them.
- `load_security_profile`, argument `info`: removed; read the field as an attribute of the
  `SecurityProfile` it returns, except `security_affiliated_address_subject` and
  `security_affiliated_requires_duplicates`, which are only in its `.raw`.
- `load_user_profile`, argument `info`: removed; read the field as an attribute of the
  `UserProfile` it returns.
- `login`, argument `expiresIn`: removed; pass `expires_in` to the client instead:
  `greenrobin_stocks.Client(expires_in=86400)`.
- `login`, argument `mfa_code`: removed; passing it raises `TypeError`. Drop it: approve the
  login in the Robinhood app, or type the SMS code when `login` asks for it; see
  [Log in without mfa_code](#log-in-without-mfa_code).
- `login`, argument `pickle_name`: removed; pass it as `session_name` to the client instead:
  `greenrobin_stocks.Client(session_name="-work")`.
- `login`, argument `pickle_path`: removed; pass the directory as `session_dir` to the client
  instead: `greenrobin_stocks.Client(session_dir="/home/me/robinhood-sessions")`.
- `login`, argument `scope`: removed; pass `scope` to the client instead:
  `greenrobin_stocks.Client(scope="internal")`.
- `login`, argument `store_session`: removed; pass `store_session` to the client instead:
  `greenrobin_stocks.Client(store_session=False)`.
- `order`, argument `extendedHours`: removed; drop it, and on a limit order (`limit_price` without
  `stop_price`) pass `market_hours="extended_hours"` where you passed `extendedHours=True`. Any
  other order takes only `"regular_hours"`.
- `order`, argument `jsonify`: removed; drop it.
- `order`, argument `limitPrice`: renamed to `limit_price`, keyword-only.
- `order`, argument `stopPrice`: renamed to `stop_price`, keyword-only.
- `order`, argument `timeInForce`: renamed to `time_in_force`, keyword-only.
- `order_buy_crypto_by_price`, argument `amountInDollars`: renamed to `amount_in_dollars`.
- `order_buy_crypto_by_price`, argument `jsonify`: removed; drop it.
- `order_buy_crypto_by_price`, argument `timeInForce`: renamed to `time_in_force`, keyword-only.
- `order_buy_crypto_by_quantity`, argument `jsonify`: removed; drop it.
- `order_buy_crypto_by_quantity`, argument `timeInForce`: renamed to `time_in_force`, keyword-only.
- `order_buy_crypto_limit`, argument `jsonify`: removed; drop it.
- `order_buy_crypto_limit`, argument `limitPrice`: renamed to `limit_price`.
- `order_buy_crypto_limit`, argument `timeInForce`: renamed to `time_in_force`, keyword-only.
- `order_buy_crypto_limit_by_price`, argument `amountInDollars`: renamed to `amount_in_dollars`.
- `order_buy_crypto_limit_by_price`, argument `jsonify`: removed; drop it.
- `order_buy_crypto_limit_by_price`, argument `limitPrice`: renamed to `limit_price`.
- `order_buy_crypto_limit_by_price`, argument `timeInForce`: renamed to `time_in_force`,
  keyword-only.
- `order_buy_fractional_by_price`, argument `amountInDollars`: renamed to `amount_in_dollars`.
- `order_buy_fractional_by_price`, argument `extendedHours`: removed; drop it. To trade outside
  regular hours, use `order_buy_limit`, with whole shares and `market_hours="extended_hours"`.
- `order_buy_fractional_by_price`, argument `jsonify`: removed; drop it.
- `order_buy_fractional_by_price`, argument `timeInForce`: renamed to `time_in_force`,
  keyword-only.
- `order_buy_fractional_by_quantity`, argument `extendedHours`: removed; drop it. To trade outside
  regular hours, use `order_buy_limit`, with whole shares and `market_hours="extended_hours"`.
- `order_buy_fractional_by_quantity`, argument `jsonify`: removed; drop it.
- `order_buy_fractional_by_quantity`, argument `timeInForce`: renamed to `time_in_force`,
  keyword-only.
- `order_buy_limit`, argument `extendedHours`: removed; pass `market_hours="extended_hours"` where
  you passed `extendedHours=True`, and drop `extendedHours=False`.
- `order_buy_limit`, argument `jsonify`: removed; drop it.
- `order_buy_limit`, argument `limitPrice`: renamed to `limit_price`.
- `order_buy_limit`, argument `timeInForce`: renamed to `time_in_force`, keyword-only.
- `order_buy_market`, argument `extendedHours`: removed; drop it. To trade outside regular hours,
  use `order_buy_limit` with `market_hours="extended_hours"`.
- `order_buy_market`, argument `jsonify`: removed; drop it.
- `order_buy_market`, argument `timeInForce`: renamed to `time_in_force`, keyword-only.
- `order_buy_option_limit`, argument `creditOrDebit`: removed; drop it. A buy is sent as a debit.
- `order_buy_option_limit`, argument `expirationDate`: renamed to `expiration_date`, keyword-only.
- `order_buy_option_limit`, argument `jsonify`: removed; drop it.
- `order_buy_option_limit`, argument `optionType`: renamed to `option_type`, keyword-only and now
  required: pass `option_type="call"` or `option_type="put"`; `"both"` is refused.
- `order_buy_option_limit`, argument `positionEffect`: renamed to `position_effect`.
- `order_buy_option_limit`, argument `timeInForce`: renamed to `time_in_force`, keyword-only.
- `order_buy_option_stop_limit`, argument `creditOrDebit`: removed; drop it. A buy is sent as a
  debit.
- `order_buy_option_stop_limit`, argument `expirationDate`: renamed to `expiration_date`,
  keyword-only.
- `order_buy_option_stop_limit`, argument `jsonify`: removed; drop it.
- `order_buy_option_stop_limit`, argument `limitPrice`: renamed to `limit_price`.
- `order_buy_option_stop_limit`, argument `optionType`: renamed to `option_type`, keyword-only and
  now required: pass `option_type="call"` or `option_type="put"`; `"both"` is refused.
- `order_buy_option_stop_limit`, argument `positionEffect`: renamed to `position_effect`.
- `order_buy_option_stop_limit`, argument `stopPrice`: renamed to `stop_price`.
- `order_buy_option_stop_limit`, argument `timeInForce`: renamed to `time_in_force`, keyword-only.
- `order_buy_stop_limit`, argument `extendedHours`: removed; drop it. To trade outside regular
  hours, use `order_buy_limit` with `market_hours="extended_hours"`.
- `order_buy_stop_limit`, argument `jsonify`: removed; drop it.
- `order_buy_stop_limit`, argument `limitPrice`: renamed to `limit_price`.
- `order_buy_stop_limit`, argument `stopPrice`: renamed to `stop_price`.
- `order_buy_stop_limit`, argument `timeInForce`: renamed to `time_in_force`, keyword-only.
- `order_buy_stop_loss`, argument `extendedHours`: removed; drop it. To trade outside regular
  hours, use `order_buy_limit` with `market_hours="extended_hours"`.
- `order_buy_stop_loss`, argument `jsonify`: removed; drop it.
- `order_buy_stop_loss`, argument `stopPrice`: renamed to `stop_price`.
- `order_buy_stop_loss`, argument `timeInForce`: renamed to `time_in_force`, keyword-only.
- `order_buy_trailing_stop`, argument `extendedHours`: removed; drop it. To trade outside regular
  hours, use `order_buy_limit` with `market_hours="extended_hours"`.
- `order_buy_trailing_stop`, argument `jsonify`: removed; drop it.
- `order_buy_trailing_stop`, argument `timeInForce`: renamed to `time_in_force`, keyword-only.
- `order_buy_trailing_stop`, argument `trailAmount`: renamed to `trail_amount`.
- `order_buy_trailing_stop`, argument `trailType`: renamed to `trail_type`, keyword-only and now
  required: pass `trail_type="percentage"` for 3.4.0's default, a trail of `trail_amount` percent,
  or `trail_type="amount"` for a trail in dollars.
- `order_crypto`, argument `amountIn`: renamed to `amount_in`, keyword-only.
- `order_crypto`, argument `jsonify`: removed; drop it.
- `order_crypto`, argument `limitPrice`: renamed to `limit_price`, keyword-only.
- `order_crypto`, argument `quantityOrPrice`: renamed to `quantity_or_price`.
- `order_crypto`, argument `timeInForce`: renamed to `time_in_force`, keyword-only.
- `order_option_credit_spread`, argument `jsonify`: removed; drop it.
- `order_option_credit_spread`, argument `timeInForce`: renamed to `time_in_force`, keyword-only.
- `order_option_debit_spread`, argument `jsonify`: removed; drop it.
- `order_option_debit_spread`, argument `timeInForce`: renamed to `time_in_force`, keyword-only.
- `order_option_spread`, argument `jsonify`: removed; drop it.
- `order_option_spread`, argument `timeInForce`: renamed to `time_in_force`, keyword-only.
- `order_sell_crypto_by_price`, argument `amountInDollars`: renamed to `amount_in_dollars`.
- `order_sell_crypto_by_price`, argument `jsonify`: removed; drop it.
- `order_sell_crypto_by_price`, argument `timeInForce`: renamed to `time_in_force`, keyword-only.
- `order_sell_crypto_by_quantity`, argument `jsonify`: removed; drop it.
- `order_sell_crypto_by_quantity`, argument `timeInForce`: renamed to `time_in_force`,
  keyword-only.
- `order_sell_crypto_limit`, argument `jsonify`: removed; drop it.
- `order_sell_crypto_limit`, argument `limitPrice`: renamed to `limit_price`.
- `order_sell_crypto_limit`, argument `timeInForce`: renamed to `time_in_force`, keyword-only.
- `order_sell_crypto_limit_by_price`, argument `amountInDollars`: renamed to `amount_in_dollars`.
- `order_sell_crypto_limit_by_price`, argument `jsonify`: removed; drop it.
- `order_sell_crypto_limit_by_price`, argument `limitPrice`: renamed to `limit_price`.
- `order_sell_crypto_limit_by_price`, argument `timeInForce`: renamed to `time_in_force`,
  keyword-only.
- `order_sell_fractional_by_price`, argument `amountInDollars`: renamed to `amount_in_dollars`.
- `order_sell_fractional_by_price`, argument `extendedHours`: removed; drop it. To trade outside
  regular hours, use `order_sell_limit`, with whole shares and `market_hours="extended_hours"`.
- `order_sell_fractional_by_price`, argument `jsonify`: removed; drop it.
- `order_sell_fractional_by_price`, argument `timeInForce`: renamed to `time_in_force`,
  keyword-only.
- `order_sell_fractional_by_quantity`, argument `extendedHours`: removed; drop it. To trade outside
  regular hours, use `order_sell_limit`, with whole shares and `market_hours="extended_hours"`.
- `order_sell_fractional_by_quantity`, argument `jsonify`: removed; drop it.
- `order_sell_fractional_by_quantity`, argument `priceType`: removed; it had no effect, so drop it.
- `order_sell_fractional_by_quantity`, argument `timeInForce`: renamed to `time_in_force`,
  keyword-only.
- `order_sell_limit`, argument `extendedHours`: removed; pass `market_hours="extended_hours"` where
  you passed `extendedHours=True`, and drop `extendedHours=False`.
- `order_sell_limit`, argument `jsonify`: removed; drop it.
- `order_sell_limit`, argument `limitPrice`: renamed to `limit_price`.
- `order_sell_limit`, argument `timeInForce`: renamed to `time_in_force`, keyword-only.
- `order_sell_market`, argument `extendedHours`: removed; drop it. To trade outside regular hours,
  use `order_sell_limit` with `market_hours="extended_hours"`.
- `order_sell_market`, argument `jsonify`: removed; drop it.
- `order_sell_market`, argument `timeInForce`: renamed to `time_in_force`, keyword-only.
- `order_sell_option_limit`, argument `creditOrDebit`: removed; drop it. A sell is sent as a credit.
- `order_sell_option_limit`, argument `expirationDate`: renamed to `expiration_date`, keyword-only.
- `order_sell_option_limit`, argument `jsonify`: removed; drop it.
- `order_sell_option_limit`, argument `optionType`: renamed to `option_type`, keyword-only and now
  required: pass `option_type="call"` or `option_type="put"`; `"both"` is refused.
- `order_sell_option_limit`, argument `positionEffect`: renamed to `position_effect`.
- `order_sell_option_limit`, argument `timeInForce`: renamed to `time_in_force`, keyword-only.
- `order_sell_option_stop_limit`, argument `creditOrDebit`: removed; drop it. A sell is sent as a
  credit.
- `order_sell_option_stop_limit`, argument `expirationDate`: renamed to `expiration_date`,
  keyword-only.
- `order_sell_option_stop_limit`, argument `jsonify`: removed; drop it.
- `order_sell_option_stop_limit`, argument `limitPrice`: renamed to `limit_price`.
- `order_sell_option_stop_limit`, argument `optionType`: renamed to `option_type`, keyword-only and
  now required: pass `option_type="call"` or `option_type="put"`; `"both"` is refused.
- `order_sell_option_stop_limit`, argument `positionEffect`: renamed to `position_effect`.
- `order_sell_option_stop_limit`, argument `stopPrice`: renamed to `stop_price`.
- `order_sell_option_stop_limit`, argument `timeInForce`: renamed to `time_in_force`, keyword-only.
- `order_sell_stop_limit`, argument `extendedHours`: removed; drop it. To trade outside regular
  hours, use `order_sell_limit` with `market_hours="extended_hours"`.
- `order_sell_stop_limit`, argument `jsonify`: removed; drop it.
- `order_sell_stop_limit`, argument `limitPrice`: renamed to `limit_price`.
- `order_sell_stop_limit`, argument `stopPrice`: renamed to `stop_price`.
- `order_sell_stop_limit`, argument `timeInForce`: renamed to `time_in_force`, keyword-only.
- `order_sell_stop_loss`, argument `extendedHours`: removed; drop it. To trade outside regular
  hours, use `order_sell_limit` with `market_hours="extended_hours"`.
- `order_sell_stop_loss`, argument `jsonify`: removed; drop it.
- `order_sell_stop_loss`, argument `stopPrice`: renamed to `stop_price`.
- `order_sell_stop_loss`, argument `timeInForce`: renamed to `time_in_force`, keyword-only.
- `order_sell_trailing_stop`, argument `extendedHours`: removed; drop it. To trade outside regular
  hours, use `order_sell_limit` with `market_hours="extended_hours"`.
- `order_sell_trailing_stop`, argument `jsonify`: removed; drop it.
- `order_sell_trailing_stop`, argument `timeInForce`: renamed to `time_in_force`, keyword-only.
- `order_sell_trailing_stop`, argument `trailAmount`: renamed to `trail_amount`.
- `order_sell_trailing_stop`, argument `trailType`: renamed to `trail_type`, keyword-only and now
  required: pass `trail_type="percentage"` for 3.4.0's default, a trail of `trail_amount` percent,
  or `trail_type="amount"` for a trail in dollars.
- `post_symbols_to_watchlist`, argument `inputSymbols`: renamed to `input_symbols`.
- `post_symbols_to_watchlist`, argument `name`: now required; pass the list's name by keyword,
  such as `name="My First List"` for the list 3.4.0 edited by default.
- `unlink_bank_account`, argument `id`: renamed to `bank_id`.
- `withdrawl_funds_to_bank_account`, argument `info`: removed; read the field as an attribute of
  the `BankTransfer` it returns.
