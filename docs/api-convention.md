# Public API convention

This page states the rules the public API of greenrobin-stocks 4.0.0 follows: the methods of
`Client` and `AsyncClient`, the model classes they return, the exceptions they raise, and what
the package exports. Its Decisions section records what these rules settle for public names
([#60](https://github.com/Jartan-LLC/greenrobin-stocks/issues/60)), order arguments
([#59](https://github.com/Jartan-LLC/greenrobin-stocks/issues/59)) and single-field returns
([#27](https://github.com/Jartan-LLC/greenrobin-stocks/issues/27)).

Each rule has an ID: `N-` for names and visibility, `A-` for arguments, `R-` for returns and
errors, numbered from 1 in each family. An ID is stable: a corrected rule keeps its ID, and the ID
of a withdrawn rule is never reused, so a reference to `A-2` always means the same rule.

Each rule's **Mark** says how it is enforced:

- `Checked — constrains <part>`: the project's signature checker
  (`assert_follows_convention` in `tests/convention.py`) judges a method against the rule from
  its signature alone, as `inspect.signature` reports it without `self`, and from whether it
  is a coroutine function; a method that breaks it fails the test suite. The part is what a
  method changes to follow the rule: the method name, a parameter's name, kind, default or
  annotation, or the return annotation.
- `Review`: a reviewer applies the rule when the change is reviewed.

Every rule gives the same verdict for a `Client` method and the `AsyncClient` method of the same
name. R-7 is the one rule that judges each against its own client: a stream on `Client` and its
asynchronous counterpart on `AsyncClient`.

Other documents cover what this page leaves out:

- the deprecation rule, and which changes count under semantic versioning: the support contract;
- what became of each name greenrobin-stocks 3.4.16 exported, the private build this page
  compares 4.0.0 with: the API changes page;
- how to move code written for robin_stocks 3.4.0, the public release, to 4.0.0: the migration
  guide;
- how models convert fields, the number types in responses, and the number types inputs accept:
  the documentation of the models and of numeric inputs;
- the exception classes and which one a failure raises: the error-handling documentation;
- which account a call acts on when `account_number` is left out, and the session and login
  settings: the reference entries of those methods and the authentication guide.

## Names and visibility

### N-1 Method names are snake_case

A public method's name is lowercase ASCII words joined by single underscores: it matches
`[a-z][a-z0-9]*(_[a-z0-9]+)*`. A word after the first may be all digits (3.4.16's `get_top_100`).

**Applies to:** every method whose name doesn't start with `_`. `__init__` and the other dunder
methods are not public methods, so this rule doesn't apply to them.

**Reason:** it is PEP 8's style for functions and methods. Every 3.4.16 function already follows
it, so the rule renames nothing.

**Mark:** Checked — constrains method name

### N-2 Parameter names are snake_case

Every parameter name matches the pattern of N-1.

**Applies to:** every parameter of every public method and of `__init__`.

**Reason:** it is PEP 8's style for arguments. Every 3.4.16 parameter already follows it, so the
rule renames none.

**Mark:** Checked — constrains parameter name

### N-3 Names are kept and reused

A method that replaces a 3.4.16 function keeps that function's name. Its parameters keep their
3.4.16 names, and so do the keys of a dictionary it takes as an argument, such as a spread leg. A
name changes only where a rule or a decision on this page changes it, and the reason given there
says what the old name gets wrong: a misspelling, a style no other name uses, or a meaning it
doesn't have.

A new method or parameter takes the name an existing one gives the same thing: `symbol` for one
ticker, `input_symbols` for one or more tickers, `account_number`, `expiration_date`,
`strike_price` for a strike on a read and `strike` on an option order, `option_type`,
`time_in_force`, `market_hours`.

**Applies to:** the method names, parameter names and dictionary-argument keys of `Client` and
`AsyncClient`.

**Reason:** a call keeps its name and its parameters' names, apart from the renames the
migration guide and the API changes page list. Each rename costs every caller an edit, so it has
to fix something a caller would otherwise get wrong.

**Mark:** Review

### N-4 Both clients have the same names

For each public method of `Client`, `AsyncClient` has a coroutine method with the same name and
the same parameters (names, kinds and defaults); awaiting it gives what the `Client` method
returns, except for a call whose result arrives over time, where it gives that result's
asynchronous counterpart (R-7). The two constructors take the same parameters, and only the type
`http_client=` takes differs (A-3).

**Applies to:** every public method and `__init__` of `Client` and `AsyncClient`.

**Reason:** code moves from one client to the other by adding or removing `await`, and a caller
reads one description for both.

**Mark:** Review

### N-5 Model classes are named for one record

A model class has a CapWords name: a singular noun for the one record an instance holds (a stock
quote model is `StockQuote`, not `StockQuotes`). A call that returns several records returns a
list of the model (R-1). Where two areas return the same kind of record, the name starts with the
asset class, for example `StockOrder`, `OptionOrder` and `CryptoOrder`. A name has no `Model`,
`Data`, `Info` or `Response` suffix. A public type that a model field's annotation names, such as
an enumeration of states, follows the same rule.

**Applies to:** every model class, and every class a model field's annotation names.

**Reason:** CapWords is PEP 8's style for classes. The package exports every model from one
namespace, so the same kind of record from two areas needs two names. A suffix adds a word to
every annotation and tells the caller nothing.

**Mark:** Review

### N-6 Exception names end in Error

An exception class has a CapWords name that ends in `Error` and names the failure a caller
handles, not the module that raises it: a name such as `OrderRejectedError`, not `OrdersError`.

**Applies to:** every exception class the package exports.

**Reason:** PEP 8 asks for the `Error` suffix on exception classes that are errors. A name that
says what failed lets a caller write one `except` clause for each case they handle.

**Mark:** Review

### N-7 Public names are the exported ones

The public names are `Client`, `AsyncClient`, the model classes, the exceptions and every other
name in `greenrobin_stocks.__all__`, and the attributes of those classes whose names don't start
with `_`. Every other name is private. Callers import public names from `greenrobin_stocks` only.

- `__all__` lists classes and no functions, because the package has no module-level API
  functions. A function defined at the top level of a module is private.
- The functions 3.4.16 exported become public methods of `Client` and `AsyncClient`, except those
  the migration guide lists as renamed or removed and those a decision below makes private. A
  3.4.16 function outside the exports is removed, or private where 4.0.0 keeps it, whether or not
  the 3.4.16 reference documented it, unless a decision below makes it public.
- A private name starts with `_`. Every submodule of the package is private, and its name starts
  with `_`; the names inside a private module need no further mark. A private method or attribute
  of a public class starts with `_`.
- A class that a public signature or a public model field names is public and exported, so a
  caller can use it in an annotation. Every exception a public method raises is exported, and so
  is the base class the library's exceptions derive from, so a caller can catch them.
- The base class of the models is private. Callers use the attributes each model documents,
  `.raw` included.
- Dunder names such as `__version__` keep their usual Python meaning.

**Applies to:** every name in the package.

**Reason:** semantic versioning covers the public names, so a caller has to be able to tell them
apart, and PEP 8 asks for a leading underscore on internal names even where `__all__` is set.
Private submodules let a later release move code between files without breaking an import. A
private model base leaves the model machinery free to change, since each model's attributes are
what callers rely on.

**Mark:** Review

## Arguments

These rules apply to the methods of `Client` and `AsyncClient`, `__init__` included. Callers don't
build models or library exceptions, so the constructors of those classes are outside them.

### A-1 Leading arguments come in one order

A method's positional parameters come in this order, each group present only when the method
takes it:

1. What the call acts on: the ticker (`symbol` or `input_symbols`), or the ID, URL or name the
   method looks up (such as `order_id`, `option_id`, `url` or `market`).
2. For a method that reads option data, the required option-contract parameters among
   `expiration_date`, `strike_price` and `option_type`, in that order.
3. The amount: `quantity`, `amount_in_dollars`, `quantity_or_price` or `amount`.
4. The order's choices: `side`, `direction`, `position_effect`, `credit_or_debit`, in that order.
5. The prices: `limit_price` before `stop_price`, or `price`, or `trail_amount`.
6. Any other required input.

A method that places an option order takes the contract keyword-only instead: `expiration_date`,
`strike` and `option_type` for one leg, `spread` for several legs.

A trailing-stop order method (`order_buy_trailing_stop`, `order_sell_trailing_stop` and
`order_trailing_stop`) takes `trail_type` keyword-only, with no default: `"percentage"` or
`"amount"`, saying whether `trail_amount` is a percentage or dollars.

**Applies to:** every public method of `Client` and `AsyncClient`.

**Reason:** two methods that take the same kinds of argument take them in the same order, so a
caller who knows one call knows the other. The order is the one the 3.4.16 stock order functions
use (`symbol`, `quantity`, then prices), so their positional arguments stay as they are.
3.4.16's `order_crypto` takes `side` before `quantity_or_price`; the method takes the amount
first, as `order` does, so a 3.4.16 call that passes them by position passes the side as the
amount, which is refused before anything is sent (R-6). On an option order, the strike and the
limit price are both prices: passed by position, a slip between them places a different order, so
the call names the contract. A read method keeps the required contract parameters positional, as
3.4.16 callers pass them. `trail_amount` reads as dollars, so with 3.4.16's `"percentage"`
default for `trail_type`, `order_sell_trailing_stop("X", 10, 5)` placed a 5% trail where the call
reads as a $5 one: the default, not the caller, chose what the number meant. Required and
keyword-only, `trail_type` is named in every call.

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
that adds or reorders options would change what an existing call means. A keyword-only option can
be added anywhere without breaking a call. The 3.4.16 stock order functions already take their
options this way. A call that passes an option by position fails at once with a `TypeError`, and
the migration guide lists the parameters that became keyword-only.

**Mark:** Checked — constrains parameter kind

### A-3 Constructors take keyword-only settings

`Client.__init__` and `AsyncClient.__init__` take only keyword-only parameters, each with a
default, so `Client()` builds a client with the default settings. Neither takes a `**` parameter,
which A-2 allows elsewhere. Both take the same parameters (N-4), among them:

- `http_client`: a caller-built `httpx2.Client` for `Client`, or `httpx2.AsyncClient` for
  `AsyncClient`, for proxies, event hooks and custom transports;
- `timeout`: the client's request timeout, in seconds;
- `max_retries`: how many times the client sends a GET answered 429 or 503 again.

N-1 doesn't apply to `__init__`; N-2 and A-2 do.

**Applies to:** `__init__` of a class named `Client` or `AsyncClient`.

**Reason:** a client is built before it logs in and holds its own settings, so building one needs
no argument, and migration starts with `rh = greenrobin_stocks.Client()`. Keyword-only settings
can grow without breaking a call (A-2).

**Mark:** Checked — constrains parameter kind, parameter default

### A-4 Every stock and option order method takes account_number

A method named `order`, or whose name starts with `order_` and doesn't contain `crypto`, has a
keyword-only parameter `account_number` whose default is `None`. With `None`, the client chooses
the account, as the method's reference entry says. The crypto order methods take no
`account_number`.

A-4 doesn't cover the two transfer methods, `deposit_funds_to_robinhood_account` and
`withdraw_funds_to_bank_account`, and the signature checker doesn't apply it to them. They
take a keyword-only `account_number` too, default `None`; with `None`, the request names no
account.

**Applies to:** a method named `order`, or whose name starts with `order_` and doesn't contain
`crypto`.

**Reason:** a caller with several accounts must be able to place every kind of stock and option
order in any of them; in 3.4.16, `order_buy_trailing_stop` and `order_sell_trailing_stop` couldn't.
Crypto orders go to the one crypto account, which needs no account number: the login's, which
3.4.16 finds without one, or for the `crypto_api` methods, the API key's. A keyword-only parameter
added later breaks no call.

**Mark:** Checked — constrains parameter name, parameter kind, parameter default

### A-5 A day refuses a datetime, and a point in time needs a time zone

An argument that names a date or a time is one of two kinds.

A calendar day, such as the day a market's hours are read for or an option's expiration date,
takes a `datetime.date` or a `str` written `YYYY-MM-DD`. A `datetime.datetime` raises
`TypeError`, because the day it falls on depends on the time zone it is read in. A string in
another form, or a day that doesn't exist, raises `ValueError`.

A point in time, such as the earliest update an order-history read covers or the bounds on when a
crypto record was created or updated, takes one of:

- a `str`, sent as given; a blank string raises `ValueError`;
- an aware `datetime.datetime`, converted to UTC and sent as `YYYY-MM-DDTHH:MM:SSZ`, with the
  microseconds added only when they aren't zero; a naive one raises `TypeError`;
- a `datetime.date`, meaning midnight UTC at the start of that day.

Every one of these checks runs before any request, so a refused argument sends nothing (R-6).

**Applies to:** every parameter of a public method that takes a calendar day or a point in time.

**Reason:** a day has no time of day, so reading a `datetime` as a day would mean choosing a time
zone for it, and the wrong zone gives the wrong day without an error. A point in time is one
instant, which an aware `datetime` names exactly; a naive one has no zone, so the library would
have to guess one. The strings 3.4.16 documents keep working: `YYYY-MM-DD` for a day, and an
order history's start date, which is still sent as given.

**Mark:** Review

### A-6 Stock and option orders default to gfd, crypto orders to gtc

An order method that takes `time_in_force` checks it before anything is sent: a value the method
doesn't take raises `ValueError` (R-6).

- A stock or option order method defaults to `"gfd"` (good for the day): an order that hasn't
  filled by the close expires instead of resting and filling on a later day. A caller who wants an
  order to rest passes `"gtc"` (good till cancelled). A stock or option market order refuses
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
uses. A stock or option market order refuses `"gtc"` because, left to rest, it fills at whatever
price a later session opens at. Crypto trades around the clock, so a crypto order has no close to
expire at and no later session to open into; 3.4.16's crypto orders default to `"gtc"` too.
3.4.16 defaulted its stock and option orders to `"gtc"`, except its four fractional stock orders,
which defaulted to `"gfd"`, and sent a crypto order's value as given.

**Mark:** Review

## Returns and errors

### R-1 A call returns a model, a list of models or a value

The method, not its arguments, fixes what a call returns:

- A call that reads one record returns one model instance.
- A call that reads a collection, or takes several tickers, returns a flat `list` of models, or of
  values where each entry is one value (`get_latest_price`): one entry per record, never a list of
  lists, and a list for one item as for several. The entry that stands for a symbol Robinhood
  doesn't know, or for a price its quote lacks (R-6), is one of the list's entries. Where 3.4.16
  returned a dictionary keyed by symbol (`build_holdings`), the call returns a `dict` of models
  keyed the same way.
- A call whose results arrive over time, such as a subscription to updates, returns a stream that
  gives one model at a time (R-7), for one ticker as for several.
- A call whose result is one value, such as an ID, a name or a total, returns that value bare, and
  its name says which value (`get_crypto_id`, `get_name_by_symbol`, `get_total_dividends`).
- A call that places, changes or cancels something returns the model of the record Robinhood sends
  back for it. Where its return type includes `None`, it returns `None` when Robinhood's response
  has no body or, for a cancel, is an empty JSON object, `{}`; a call that always returns the
  record raises `UnexpectedResponseError` instead (R-6).
- Otherwise, `None` means only that there is no such record (R-6).

Models carry `.raw`, the original payload. The fields of a model and the number type of a value
follow the model documentation; this page doesn't restate them.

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
`list[...]`. A call whose result arrives over time returns a stream instead (R-7). Where the list
holds one entry per symbol (R-6), the entry type includes `UnknownSymbol`, as in `get_quotes`'s
`list[StockQuote | UnknownSymbol]`, and for `get_latest_price` also `NoPrice`:
`list[Decimal | UnknownSymbol | NoPrice]`. The checker confirms only that the return annotation
is a `list[...]`; a reviewer checks the entry type.

**Applies to:** every public method with a parameter named `input_symbols`, except one whose
return annotation is a stream under R-7.

**Reason:** the shape follows the method, not how many tickers the caller passes (R-1), so
`get_quotes("AAPL")` returns a list of one quote.

**Mark:** Checked — constrains return annotation

### R-4 No argument changes the return type

No parameter selects what a call returns: not one field of the result (3.4.16's `info=`), not the
raw HTTP response (3.4.16's `jsonify=False`), and not another shape of the same data (the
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

**Reason:** these are 3.4.16's return-type switches (R-4), and most 3.4.16 read functions take
`info`, so a method ported with one of them fails the check.

**Mark:** Checked — constrains parameter name

### R-6 A failure raises; an empty result is empty

- A request that fails (no response, a timeout, or a failure status from Robinhood) raises an
  exception that carries the status and the response body when there is one. A collection read
  raises when any of its pages fails; it never returns the pages it got.
- An input the library can check before sending, such as a number of a type it doesn't accept or
  a price off the increment Robinhood accepts, raises before anything is sent.
- Once Robinhood has acted on a call (placed an order, issued tokens), a local step that fails
  afterwards, such as saving the session or writing a file, is logged and doesn't raise: the call
  returns what Robinhood answered.
- A call that resolves each thing the caller names to its record (a symbol to its instrument, an
  order ID to its order, an option's symbol, expiration date, strike and type to the option)
  raises when one of them matches nothing. For a symbol:
  - A method that takes a single `symbol` raises for one Robinhood doesn't know, naming it.
  - A method that takes `input_symbols` (instruments, quotes, fundamentals and the like) is the
    exception: it returns one entry per symbol, in the order asked, even when passed one ticker,
    and for a symbol Robinhood doesn't know that entry is an `UnknownSymbol` naming the symbol
    instead of a result, so none goes missing silently.
  - `get_latest_price` likewise puts a `NoPrice` entry, which names the symbol and the field, in
    place of a symbol Robinhood knows whose quote has no value for the price it reads.
  - Either entry stands for one symbol only: a request failure (an HTTP error or a malformed
    response) still raises for the whole call.
  - A call whose result arrives over time is not the `input_symbols` exception: an unknown
    symbol raises before the stream is opened (R-7).
- A response value the library can't convert raises an exception that names the field.
- A record missing a field the call needs, in a response otherwise of the shape the call
  expects (an instrument or a crypto pair with no id), raises `IncompleteResponseError`, which
  names the field, unless the call puts a `NoPrice` entry in its place as above. It is a
  `GreenrobinStocksError`, not a `RequestFailedError`: it has no status to carry, and
  `except RequestFailedError` doesn't catch it.
- The reply to a POST that places or cancels an order, makes a deposit or a withdrawal, or
  unlinks a bank account is the exception, since Robinhood may have acted on the POST:
  - A reply with a body that can't be read as the order, the transfer or the bank account, or
    has no ID, raises `UnexpectedResponseError`, a `RequestFailedError`, never
    `UnreadableFieldError`. Its `body` is the reply, and its message says the order may have
    been placed, the cancel accepted, the transfer made or the account unlinked.
  - Where the method's return type includes `None`, a reply with no body returns `None`, and so
    does an empty JSON object, `{}`, in reply to a cancel. A method that always returns the order
    raises the same `UnexpectedResponseError` for such a reply instead.
  - The POST is sent once, and sent again only after a 401 that renews the session.
  - When the POST that places an order fails after it may have reached Robinhood, such as on a
    5xx, a read or write timeout or a connection dropped after sending, the exception carries
    the note "The order may have been placed, so read the open orders and the recent order
    history before placing it again." A 4xx refusal and a POST never sent carry none. A bank
    transfer's POST follows the same rule, with the note "The transfer may have been made: read
    the bank transfers before trying again."
  - After a timeout or one of these failures, a caller reads the open orders and the recent
    order history before placing the order again, the bank transfers before making the
    transfer again, or the linked bank accounts before unlinking again.
- A call that filters a collection by criteria, such as `find_options_by_expiration_and_strike`,
  which lists the options matching an expiration date and a strike, returns `[]` when nothing
  matches.
- A collection read that finds no record, such as the positions of an empty account, returns `[]`.
- A call for one record the caller doesn't name, such as the login's crypto account, returns
  `None` when there is none, and its return annotation includes `None`.
- No call returns `None`, `[]` or a partial result to signal a failure, and apart from a local
  step after Robinhood has acted, no call logs a failure instead of raising.

**Applies to:** every public method.

**Reason:** in 3.4.16 a failed request logged an error and returned `None` or a list holding
`None`, so a caller couldn't tell "nothing there" from "the request failed", and a wrong symbol
looked like an empty result. Here an empty result means there is nothing, and every failure
reaches the caller as an exception, except a local failure after Robinhood has acted:
raising before a request costs nothing, while raising after it would hide what Robinhood did, so
the caller would lose tokens Robinhood issued or retry an order it already placed.

**Mark:** Review

### R-7 A result that arrives over time is a stream the caller closes

A call whose results arrive over time on a connection it keeps open, such as a subscription to
quote updates, returns a stream: an open connection the caller reads one model at a time and
closes when they are done.

- **The call.** Calling the `Client` method, or awaiting the `AsyncClient` method, checks and
  looks up its input, opens the connection, sends every symbol of the set in one subscription
  message, and returns the stream. Robinhood acknowledges no subscription, so the call doesn't
  wait for a reply: a refused subscription raises later, from the stream.
- **What it returns.** On `Client`, the stream is an iterator: `for` gives one model per update.
  The `AsyncClient` method is a coroutine, and awaiting it gives the asynchronous counterpart:
  `async for` gives the same models in the same order. This is how N-4's "awaiting it gives what
  the `Client` method returns" applies to such a call. Each item is one model of one update for
  one symbol (R-1). Where Robinhood sends several updates in one message, the stream gives them
  one at a time in the order they came, never as a list.
- **Return annotation (R-2).** The `Client` method's annotation is a stream class that is a
  `collections.abc.Iterator` of the model and has `close()`, `__enter__()` and `__exit__()`. The
  `AsyncClient` method's annotation is a stream class that is a `collections.abc.AsyncIterator`
  of the model and has `aclose()`, `__aenter__()` and `__aexit__()`. Both classes are public and
  exported (N-7). `Iterator[...]` or `Generator[...]` doesn't meet the rule, since neither is a
  stream the caller can stop with `with`.
- **Stopping and releasing the connection.** The caller stops a stream by calling `close()`
  (`Client`) or awaiting `aclose()` (`AsyncClient`), or by leaving the `with` or `async with`
  block that holds it. Stopping closes the connection; the loop over the stream then ends without
  an exception, no further model arrives, and stopping again does nothing. `close()` may be called
  from another thread while the loop waits, and `aclose()` from another task: the wait ends at
  once, with no model. A second stop from another thread or task returns at once, possibly before
  the first has released the connection. Cancelling the task that waits on an `AsyncClient`
  stream closes the connection, and the cancellation propagates. When the caller's code raises
  inside the block or leaves it, the connection is closed and the caller sees their own
  exception.
- **Failures (R-6).** The loop ends normally only after the caller stops the stream. Every other
  end raises from the loop: a refused message, a stream that Robinhood ends or whose connection is
  lost, a stream silent for longer than the method's documented bound. R-6's exception for a
  lookup of several symbols doesn't cover such a call: an unknown symbol raises, naming it, before
  the stream is opened.
- **Waiting.** On `Client`, the calling thread waits for each update. On `AsyncClient`, every wait
  (the lookup, the opening, each update and the close) is awaited, so other tasks run meanwhile
  and nothing blocks the event loop.
- **Names (N-3, R-3).** The parameters take the names other methods give the same thing:
  `input_symbols` for one or more tickers, as `get_quotes` takes them, or `symbol` for exactly
  one. R-3 doesn't apply to such a call, since its annotation is the stream, not a list. The shape
  still follows the method, not the count: one ticker gives a stream, as several do.

**Applies to:** every public method whose return annotation is a class that is a
`collections.abc.Iterator`, or a `collections.abc.AsyncIterable`. The asynchronous scope is the
wider one on purpose: an asynchronous iterable that isn't an `AsyncIterator` falls under the rule
and fails its return-annotation bullet. The synchronous scope stops at `Iterator`, since a `list`
is iterable too.

**Reason:** a list arrives whole, but updates keep arriving until the caller stops them, so the
caller iterates a stream that gives each one, typed, as it comes. An open connection holds a
socket and the session, so the caller needs a way to stop it that works from the loop, from
another thread or task while the loop waits, and on an error; `with` and `close()`, and
`async with` and `aclose()`, are the forms the standard library uses (`contextlib.closing`,
`contextlib.aclosing`). An `AsyncClient` method that is a coroutine keeps N-4: every
`AsyncClient` method is awaited. Raising for a symbol Robinhood's lookup doesn't know, before
opening the stream, keeps a typo from becoming a stream that never updates, which a caller
couldn't tell from a quiet market. It doesn't rule out a symbol the lookup knows and the stream
answers under another spelling: its events don't match the symbol sent, and that stream doesn't
update either.

**Mark:** Checked — constrains return annotation

## Decisions

### Public names (#60)

| 3.4.16 name | 4.0.0 | Rule | Reason |
|---|---|---|---|
| `withdrawl_funds_to_bank_account` | Renamed `withdraw_funds_to_bank_account`, with no alias | N-3 | The 3.4.16 name is misspelled. 4.0.0 renames without deprecated aliases; the support contract's deprecation rule applies from 4.0.0 on |
| `refresh_token` | Public method | N-7 | Renews the session's tokens: the call a scheduled job makes to keep a session alive |
| `order_trailing_stop` | Public method | N-7, A-4 | The trailing-stop order that takes `side`, as `order` does for the other stock orders |
| `get_crypto_id` | Public method | N-7 | Returns the ID that `get_crypto_quote_from_id` takes |
| `get_unified_transfers` | Public method | N-7 | A transfer read like `get_bank_transfers`, which 3.4.16 exports |
| `request_get` | Removed | N-7 | It takes a raw URL and returns raw payloads, so publishing it would freeze the request path under semantic versioning. Callers use it in 3.4.16 to see failed requests; in 4.0.0 every failed request raises an exception with Robinhood's status and body (R-6), so a caller no longer needs the helper to see a failure |
| `request_post` | Removed | N-7 | As `request_get`. A rejected order or transfer raises with the status and body (R-6) instead of needing the raw response |
| `request_delete` | Removed | N-7 | As `request_get` |
| `request_document` | Removed | N-7 | As `request_get`; it also returns an HTTP library's response type, which the public API never exposes. Downloading a document is the document methods' job |
| `update_session` | Removed | N-7 | It edits the headers of the one shared session. Each client holds its own session, and `http_client=` (A-3) gives callers their own headers, proxies and hooks |
| `filter_data` | Removed | N-7, R-4 | It implements `info=`, which 4.0.0 drops (#27 below) |
| the `jsonify_data` parameter | Removed, with the request helpers | N-7, R-5 | It switches a request helper's result to the raw response; failures raise instead (R-6) |
| `login_required` | Removed | N-7 | A decorator for module-level functions, which 4.0.0 doesn't have; client methods check their own login state |
| `round_price` | Removed | N-7 | 3.4.16's `order` rounded a caller's limit and stop prices; 4.0.0 refuses a caller's price off the increment Robinhood accepts (R-6) and rounds only the prices it computes. A public rounding helper would publish a rule the library doesn't apply |
| `generate_device_token` | Removed | N-7 | A step of the login flow. The device token is a credential, which callers don't handle |

Every other function the 3.4.16 reference documents outside the exports is removed, or private
where 4.0.0 keeps it (N-7).

### Order arguments (#59)

| #59 problem | Decision | Rule | Reason |
|---|---|---|---|
| Keyword-only options: the crypto order functions take `time_in_force` and `jsonify` by position | Every option of every order method is keyword-only, `time_in_force` included. No method takes `jsonify` | A-2, R-4, R-5 | See A-2 and R-4 |
| Leading arguments in different orders across `order`, `order_option_spread` and `order_buy_option_limit` | One order: what is traded, the amount, the order's choices, the prices; an option's contract keyword-only. The signatures below apply it | A-1 | Order methods that take the same kinds of argument take them in the same order, and a strike can't be passed where a price goes |
| `order_buy_trailing_stop` and `order_sell_trailing_stop` take no `account_number`, though `order_trailing_stop` does | Every stock and option order method takes keyword-only `account_number`, these two included. Crypto order methods take none | A-4 | A caller with several accounts places every kind of stock and option order in any of them. Crypto orders go to the one crypto account: the login's, or for the `crypto_api` methods, the API key's |
| Spread legs take the camelCase keys `expirationDate` and `optionType` | Spread legs take `expiration_date` and `option_type`. Their other keys stay: `strike`, `effect`, `action`, `ratio_quantity` | N-3 | The two keys break the snake_case every other name uses; renamed, they match the parameters of a single-leg option order. The other keys already follow it, so renaming them would cost callers an edit and fix nothing |

Beside #59, the single-leg option order methods that take a contract make `option_type` required,
taking `"call"` or `"put"`; the 3.4.16 limit and stop-limit functions defaulted it to `"both"`.
One order trades one option: with `"both"`, 3.4.16 sent `"both"` as the option lookup's `type` and
ordered the first option in the answer, so the caller didn't choose which one.

Stock and option orders default to `time_in_force="gfd"` rather than 3.4.16's `"gtc"` (its
fractional stock orders already used `"gfd"`), crypto orders keep `"gtc"`, and each order method
refuses the values it doesn't take (A-6).

Stock order methods take no `extended_hours`
([#46](https://github.com/Jartan-LLC/greenrobin-stocks/issues/46)). 3.4.16's `order` sent
`extended_hours` and `market_hours` as given, `market_hours` defaulting to `"regular_hours"`, and
Robinhood refuses an order whose two disagree ("Extended hours and market hours mismatch."), so
the 3.4.16 wrappers that took `extended_hours` but not `market_hours` couldn't place an
extended-hours order. Each 4.0.0 stock order method takes one `market_hours` argument,
`"regular_hours"`, `"extended_hours"` or `"all_day_hours"`, and the order sends `extended_hours`
true for either of the last two.

The leading-argument order applied to the three functions #59 names gives these `Client`
methods. `self` and annotations are left out. `time_in_force` defaults to `"gfd"` and
`option_type` has no default, as the `option_type` and good-for-day paragraphs above say; the
other defaults are shown as in 3.4.16, and a method's reference entry gives its 4.0.0 defaults.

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
    credit_or_debit,
    price,
    *,
    expiration_date,
    strike,
    option_type,
    account_number=None,
    time_in_force="gfd",
): ...
```

`order` keeps its 3.4.16 signature without `jsonify` and `extended_hours`, with `"gfd"` in place of
3.4.16's `"gtc"` default; `market_hours` picks the session. `order_option_spread` moves `symbol`
first, `direction` after `quantity`, and `spread` to keyword-only. `order_buy_option_limit` moves
`symbol` first and `quantity` into the leading arguments, and keeps the contract keyword-only.

### Single-field returns (#27)

| Question | Decision | Rule | Reason |
|---|---|---|---|
| Does 4.0.0 keep `info=`? | No. No method takes `info` | R-4, R-5 | See R-4 |
| What does a 3.4.16 caller of `info=` do instead? | Read the field from the returned model, or from each model of a returned list with a list comprehension. `.raw` holds the original payload, so `[quote.raw["ask_price"] for quote in rh.get_quotes(symbols)]` gives what 3.4.16 gave for `info="ask_price"` | R-1 | One expression replaces the argument, and the result keeps its type |
| What does `get_option_market_data(..., info=...)` return over several tickers? | The call takes no `info`. Over several tickers it returns a flat list of market-data models, one list for one ticker as for several; a caller reads the field from each model | R-1, R-3 | One rule fixes the shape for one item and for several, so the list-of-lists shape that #27 found broken goes away |
