---
myst:
  enable_extensions: ["colon_fence", "deflist", "tasklist", "attrs_inline"]
---

# Public API convention

The rules the public API of greenrobin-stocks 4.0.0 follows: the methods of `Client` and
`AsyncClient`, the models they return, the exceptions they raise, and what the package exports.
The [Docstrings](#docstrings) section adds the rules for the package's docstrings. Follow them
when you add or change a public method or a docstring. Where a rule names 3.4.16, it means
greenrobin-stocks 3.4.16, the private build 4.0.0 is compared with.

Other pages cover the rest:

- [Support contract](support.md): semantic versioning and the deprecation rule.
- [API changes](api-diff.md): what became of each name 3.4.16 exported.
- [Migration guide](migrating.md): moving code from robin_stocks 3.4.0 to 4.0.0.
- [Error handling](error-handling.md): the exception classes, and which one a failure raises.
- [Authentication](authentication.md): the session and login settings.
- [API reference](reference.md): the models and their number types,
  [the numbers a method accepts](reference.md#numbers-a-method-accepts), and which account a
  call acts on when `account_number` is left out.

## How to read a rule

- **ID.** `N-` rules cover names and visibility, `A-` arguments, `R-` returns and errors, `M-`
  models, `D-` docstrings. An ID is stable: a corrected rule keeps its ID, and a withdrawn rule's
  ID is never reused.
- **Mark.** How the rule is enforced:
  - `Checked — constrains <part>`: the signature checker, `assert_follows_convention` in
    `tests/convention.py`, judges each method from its signature (as `inspect.signature`
    reports it, without `self`) and from whether it is a coroutine function. A method that
    breaks the rule fails the test suite. The part is what the method changes to follow the
    rule: the method name, a parameter's name, kind, default or annotation, or the return
    annotation.
  - `Review`: a reviewer applies the rule when the change is reviewed.
- **Both clients.** A rule gives the same verdict for a `Client` method and the `AsyncClient`
  method of the same name, except R-7, which judges each against its own client.

## Names and visibility

### N-1 Method names are snake_case

A public method's name is lowercase ASCII words joined by single underscores: it matches
`[a-z][a-z0-9]*(_[a-z0-9]+)*`. A word after the first may be all digits (3.4.16's `get_top_100`).

**Applies to:** every method whose name doesn't start with `_`. Dunder methods, `__init__`
included, are not public methods.

**Reason:** PEP 8's style for functions and methods.

**Mark:** Checked — constrains method name

### N-2 Parameter names are snake_case

Every parameter name matches the pattern of N-1.

**Applies to:** every parameter, other than a private one (named with a leading underscore), of
every public method and of `__init__`.

**Reason:** PEP 8's style for arguments.

**Mark:** Checked — constrains parameter name

### N-3 Names are kept and reused

A method that replaces a 3.4.16 function keeps that function's name. Its parameters keep their
3.4.16 names, and so do the keys of a dictionary it takes as an argument, such as a spread leg.
A name changes only where a rule or a decision on this page changes it, for a reason that says
what the old name gets wrong: a misspelling, a style no other name uses, or a meaning it doesn't
have.

A new method or parameter takes the name existing ones give the same thing:

| Thing | Name |
|---|---|
| One ticker | `symbol` |
| One crypto asset or pair | `symbol`: app crypto takes the asset code (`"DOGE"`) or the pair (`"DOGE-USD"`); the Crypto Trading API takes the pair (`"BTC-USD"`) |
| One or more tickers | `input_symbols` |
| A strike, on a read | `strike_price` |
| A strike, on an option order | `strike` |
| A directory to save under | `dir_path` |
| A client-wide setting, given to the constructor | its subject: `session_dir`, the directory the session file is kept in; `dir_path` would read as where a method saves its output |
| A file name to save as | `file_name` |
| Others | `account_number`, `expiration_date`, `option_type`, `time_in_force`, `market_hours` |

Two names have a wider meaning than their siblings'. `start_date` on `get_all_stock_orders` and
`get_all_option_orders` takes a point in time (A-5), where every other `*_date` takes a calendar
day; N-3 keeps it, since it comes from 3.4.16 and renaming it would cost every caller an edit. The
`load_` verb reads a Robinhood record in the other `load_` methods and a local key file in
`load_crypto_api_keys`, a 4.0.0 method that reads the file `save_crypto_api_keys` writes.

`download_document` and `download_all_documents` took 3.4.16's `dirpath` and `name`, where the
CSV exports take `dir_path` and `file_name` for the same things. `dirpath` is a style no other
name uses, so the downloads take the exports' two names.

Three methods are renamed, with no alias, because their 3.4.16 names had a meaning the methods
don't have (the migration guide's "Functions" list gives each old name).
`get_notification_devices` returns the devices registered for push notifications, where its old
name said notifications. `load_unified_account` reads the bonfire host's unified account, where
its old name named the phoenix host, which no longer answers. `build_account_summary` returns one
account's `AccountSummary`, where its old name said a user profile. The verbs are their
siblings': `load_` reads a Robinhood record, and `build_` assembles one from several reads.

**Applies to:** the method names, parameter names and dictionary-argument keys of `Client` and
`AsyncClient`.

**Reason:** each rename costs every caller an edit, so it has to fix something a caller would
otherwise get wrong.

**Mark:** Review

### N-4 Both clients have the same names

For each public method of `Client`, `AsyncClient` has a coroutine method with the same name and
the same parameters (names, kinds and defaults). Awaiting it gives what the `Client` method
returns, except for a result that arrives over time, where it gives that result's asynchronous
counterpart (R-7). The two constructors take the same parameters; only the type `http_client=`
takes differs (A-3).

**Applies to:** every public method and `__init__` of `Client` and `AsyncClient`.

**Reason:** code moves from one client to the other by adding or removing `await`, and one
description serves both.

**Mark:** Review

### N-5 Model classes are named for one record

A model class has a CapWords name: a singular noun for the one record an instance holds
(`StockQuote`, not `StockQuotes`). A call that returns several records returns a list of the
model (R-1). Where two areas return the same kind of record, the name starts with the asset
class: `StockOrder`, `OptionOrder`, `CryptoOrder`. A name has no `Model`, `Data`, `Info` or
`Response` suffix. A public type that a model field's annotation names, such as an enumeration
of states, follows the same rule.

**Applies to:** every model class, and every class a model field's annotation names.

**Reason:** CapWords is PEP 8's style for classes. Every model is exported from one namespace,
so the same kind of record from two areas needs two names. A suffix adds a word to every
annotation and tells the caller nothing.

**Mark:** Review

### N-6 Exception names end in Error

An exception class has a CapWords name that ends in `Error` and names the failure a caller
handles, not the module that raises it: `OrderRejectedError`, not `OrdersError`.

**Applies to:** every exception class the package exports.

**Reason:** PEP 8 asks for the `Error` suffix on exception classes that are errors. A name that
says what failed lets a caller write one `except` clause for each case they handle.

**Mark:** Review

### N-7 Public names are the exported ones

The public names are `Client`, `AsyncClient`, the model classes, the exceptions and every other
name in `greenrobin_stocks.__all__`, and the attributes of those classes whose names don't start
with `_`. Every other name is private. Callers import public names from `greenrobin_stocks` only.

- `__all__` lists classes and no functions: the package has no module-level API functions. A
  function defined at the top level of a module is private.
- A private name starts with `_`. Every submodule of the package is private and its name starts
  with `_`; the names inside a private module need no further mark. A private method or
  attribute of a public class starts with `_`.
- A class that a public signature or a public model field names is public and exported, so a
  caller can use it in an annotation. Every exception a public method raises is exported, and
  so is the base class the library's exceptions derive from, so a caller can catch them.
- The base class of the models is private. Callers use the attributes each model documents,
  `.raw` included.
- The constructors of the exported exceptions, models and streams, and of the other classes the
  library builds for a caller to read, are private: a release may change how it builds them.
  `UnknownSymbol`, `NoPrice` and `UnknownContract` keep public constructors, because callers
  build them for test doubles. A docstring shows what a caller reads from an exception or
  stream, not how to build one.
- Dunder names such as `__version__` keep their usual Python meaning.
- [Public names (#60)](#public-names-60) says which of 3.4.16's functions are public in 4.0.0.

**Applies to:** every name in the package.

**Reason:** semantic versioning covers the public names, so a caller has to be able to tell them
apart, and PEP 8 asks for a leading underscore on internal names even where `__all__` is set.
Private submodules let a release move code between files without breaking an import, and a
private model base leaves the model machinery free to change.

**Mark:** Review

## Arguments

These rules apply to the methods of `Client` and `AsyncClient`, `__init__` included. The
constructors of the other exported classes are outside them;
[N-7](#n-7-public-names-are-the-exported-ones) says which of those are public.

### A-1 Leading arguments come in one order

A method's positional parameters come in this order, each group present only when the method
takes it:

1. What the call acts on: the ticker (`symbol` or `input_symbols`), or the ID, URL or name the
   method looks up (such as `order_id`, `option_id`, `url` or `market`).
2. For a method that reads option data, the required option-contract parameters among
   `expiration_date`, `strike_price` and `option_type`, in that order.
3. The amount: `quantity`, `amount_in_dollars`, `quantity_or_price` or `amount`.
4. The order's choices: `side`, `direction`, `position_effect`, in that order.
5. The prices: `limit_price` before `stop_price`, or `price`, or `trail_amount`.
6. Any other required input.

Some methods take part of their input keyword-only instead:

- A method that places an option order takes the contract keyword-only: `expiration_date`,
  `strike` and `option_type` for one leg, `spread` for several legs.
- A trailing-stop order method (`order_buy_trailing_stop`, `order_sell_trailing_stop` and
  `order_trailing_stop`) takes `trail_type` keyword-only, with no default: `"percentage"` or
  `"amount"`, saying whether `trail_amount` is a percentage or dollars.
- A method that moves money between two of the login's accounts
  (`transfer_funds_between_accounts`) takes both account numbers keyword-only, with no default:
  `from_account_number` and `to_account_number`.
- The watchlist symbol edits (`post_symbols_to_watchlist` and `delete_symbols_from_watchlist`)
  take the list's `name` keyword-only, with no default.

`sign_crypto_api_request` takes `method` before `path`, as an HTTP request line does
([Raw requests to the official Crypto Trading API](#raw-requests-to-the-official-crypto-trading-api)).

**Applies to:** every public method of `Client` and `AsyncClient`.

**Reason:** methods that take the same kinds of argument take them in the same order, so a
caller who knows one call knows the other. It is the order the 3.4.16 stock order functions use
(`symbol`, `quantity`, then prices), so their positional arguments stay as they are. On an
option order, the strike and the limit price are both prices: passed by position, a slip between
them places a different order. A read method keeps its required contract parameters positional,
as callers pass them. `trail_type` has no default because a default would choose what
`trail_amount` means: with 3.4.16's `"percentage"` default, `order_sell_trailing_stop("X", 10, 5)`
placed a 5% trail where the call reads as a $5 one. Passed by position, the two accounts of
`transfer_funds_between_accounts` can be swapped silently, and the money then moves the other
way. A watchlist edit's list name and its symbols are both `str`, so a name passed by position
can be taken for a symbol.

**Mark:** Review

### A-2 Options are keyword-only

Every parameter that has a default is keyword-only. A parameter without a default may be
positional or keyword-only, as A-1 says. No parameter is positional-only, and no method takes
`*args`; a `**` parameter is allowed.

One exception: the `username` and `password` parameters of a method named `login` may also be
passed by position, so `login("username", "password")` works and the method still asks for them
when they are left out.

**Applies to:** every public method and `__init__`.

**Reason:** an option passed by position lands in whatever slot its position names, so a release
that adds or reorders options would change what an existing call means. A keyword-only option
can be added anywhere without breaking a call.

**Mark:** Checked — constrains parameter kind

### A-3 Constructors take keyword-only settings

`Client.__init__` and `AsyncClient.__init__` take only keyword-only parameters, each with a
default, so `Client()` builds a client with the default settings. Neither takes a `**`
parameter, which A-2 allows elsewhere. Both take the same parameters (N-4), among them:

- `http_client`: a caller-built `httpx2.Client` for `Client`, or `httpx2.AsyncClient` for
  `AsyncClient`, for proxies, event hooks and custom transports;
- `timeout`: the client's request timeout, in seconds;
- `max_retries`: how many times the client sends a GET answered 429 or 503 again.

N-1 doesn't apply to `__init__`; N-2 and A-2 do.

**Applies to:** `__init__` of a class named `Client` or `AsyncClient`.

**Reason:** a client is built before it logs in and holds its own settings, so building one
needs no argument. Keyword-only settings can grow without breaking a call (A-2).

**Mark:** Checked — constrains parameter kind, parameter default

### A-4 Every account method takes account_number, and no account_number means the default

Every method that reads or acts on one of the login's brokerage accounts has a keyword-only
`account_number` whose default is `None`. `None` means the account Robinhood marks as the
default, or the only listed account. When the listing holds none, or several and marks none or
several of them, the method raises `DefaultAccountError` before the request it guards: a read of
the account's records, an order, a cancel or a transfer. A method whose result is a collection of
records (a list read, a total, an export, a cancel-all) also takes a list, tuple or other sequence
of numbers and covers exactly those accounts; a method whose result is one account's record or one
action takes one number. A given number is checked against the account listing before the request it
guards. Exceptions (the API reference's signatures show which methods take `account_number`): a
few reads, such as `get_margin_calls` and `get_bank_transfers`, take none and read what Robinhood
answers; a method that names one record by its id or URL, such as
`cancel_stock_order` or `download_document`, acts on that record; `build_all_holdings` reads every
listed account, and `get_all_accounts` the listing itself; a method that moves money between two of
the login's accounts takes both account numbers, each required and with no default
(`transfer_funds_between_accounts` takes `from_account_number` and `to_account_number`), so a
forgotten argument can't move money to or from an account the caller didn't name; the bank deposit
and withdrawal (`deposit_funds_to_robinhood_account`, `withdraw_funds_to_bank_account`) take
`account_number` but accept only the default account's number, and raise `ValueError` for any
other before the transfer is sent; the methods of product accounts (crypto, the Crypto Trading API,
futures, event contracts) take no `account_number`.

A crypto, futures or event-contract method, other than a Crypto Trading API method, acts on the
login's one account of that product and raises `MultipleProductAccountsError` when Robinhood lists
several. A Crypto Trading API method acts on its API key's account. The signature checker doesn't
check this one-account rule.

**Applies to:** a public method with an `account_number` parameter, and a method named `order`, or
whose name starts with `order_` and doesn't contain `crypto`.

**Reason:** one meaning of `None` in the whole library, so a caller who leaves out
`account_number` knows which account any method uses without reading its docstring; a caller who
wants more accounts names them.

**Mark:** Checked — constrains parameter name, parameter kind, parameter default, parameter annotation

### A-5 A day refuses a datetime, and a point in time needs a time zone

An argument that names a date or a time is one of two kinds.

A calendar day, such as the day a market's hours are read for or an option's expiration date,
takes a `datetime.date` or a `str` written `YYYY-MM-DD`. A `datetime.datetime` raises
`TypeError`. A string in another form, or a day that doesn't exist, raises `ValueError`.

A point in time, such as the earliest update an order-history read covers or the bounds on when
a crypto record was created or updated, takes one of:

- a `str`, sent as given with surrounding whitespace removed; a blank string raises
  `ValueError`;
- an aware `datetime.datetime`, converted to UTC and sent as `YYYY-MM-DDTHH:MM:SSZ`, with the
  microseconds added only when they aren't zero; a naive one raises `TypeError`;
- a `datetime.date`, meaning midnight UTC at the start of that day.

Every one of these checks runs before any request, so a refused argument sends nothing (R-6).

**Applies to:** every parameter of a public method that takes a calendar day or a point in time.

**Reason:** the day a `datetime` falls on depends on the time zone it is read in, and the wrong
zone gives the wrong day without an error. An aware `datetime` names one instant exactly; a
naive one has no zone, so the library would have to guess one.

**Mark:** Review

### A-6 Stock and option orders default to gfd, crypto orders to gtc

An order method that takes `time_in_force` checks it before anything is sent: a `str` the method
doesn't take raises `ValueError`, and a value that isn't a `str` raises `TypeError` (A-7, R-6).

- A stock or option order method defaults to `"gfd"` (good for the day): an order that hasn't
  filled by the close expires instead of resting and filling on a later day. To keep an order
  open, a caller passes `"gtc"` (good till cancelled). A stock or option market order refuses
  `"gtc"`.
- A crypto order method that takes `time_in_force` defaults to `"gtc"`, a market order included.
  The values it takes depend on the API it goes through:
  - `order_crypto` and the `order_buy_crypto_` and `order_sell_crypto_` methods go through the
    API the Robinhood app uses, and take only `"gtc"`.
  - The `order_crypto_api_` methods go through Robinhood's official Crypto Trading API. Its stop
    orders, `order_crypto_api_stop_loss` and `order_crypto_api_stop_limit`, take the four values
    that API's
    [published schema](https://docs.robinhood.com/crypto/trading/#tag/Trading/operation/api_v1_post_crypto_trading_order)
    lists: `"gtc"`, `"gfd"`, `"gfw"` and `"gfm"`. Its market and limit orders,
    `order_crypto_api_market` and `order_crypto_api_limit`, take no `time_in_force`.

  A crypto order's value is matched without regard to letter case, with spaces around it
  trimmed, and sent lower-cased.

**Applies to:** every public method that places an order.

**Reason:** the stock and option default is the one
[Robinhood Legend's order ticket](https://robinhood.com/us/en/support/articles/legend-behaviors-and-settings)
uses. A market order left to rest fills at whatever price a later session opens at, so a stock or
option market order refuses `"gtc"`. Crypto trades around the clock, so a crypto order has no
close to expire at.

**Mark:** Review

### A-7 A choice that isn't a str raises TypeError

A choice argument takes one value from a fixed list of strings, such as an order's `side`,
`time_in_force`, `market_hours`, `trail_type`, `amount_in`, `direction` or `position_effect`,
or a read's `interval`, `span`, `bounds`, `price_type` or `option_type`. A value that isn't a
`str` raises `TypeError` naming the argument and the type given; `None` is such a value too,
except for a choice whose default is `None`, where it means no choice is made.
A `str` outside the list raises `ValueError` naming the argument and the values it takes. Both are
checked before anything is sent (R-6). The value is matched by its text as written, with no
trimming or case folding, except a crypto order's `time_in_force` (A-6), the option reads'
`option_type` and `get_top_movers_sp500`'s `direction`; a `str` subclass's own equality isn't
used.

**Applies to:** every choice argument of every public method.

**Reason:** a value of the wrong type is a mistake in the calling code, as a `float` or `bool`
number is, and raises the same exception a number of the wrong type does. One exception for the
wrong type and another for the wrong value tells the caller which mistake was made, the same in
every area.

**Mark:** Review

### A-8 A read's choice is a Literal, an order's a str

A choice argument (A-7) of a method that reads from Robinhood is annotated with a `Literal` of the
values it takes, such as `interval: Interval` with `Interval = Literal["5minute", ...]`, or
`option_type: OptionType | None` where `None` is its default. A choice argument of a method that
places an order is annotated `str`. A choice taken through a `**` parameter, as a key of the
`TypedDict` its `Unpack` names, follows the same rule. A method that does neither, such as
`sign_crypto_api_request`, whose `method` is usually an HTTP library's `request.method`, keeps
`str`.

**Applies to:** every public method that reads from Robinhood or places an order.

**Reason:** a `Literal` lets a type checker catch a mistyped read choice before the call runs. An
order's choice stays `str` so that a caller holding the value in a `str` variable, read from a
form or a file, places the order without a cast; the order method checks the value before
anything is sent (A-7).

**Mark:** Checked — constrains parameter annotation

## Returns and errors

### R-1 A call returns a model, a list of models or a value

The method, not its arguments, fixes what a call returns:

- A call that reads one record returns one model instance.
- A call that reads a collection, or takes several tickers, returns a flat `list` of models, or
  of values where each entry is one value (`get_latest_price`): one entry per record, never a
  list of lists, and a list for one item as for several. An entry may stand for a symbol
  Robinhood doesn't know, or for a price its quote lacks (R-8). Where 3.4.16 returned a
  dictionary keyed by symbol (`build_holdings`), the call returns a `dict` of models keyed the
  same way.
- A call whose results arrive over time, such as a subscription to updates, returns a stream
  that gives one model at a time (R-7), for one ticker as for several.
- A call whose result is one value, such as an ID, a name or a total, returns that value bare,
  and its name says which value (`get_crypto_id`, `get_name_by_symbol`, `get_total_dividends`).
- A call that places, changes or cancels something returns the model of the record Robinhood
  sends back for it. Where its return type includes `None`, it returns `None` when Robinhood's
  response has no body or, for a cancel, is an empty JSON object, `{}`; a call that always
  returns the record raises `UnexpectedResponseError` instead (R-9). Among the calls that place
  or cancel an order or move money, only a cancel's return type includes `None`: every other one
  raises for a response with no body. Unlinking a bank account returns `None` for a response
  with no body. R-9 lists the further replies for which the official Crypto Trading API's cancel
  returns `None`.
- The official Crypto Trading API's raw methods return what their endpoint sends: the decoded
  JSON (`get_crypto_api_raw`, `post_crypto_api_raw`) or the signature headers
  (`sign_crypto_api_request`), not a model.
  [Raw requests to the official Crypto Trading API](#raw-requests-to-the-official-crypto-trading-api)
  says why.
- Otherwise, `None` means only that there is no such record (R-10).

Models carry `.raw`, the original payload. Model fields and number types are in the
[API reference](reference.md).

**Applies to:** every public method.

**Reason:** a caller writes code against the result without first probing the method, and their
type checker knows the result's attributes.

**Mark:** Review

### R-2 Every method declares a concrete return type

A public method has a return annotation, and `typing.Any` appears nowhere in it.

**Applies to:** every public method. `__init__` is not a public method.

**Reason:** the annotation tells a caller and their type checker which of R-1's shapes a method
returns, and `Any` would hide it.

**Mark:** Checked — constrains return annotation

### R-3 Several tickers give a list

A method with a parameter named `input_symbols` returns a `list`: its return annotation is
`list[...]`. A call whose result arrives over time returns a stream instead (R-7).

Where the list holds one entry per symbol (R-8), the entry type includes `UnknownSymbol`, as in
`get_quotes`'s `list[StockQuote | UnknownSymbol]`, and for `get_latest_price` also `NoPrice`:
`list[Decimal | UnknownSymbol | NoPrice]`. The checker confirms only that the return annotation
is a `list[...]`; a reviewer checks the entry type.

**Applies to:** every public method with a parameter named `input_symbols`, except one whose
return annotation is a stream under R-7.

**Reason:** the shape follows the method, not how many tickers the caller passes (R-1), so
`get_quotes("AAPL")` returns a list of one quote.

**Mark:** Checked — constrains return annotation

### R-4 No argument changes the return type

No parameter selects what a call returns: not one field of the result (3.4.16's `info=`), not
the raw HTTP response (3.4.16's `jsonify=False`), and not another shape of the same data (the
`data_type` of 3.4.16's `load_account_profile`). Two different results are two methods.

**Applies to:** every public method.

**Reason:** with models, one field of a record is an attribute and the field of every record a
list comprehension, both typed. A parameter that changes the type turns the annotation into a
union every caller has to narrow. A rejected order raises an exception that carries Robinhood's
status and body (R-6), which is what `jsonify=False` was used to see.

**Mark:** Review

### R-5 No info, jsonify or jsonify_data parameter

No method has a parameter named `info`, `jsonify` or `jsonify_data`.

**Applies to:** every public method and `__init__`.

**Reason:** these are 3.4.16's return-type switches (R-4). Most 3.4.16 read functions take
`info`, so the check catches a method ported with one of them.

**Mark:** Checked — constrains parameter name

### R-6 A failure raises

A failure raises. The one failure that doesn't raise is a local step after Robinhood has acted.
A name that matches nothing is R-8's, the reply to a POST that may have acted R-9's, and an
empty result R-10's.

- **A failed request.** A request that fails (no response, a timeout, or a failure status from
  Robinhood) raises an exception that carries the status and the response body when there is
  one. A collection read raises when any of its pages fails; it never returns the pages it got.
- **An input checked before sending.** An input the library can check, such as
  [a number of a type it doesn't accept](reference.md#numbers-a-method-accepts) or a price off
  the increment Robinhood accepts, raises before anything is sent.
- **A local step after Robinhood has acted.** Once Robinhood has acted on a call (placed an
  order, issued tokens), a local step that fails afterwards, such as saving the session or
  writing a file, is logged and doesn't raise: the call returns what Robinhood answered. No other
  failure is logged instead of raised.
- **A response the library can't read.** A response value the library can't convert raises an
  exception that names the field. A record missing a field the call needs, in a response
  otherwise of the shape the call expects (an instrument or a crypto pair with no id), raises
  `IncompleteResponseError`, which names the field, unless the call puts a `NoPrice` entry in
  its place. `IncompleteResponseError` is a `GreenrobinStocksError`, not a `RequestFailedError`:
  it has no status to carry, and `except RequestFailedError` doesn't catch it.

**Applies to:** every public method.

**Reason:** a caller has to tell a result from a failed request. Raising before a request costs
nothing, but raising after Robinhood has acted would hide what it did, so the caller would lose
tokens Robinhood issued.

**Mark:** Review

### R-7 A result that arrives over time is a stream the caller may close; closing its client ends it

A call whose results arrive over time on a connection it keeps open, such as a subscription to
quote updates, returns a stream: an open connection the caller reads one model at a time and
may close when they are done. Closing the client that opened it ends it.

- **The call.** Calling the `Client` method, or awaiting the `AsyncClient` method, checks and
  looks up its input, opens the connection, sends every symbol of the set in one subscription
  message, and returns the stream. Robinhood acknowledges no subscription, so the call doesn't
  wait for a reply: a refused subscription raises later, from the stream.
- **What it returns.** On `Client`, the stream is an iterator: `for` gives one model per update.
  The `AsyncClient` method is a coroutine, and awaiting it gives the asynchronous counterpart:
  `async for` gives the same models in the same order. Each item is one model of one update for
  one symbol (R-1). Where Robinhood sends several updates in one message, the stream gives them
  one at a time in the order they came, never as a list.
- **Return annotation (R-2).** The `Client` method's annotation is a stream class that is a
  `collections.abc.Iterator` of the model and has `close()`, `__enter__()` and `__exit__()`. The
  `AsyncClient` method's annotation is a stream class that is a `collections.abc.AsyncIterator`
  of the model and has `aclose()`, `__aenter__()` and `__aexit__()`. Both classes are public and
  exported (N-7). `Iterator[...]` or `Generator[...]` doesn't meet the rule: neither is a stream
  the caller can stop with `with`.
- **Stopping.** The caller stops a stream by calling `close()` (`Client`) or awaiting `aclose()`
  (`AsyncClient`), or by leaving the `with` or `async with` block that holds it. Stopping closes
  the connection; the loop then ends without an exception, no further model arrives, and
  stopping again does nothing.
  - `close()` may be called from another thread while the loop waits, and `aclose()` from
    another task: the wait ends at once, with no model. A second stop from another thread or
    task returns once the first has released the connection.
  - Closing the client (`close()` on `Client`, awaiting `close()` on `AsyncClient`), or leaving
    its `with` or `async with` block, ends every stream the client opened as a stop does, also
    when the caller passed `http_client`. An `http_client` the caller passed stays open for them
    to close; closing it directly, without the client's `close()`, is outside the library's
    control and can leave a `Client` stream's read blocked.
  - A call whose opening the client's close stops raises `ConnectionFailedError`.
  - A client garbage-collected with a stream still open emits a `ResourceWarning`, as an
    unclosed file does.
  - A Ctrl-C (`KeyboardInterrupt`) or a cancellation while the call opens the connection
    leaves the connection to the client's close, best effort: a Ctrl-C landing inside the
    connection's construction, or just after it, can leave one the close doesn't end.
  - Cancelling the task that waits on an `AsyncClient` stream closes the connection, and the
    cancellation propagates.
  - When the caller's code raises inside the block or leaves it, the connection is closed and
    the caller sees their own exception.
- **Failures (R-6).** The loop ends normally only after the caller stops the stream or closes its
  client. Every other end raises from the loop: a refused message, a stream that Robinhood ends
  or whose connection is lost, a stream silent for longer than the method's documented bound. An
  unknown symbol raises, naming it, before the stream is opened; R-8's one-entry-per-symbol
  exception doesn't apply. A symbol is subscribed under the stream's spelling, a share class's
  `.` written as `/` (`BRK/B` for `BRK.B`), and each update carries the caller's. A symbol the
  lookup knows but the stream answers under any other spelling isn't caught: its events don't
  match the symbol sent, and the stream doesn't update.
- **Waiting.** On `Client`, the calling thread waits for each update. On `AsyncClient`, every
  wait (the lookup, the opening, each update and the close) is awaited, so other tasks run
  meanwhile and nothing blocks the event loop.
- **Names (N-3, R-3).** The parameters take the names other methods give the same thing:
  `input_symbols` for one or more tickers, as `get_quotes` takes them, or `symbol` for exactly
  one. R-3 doesn't apply, since the annotation is the stream, not a list, but the shape still
  follows the method: one ticker gives a stream, as several do.

**Applies to:** every public method whose return annotation is a class that is a
`collections.abc.Iterator`, or a `collections.abc.AsyncIterable`. The asynchronous scope is the
wider one on purpose: an asynchronous iterable that isn't an `AsyncIterator` falls under the rule
and fails its return-annotation bullet. The synchronous scope stops at `Iterator`, since a `list`
is iterable too.

**Reason:** updates keep arriving until the caller stops them, so the caller iterates a stream
that gives each one, typed, as it comes. An open connection holds a socket and the session, so
the caller needs a way to stop it that works from the loop, from another thread or task, and on
an error; `with` and `close()`, and `async with` and `aclose()`, are the forms the standard
library uses (`contextlib.closing`, `contextlib.aclosing`). Raising for an unknown symbol before
opening the stream keeps a typo from becoming a stream that never updates, which a caller
couldn't tell from a quiet market.

**Mark:** Checked — constrains return annotation

### R-8 A name that matches nothing raises, or gets an entry naming it

A call that resolves each thing the caller names to its record (a symbol to its instrument, an
order ID to its order, an option's symbol, expiration date, strike and type to the option)
raises when one of them matches nothing. For a symbol:

- A method that takes a single `symbol` raises for one Robinhood doesn't know, naming it.
- A method that takes `input_symbols` (instruments, quotes, fundamentals and the like) instead
  returns one entry per symbol, in the order asked, even for one ticker. For a symbol Robinhood
  doesn't know, that entry is an `UnknownSymbol` naming the symbol, so none goes missing
  silently. The official Crypto Trading API's `get_crypto_api_estimated_price`, which takes one
  symbol, is an exception: Robinhood refuses the request for a pair it doesn't list, so it raises
  `RequestRefusedError` naming no symbol. Its `get_crypto_api_best_bid_ask` gives an
  `UnknownSymbol` entry also for a pair Robinhood lists but won't trade, since Robinhood refuses
  that pair with the same 400 naming it; the pair's `status` in `get_crypto_api_trading_pairs`
  tells the two apart.
- `get_latest_price` likewise puts a `NoPrice` entry, which names the symbol and the field, in
  place of a symbol Robinhood knows whose quote has no value for the price it reads.
- The `find_options_by_*` methods, which search several tickers, put a `NoTradableChain` entry,
  which names the ticker, in place of a ticker with no tradable option chain, and return the
  other tickers' results.
- Each entry stands for one symbol only: a request failure (an HTTP error or a malformed
  response) still raises for the whole call (R-6).
- A call whose result arrives over time raises for an unknown symbol before the stream is
  opened (R-7).

**Applies to:** every public method that resolves a symbol, an order ID or an option the
caller names to its record.

**Reason:** a caller has to tell a wrong symbol from an empty result.

**Mark:** Review

### R-9 The reply to a POST that may have acted is read apart

Robinhood may have acted on a POST that places or cancels an order, makes a deposit, a
withdrawal or a transfer between accounts, or unlinks a bank account, so its reply is handled
apart:

- A reply with a body that can't be read as the order, the transfer or the bank account, or
  has no ID, raises `UnexpectedResponseError`, a `RequestFailedError`, never
  `UnreadableFieldError`. Its `body` is the reply, and its message says the order may have
  been placed, the cancel accepted, the transfer made or the account unlinked.
- Among the typed POSTs that place or cancel an order or move money, only a cancel returns
  `None`: for a reply with no body, and for an empty JSON object, `{}`. Every other one, an app
  crypto order and a bank deposit or withdrawal included, raises the same
  `UnexpectedResponseError` for a reply with no body, and for `{}`, which has no ID. Unlinking a
  bank account returns `None` for a reply with no body. The official Crypto Trading API's cancel
  also returns `None` for a 2xx JSON string, since v2 answers a cancel it took with one; a 2xx
  `text/plain` body raises `UnexpectedResponseError`, as for every other typed POST.
  `post_crypto_api_raw` reads no reply as a record: it returns the decoded JSON, and `None` for
  an empty or 2xx `text/plain` reply.
- The POST is sent once, and sent again only after a 401 that renews the session (the official
  API's POSTs, `post_crypto_api_raw` included, are never resent).
- When the POST that places an order fails after it may have reached Robinhood, the exception
  carries the note "The order may have been placed, so read the open orders and the recent order
  history before placing it again; its ref_id is {ref_id}." A bank deposit's or withdrawal's POST
  carries "The transfer may have been made: read the bank transfers before trying again; its
  ref_id is {ref_id}." `{ref_id}` stands for the `ref_id` the POST was sent with: the caller's
  `ref_id` argument, or the one the library drew. The error's `ref_id` attribute holds that id,
  and so does an `UnexpectedResponseError` for an order's or a bank transfer's success reply that
  can't be read, whose message ends with the same clause. On every other `RequestFailedError`,
  those carrying one of the notes below included, `ref_id` is `None`; an exception that isn't a
  `RequestFailedError` has no `ref_id` attribute. A transfer between accounts carries
  "The transfer may have been made: read get_unified_transfers() before trying again." A POST
  sent with
  `post_crypto_api_raw` carries "Robinhood may have acted on this request: before sending it
  again, look for what it did, such as an order's client_order_id in get_all_crypto_api_orders(),
  or a cancelled order's state through get_crypto_api_order_info(); whether those reads see an
  order placed through v2 is unchecked live, as the Limitations page says, so look in the
  Robinhood app too." A single cancel of a stock, option, app crypto, futures or official Crypto
  Trading API order carries "The cancel may have been accepted, so read the order back before
  cancelling it again."; the cancels a cancel-all sends carry none, since its run counts each
  failed cancel. Each of these POSTs, and the one that unlinks a
  bank account, carries its note after exactly the failures
  [When an order may have been placed](error-handling.md#when-an-order-may-have-been-placed)
  lists, by status, as ones Robinhood may have acted on; a POST never sent carries none.
- `transfer_funds_between_accounts`' docstring and the error guide say which of its
  `UnexpectedResponseError`s were raised before the transfer's create request was sent.
- After a timeout or one of these failures, a caller reads the open orders and the recent
  order history before placing the order again, the order, read back, before cancelling it
  again, the bank transfers before making the transfer again, `get_unified_transfers()` before making a transfer between accounts again,
  or the linked bank accounts before unlinking again. An order or a bank transfer is looked up
  there by the error's `ref_id`. Whether Robinhood deduplicates a resent or reused `ref_id` is
  unknown, so don't rely on it: sending the same `ref_id` again may place the order or make the
  transfer a second time.
- A failure once the POST of an official Crypto Trading API order method, `order_crypto_api_*`,
  was sent or tried raises a `CryptoApiOrderSentError` subclass, whose `client_order_id` names
  the order to look for before placing it again. After the same failures as an app order's, it
  carries the note "The order may have been placed, so look for its client_order_id in
  get_all_crypto_api_orders() before placing it again; its client_order_id is
  {client_order_id}.", a success reply whose body isn't JSON or is nested too deeply to decode
  included. Any other success reply that can't be read as the order, such as one with no body
  or `{}`, carries no note: its message ends with the same clause. `{client_order_id}` stands
  for the id the POST was sent with: the caller's `client_order_id` argument, or the one the
  library drew.

**Applies to:** every public method that sends a POST that may act: one that places or
cancels an order, makes a deposit, a withdrawal or a transfer between accounts, or unlinks a
bank account, and `post_crypto_api_raw`.

**Reason:** Robinhood may have acted on such a POST, so a caller who took its failure for
nothing done would retry an order it already placed.

**Mark:** Review

### R-10 An empty result is empty

An empty result means there is nothing, and no call returns `None`, `[]` or a partial result to
signal a failure: a failure raises (R-6).

- A call that filters a collection by criteria, such as
  `find_options_by_expiration_and_strike`, returns `[]` when nothing matches.
- A collection read that finds no record, such as the positions of an empty account, returns
  `[]`.
- A call for one record the caller doesn't name, such as the login's crypto account, returns
  `None` when there is none, and its return annotation includes `None`.

**Applies to:** every public method that returns a collection, or a record the caller doesn't
name.

**Reason:** a caller has to tell "nothing there" from "the request failed".

**Mark:** Review

## Models

These rules cover the models the public methods return: their fields and what each field holds.
A model's class name follows N-5: where two areas return the same kind of record, the name starts
with the asset class. A record every area returns has one model with no prefix: `Money`,
Robinhood's money object.

### M-1 Field names are snake_case

A model's field name matches the pattern of N-1, and no field is named `raw`. A field is read
from Robinhood's payload key of the same name. Where Robinhood's key differs, such as the
camelCase `orderId`, the field reads that key under its own snake_case name
(`FuturesOrder.order_id`), and its docstring's Attributes entry names the key. One field keeps
Robinhood's key as its name: `StockHistoricalSeries.InstrumentID`.

**Applies to:** every field of every exported model.

**Reason:** PEP 8's style for attributes, as N-1 and N-2 apply it to methods and parameters. A
caller writes `contract.product_id` beside `quote.instrument_id` and every other area's fields,
and the Attributes entry still matches each field to its key in `.raw`.

**Mark:** Review

### M-2 A field missing, null or "" reads None

A field Robinhood leaves out of its answer, sends as `null` or sends as `""` reads `None`, so
its annotation includes `None`. The exception is a field the library never returns its model
without: every read that returns the model refuses a record lacking the field, keeps only
records naming the value the call sent, or sets the field itself. That field is typed without
`None`, as `FuturesQuote.instrument_id` is. A value that is present but can't be read as the
field's kind raises `UnreadableFieldError` (R-6); it never reads as `None`.

**Applies to:** every field of every exported model.

**Reason:** Robinhood leaves a field out, or blanks it, from one record to the next. One reading
of the three lets a caller test `is None` once, and an unreadable value fails the read rather
than passing for an absent one. A field typed without `None` passes into the next call with no
check, as a quote's `instrument_id` does into `get_futures_contract_by_id`.

**Mark:** Review

### M-3 Amounts and prices are Decimal, counts and sizes int

A number field is a `Decimal` where Robinhood's value can hold a fraction: amounts and prices,
and the quantities, rates and averages that can be fractional, crypto's volumes among them, and
a watchlist item's volume, since the item may not be a stock. It is an `int` where the value is
a whole number: a count, a bid or ask size, a volume that only a stock or an option has, such
as `get_fundamentals`', a year. No field is a `float`.

**Applies to:** every number field of every exported model.

**Reason:** a `float` can't hold most decimal prices exactly, so sums and comparisons drift. A
`Decimal` keeps the value Robinhood sent, and an `int` says the value has no fraction.

**Mark:** Review

### M-4 A day is a date, a point in time an aware datetime

A field holding a calendar day is a `datetime.date`. A field holding a point in time is a
`datetime.datetime` with a time zone. A field holding a time of day that Robinhood sends with no
zone, such as `FuturesContract.settlement_start_time`, is a naive `datetime.time`. A model that
keeps a day as text says so in its docstring.

**Applies to:** every date and time field of every exported model.

**Reason:** a caller compares and subtracts days and times with their own, which text doesn't
allow and a naive point in time gets wrong across zones. A-5 splits arguments the same way.

**Mark:** Review

### M-5 .raw holds the payload as received

Every model has `.raw`: the payload it was read from, the same object, unchanged, every key the
model doesn't declare included, unless the model's docstring says otherwise: a model the library
builds or combines says there what its `.raw` holds. A nested model's `.raw` is its own part of
the payload. A key the model doesn't declare never fails a read.

**Applies to:** every exported model.

**Reason:** Robinhood sends more keys than the models declare, and a field is typed only once a
live answer has shown its key. `.raw` keeps the rest reachable without waiting for a release.

**Mark:** Review

### M-6 A model equals only itself

Two models compare equal only when they are the same object, even when read from equal payloads,
and a model hashes by identity.

**Applies to:** every exported model.

**Reason:** a model's declared fields are only part of the record Robinhood sent, so equal fields
don't make two records the same. Compare the fields you need.

**Mark:** Review

### M-7 A model prints without its values

A model's repr names its class and nothing it holds, as `object`'s does:
`<greenrobin_stocks.StockQuote object at 0x...>`.

**Applies to:** every exported model.

**Reason:** a model holds account data, such as balances, account numbers and positions. A repr
that printed it would put that data in every log line and traceback that shows the model.

**Mark:** Review

## Docstrings

These rules cover the docstrings in `src/greenrobin_stocks`: the public ones, which the
[API reference](reference.md) shows, and the private ones contributors read beside the code.

### D-1 A docstring is Google style and opens with what the call does

A docstring is Google style. Its summary line says what the call does, or what the object is.

**Applies to:** every docstring in the package.

**Reason:** ruff's `D` rules check the Google layout, and Sphinx's napoleon extension reads it
to build the API reference.

**Mark:** Review

### D-2 The body holds only what a caller acts on

The body holds only what changes how a caller uses the call or object:

- an order placed or money moved;
- a side effect, such as a request sent or a file written;
- behaviour that would surprise a competent caller;
- when to use the call rather than a sibling.

A warning that an order or transfer may have gone through stays. The body leaves out the change
history, comparisons with robin_stocks, request mechanics a caller doesn't act on, and a fact
another docstring tells: it points to that docstring instead. When unsure whether a caller acts
on a sentence, keep it.

**Applies to:** every docstring other than a module's (D-9) or a `_`-named helper's (D-10).

**Reason:** the API reference prints every sentence for every caller, and sentences no caller
acts on bury the ones they must, such as a warning that an order may have been placed. A routine
the package doesn't export is read by whoever calls it from another module, who reads its
docstring the same way. The [migration guide](migrating.md) holds the comparisons with
robin_stocks. A sentence a caller needed and lost costs them more than one they skip, so doubt
keeps it.

**Mark:** Review

### D-3 Args gives each argument's meaning and values, not its type

`Args:` gives each argument's meaning and the values it accepts. It gives the type only where
the annotation is wider than what the call accepts. What a type declares, such as a
`TypedDict`'s keys or a `Literal`'s values, isn't listed again: the entry names the type. A `**`
argument typed with `Unpack` names its `TypedDict`.

**Applies to:** every `Args:` section.

**Reason:** the signature shows each type, and the API reference prints the signature with the
docstring. A type, key or value written out again can fall behind the annotation that declares
it.

**Mark:** Review

### D-4 Returns says what comes back, the empty case included

`Returns:` or `Yields:` says what comes back, the empty case included, such as `[]` when nothing
matches (R-10). A property has neither section: its summary says what it is.

**Applies to:** every `Returns:` and `Yields:` section, and every property's docstring.

**Reason:** an empty result means there is nothing (R-10), so a caller needs to know what the
empty result looks like. A property is read as an attribute, and its summary already says what
it holds.

**Mark:** Review

### D-5 Raises names every exception class the call raises

`Raises:` names every exception class the call raises, one line each, saying when. The call's
argument checks take one `TypeError` line and one `ValueError` line, naming the cases a caller
would hit.

**Applies to:** every public method, and every other docstring with a `Raises:` section.

**Reason:** a caller catches by class (N-6), so a class the section leaves out is one they don't
know to catch. A failed argument check is a mistake in the calling code, which the caller fixes
rather than catches, so one line per class says enough.

**Mark:** Review

### D-6 Attributes lists every field, without its type

`Attributes:` lists every field the class declares, with its meaning and any rule its type can't
show, such as a time zone required or a `bool` refused. It never gives the type. A model also
names the keys it leaves only in `.raw` (M-5).

**Applies to:** every exported model and `TypedDict`, and every other class docstring with an
`Attributes:` section.

**Reason:** the API reference prints each field's annotation beside its entry, so a type word
shows twice, and nothing tests it against the annotation. The `.raw` keys tell a caller what
else they can read from the record.

**Mark:** Review

### D-7 A TypedDict that mirrors a model repeats the model's entries

A `TypedDict` whose keys are a model's fields repeats the model's `Attributes:` entry for each
key, rather than pointing to it, and adds only the key's own rule, such as a time zone required
or `None` only.

**Applies to:** every exported `TypedDict` whose keys are fields of a model, such as
`StockOrderFilters`, whose keys are fields of `StockOrder`.

**Reason:** the `TypedDict`'s page in the API reference reads on its own. It is the exception to
D-2's pointer to a fact another docstring tells.

**Mark:** Review

### D-8 An AsyncClient method's docstring equals its Client twin's

Each `AsyncClient` method's docstring equals its `Client` twin's, apart from what
`tests/client/test_docstring_twins.py` allows to differ. An edit to one is made to both.

**Applies to:** every public method and `__init__` of `Client` and `AsyncClient`.

**Reason:** one description serves both clients (N-4). The two docstrings are written out in
full, so an edit to one can leave the other behind; `tests/client/test_docstring_twins.py`
fails when they differ.

**Mark:** Review

### D-9 A module docstring says what the module holds

A module docstring says in a line or two what the module holds.

**Applies to:** every module in the package.

**Reason:** every submodule is private (N-7), so its docstring serves a contributor looking for
where code lives; the classes and functions in it carry their own docstrings. The package's own
docstring opens the [API reference](reference.md), where it says what the package is.

**Mark:** Review

### D-10 An internal routine's docstring keeps what its code can't say

A `_`-named helper's docstring opens with the summary line D-1 asks for, then keeps only why the
helper exists and its traps. A routine the package doesn't export but names without `_` follows
D-2 and keeps short `Args:`, `Returns:` and `Raises:` sections.

**Applies to:** every function, method and class named with a leading `_`, and every routine
named without `_` that the package doesn't export.

**Reason:** a private helper is read beside its code, which already shows how it does what its
summary says; the rest of its docstring holds what the code can't say. A name without `_` is, by PEP 8's convention, for use
outside its own module, where a caller reads the sections rather than the body.

**Mark:** Review

## Decisions

What these rules settle for public names
([#60](https://github.com/Jartan-LLC/greenrobin-stocks/issues/60)), order arguments
([#59](https://github.com/Jartan-LLC/greenrobin-stocks/issues/59)), single-field returns
([#27](https://github.com/Jartan-LLC/greenrobin-stocks/issues/27)), and raw requests to the
official Crypto Trading API.

### Public names (#60)

The functions 3.4.16 exported become public methods of `Client` and `AsyncClient`, except those
the migration guide lists as renamed or removed and those the table makes private. A 3.4.16
function outside the exports is removed, or private where 4.0.0 keeps it, whether or not the
3.4.16 reference documented it, unless the table makes it public (N-7).

| 3.4.16 name | 4.0.0 | Rule | Reason |
|---|---|---|---|
| `withdrawl_funds_to_bank_account`{#name-withdrawl-funds-to-bank-account} | Renamed `withdraw_funds_to_bank_account`, with no alias | N-3 | Misspelled. 4.0.0 renames without deprecated aliases; the support contract's deprecation rule applies from 4.0.0 on |
| `refresh_token`{#name-refresh-token} | Public method | N-7 | Renews the session's tokens: the call a scheduled job makes to keep a session alive |
| `order_trailing_stop`{#name-order-trailing-stop} | Public method | N-7, A-4 | The trailing-stop order that takes `side`, as `order` does for the other stock orders |
| `get_crypto_id`{#name-get-crypto-id} | Public method | N-7 | Returns the ID that `get_crypto_quote_by_id` takes |
| `get_unified_transfers`{#name-get-unified-transfers} | Public method | N-7 | A transfer read like `get_bank_transfers`, which 3.4.16 exports |
| `request_get`{#name-request-get} | Removed | N-7 | It takes a raw URL and returns raw payloads, so publishing it would freeze the request path under semantic versioning. Callers used it to see failed requests; every failed request now raises with Robinhood's status and body (R-6) |
| `request_post`{#name-request-post} | Removed | N-7 | As `request_get`. A rejected order or transfer raises with the status and body (R-6) |
| `request_delete`{#name-request-delete} | Removed | N-7 | As `request_get` |
| `request_document`{#name-request-document} | Removed | N-7 | As `request_get`, and it returns an HTTP library's response type, which the public API never exposes. The document methods download documents |
| `update_session`{#name-update-session} | Removed | N-7 | It edits the headers of the one shared session. Each client holds its own session, and `http_client=` (A-3) gives callers their own headers, proxies and hooks |
| `filter_data`{#name-filter-data} | Removed | N-7, R-4 | It implements `info=`, which 4.0.0 drops (#27 below) |
| the `jsonify_data`{#name-jsonify-data} parameter | Removed, with the request helpers | N-7, R-5 | It switches a request helper's result to the raw response; failures raise instead (R-6) |
| `login_required`{#name-login-required} | Removed | N-7 | A decorator for module-level functions, which 4.0.0 doesn't have; client methods check their own login state |
| `round_price`{#name-round-price} | Removed | N-7 | 4.0.0 refuses a caller's price off the increment Robinhood accepts (R-6) and rounds only the prices it computes, so a public rounding helper would publish a rule the library doesn't apply |
| `generate_device_token`{#name-generate-device-token} | Removed | N-7 | A step of the login flow. The device token is a credential, which callers don't handle |

### Order arguments (#59)

| #59 problem | Decision | Rule |
|---|---|---|
| The crypto order functions take `time_in_force` and `jsonify` by position | Every option of every order method is keyword-only, `time_in_force` included. No method takes `jsonify` | A-2, R-4, R-5 |
| `order`, `order_option_spread` and `order_buy_option_limit` take their leading arguments in different orders | One order: what is traded, the amount, the order's choices, the prices; an option's contract keyword-only | A-1 |
| `order_buy_trailing_stop` and `order_sell_trailing_stop` take no `account_number`, though `order_trailing_stop` does | Every stock and option order method takes keyword-only `account_number`, these two included. Crypto order methods take none | A-4 |
| Spread legs take the camelCase keys `expirationDate` and `optionType` | Spread legs take `expiration_date` and `option_type`, matching a single-leg option order's parameters. Their other keys stay: `strike`, `effect`, `action`, `ratio_quantity`, which already follow snake_case | N-3 |

Two order decisions outside #59:

- The single-leg option order methods that take a contract require `option_type`, `"call"` or
  `"put"`. One order trades one option; with 3.4.16's `"both"` default, the order went to the
  first option the lookup returned, which the caller didn't choose.
- Stock order methods take no `extended_hours`
  ([#46](https://github.com/Jartan-LLC/greenrobin-stocks/issues/46)). Each takes one
  `market_hours` argument, `"regular_hours"`, `"extended_hours"` or `"all_day_hours"`, and the
  order sends `extended_hours` true for either of the last two. Robinhood refuses an order whose
  two disagree ("Extended hours and market hours mismatch.").

The three methods #59 names, with A-1 applied. `self` and annotations are left out.
`time_in_force` defaults to `"gfd"` and `option_type` has no default, as in 4.0.0; the other
defaults are shown as in 3.4.16, and a method's reference entry gives its 4.0.0 defaults.

```python
def order(
    symbol,
    quantity,
    side,
    *,
    limit_price=None,
    stop_price=None,
    account_number=None,
    time_in_force="gfd",
    market_hours="regular_hours",
): ...


def order_option_spread(
    symbol, quantity, direction, price, *, spread, account_number=None, time_in_force="gfd"
): ...


def order_buy_option_limit(
    symbol,
    quantity,
    position_effect,
    price,
    *,
    expiration_date,
    strike,
    option_type,
    account_number=None,
    time_in_force="gfd",
): ...
```

### Single-field returns (#27)

| Question | Decision | Rule |
|---|---|---|
| Does 4.0.0 keep `info=`? | No. No method takes `info` | R-4, R-5 |
| What does a 3.4.16 caller of `info=` do instead? | Read the field from the returned model, or from each model of a returned list with a list comprehension. `.raw` holds the original payload, so `[quote.raw["ask_price"] for quote in rh.get_quotes(symbols)]` gives what 3.4.16 gave for `info="ask_price"` | R-1 |
| What does `get_option_market_data(..., info=...)` return over several tickers? | The call takes no `info`. It returns a flat list of market-data models, one list for one ticker as for several, which removes the list-of-lists shape #27 found broken; a caller reads the field from each model | R-1, R-3 |

### Raw requests to the official Crypto Trading API

`get_crypto_api_raw`, `post_crypto_api_raw` and `sign_crypto_api_request` reach the official Crypto
Trading API's endpoints the library doesn't wrap, such as v2's orders and prices, and sign a
request the caller sends.

| Question | Decision | Rule |
|---|---|---|
| What do they return? | The two send methods return the decoded JSON; `sign_crypto_api_request` returns a `dict` of the three signature headers. The library has no model for an endpoint it doesn't wrap. Despite "raw" in two of the names, none of the three returns the raw HTTP response that R-4 names (3.4.16's `jsonify=False`) | R-1 |
| Why does `sign_crypto_api_request` take `method` before `path`? | It follows the HTTP request line and Robinhood's own sample client, `get_authorization_header(method, path, body, timestamp)`. The send methods carry the method in their names and take `path` first | A-1 |
| Why are they public when #60 removed `request_get`? | `request_get` took any URL and returned the private API's payloads, so publishing it would have frozen the private request path. These take only a path under `/api/` on the official API's one host and send it through the checks the `crypto_api` methods use: a failure raises with the same exception types (R-6). Semantic versioning freezes that contract and the endpoints Robinhood publishes, not the request path | N-7 |
| Why a GET and a POST method, not one? | The verb that can place an order is in the name, a GET takes no body, and each docstring states its own failure contract: the POST is sent once, and a failure after it may have reached Robinhood carries a note | R-9 |
