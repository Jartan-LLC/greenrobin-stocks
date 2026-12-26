<!-- markdownlint-disable-next-line MD041 -->
This page lists each exception greenrobin-stocks raises: when it is raised and what to do.
The entry of each exception the library exports links its reference entry, which lists the
exception's attributes and message. Python's own exceptions that the library raises are under
[Values refused before sending](#values-refused-before-sending) and
[Built-in exceptions](#built-in-exceptions).
[Troubleshooting](project:troubleshooting.md) starts from a symptom instead.

Two rules hold for every method. An argument the library refuses raises before anything is sent; a
check that needs Robinhood's data, such as the account listing or a price off the instrument's tick,
raises after the reads it needs and before the request it guards. A read that fails on any of its
pages raises and returns nothing, never the pages it got.

## Which exception to catch

| Catch | To handle |
|---|---|
| [`GreenrobinStocksError`](#greenrobinstockserror) | Every exception the library defines, and none from your own code. |
| [`RequestFailedError`](#requestfailederror) | Every failed request, and every answer a call can't use as a whole. |
| [`QuoteStreamError`](#quotestreamerror) | A quote stream that ended without you stopping it. |
| [`CryptoApiOrderSentError`](#cryptoapiordersenterror) | Every failure once an official Crypto Trading API order's POST was sent or tried. |
| [`TypeError`, `ValueError`](#values-refused-before-sending) | An argument the library refuses. These are built-in and derive from none of the above. |
| [`OSError`](#oserror), with [`FileNotFoundError`](#filenotfounderror), [`PermissionError`](#permissionerror) and [`IsADirectoryError`](#isadirectoryerror) | A file or directory the library can't use: the session file, a key file, an export or a download. Built-in; `except OSError` catches all four. |
| [`EOFError`](#eoferror) | A login that asks on standard input when nothing is there, as in a scheduled job. Built-in. |
| [`RuntimeError`](#runtimeerror) | A client or a key file path that needs a home directory the library can't find. Built-in. |
| [`UnicodeEncodeError`](#unicodeencodeerror) | An order export whose data from Robinhood can't be written as UTF-8. Built-in; it derives from `ValueError`, so a `ValueError` handler catches it too. |
| [`AttributeError`](#attributeerror), [`StopIteration`](#stopiteration), [`StopAsyncIteration`](#stopasynciteration) | Not failures to handle: `Fundamentals.symbol` read on a model your code built, and the end of a closed quote stream. Built-in. |

Two exceptions about Robinhood's data are not a `RequestFailedError`:
[`IncompleteResponseError`](#incompleteresponseerror), for a record that lacks a field the call
needs, and [`UnreadableFieldError`](#unreadablefielderror), for a value the library can't read. A
quote stream update whose field can't be read ends the stream with `UnreadableFieldError`, not a
`QuoteStreamError`.

With your own `http_client`, an exception its event hooks or transport raise reaches you as
raised, unless it is an httpx2 timeout, transport, redirect or decoding error: for example, the
`HTTPStatusError` of a hook that calls `raise_for_status()`.
[httpx2](https://github.com/pydantic/httpx2)'s documentation describes it.

## When an order may have been placed

A request that changes something, such as an order or a bank transfer, may have reached
Robinhood even though the call raised. The library sends such a POST, PATCH or DELETE once; only
a 401 to a logged-in client sends it again, once, with the same body (the `ref_id` of an order or
a bank transfer included, yours or the library's) and the session's current tokens. A failure never sends it again. Once such a request
was sent, a call may have acted after:

- [`RequestTimeoutError`](#requesttimeouterror) or [`ConnectionFailedError`](#connectionfailederror)
  once the connection was made;
- [`RequestRefusedError`](#requestrefusederror) with a 3xx status, a redirect the library didn't
  follow; with a 5xx status, such as 500, 502 or 504; or with status 408 or 409;
- [`RetryLaterError`](#retrylatererror) with status 503;
- [`UnexpectedResponseError`](#unexpectedresponseerror) for an order's or a transfer's POST,
  except one from `transfer_funds_between_accounts` whose `url` ends `bff-mm/transfer/validation`,
  or ends `transfer/pre_create/` and carries no note: it was raised before `transfer/create/` was
  sent.

A refusal with any other 4xx status, a 429 included, carries no note. A failure before the
connection was made, such as a refused connection, means the request wasn't sent, and so does a
failure of another request, such as the session renewal before a resend.

Look the order up before placing it again, among the
[open orders](project:#greenrobin_stocks.Client.get_all_open_stock_orders) and the
[order history](project:#greenrobin_stocks.Client.get_all_stock_orders), or their option and crypto
counterparts, reading the stock or option ones with the `account_number` the order was placed with:
an order that filled in the meantime is no longer open. When an order's or a transfer's POST fails
in one of these ways, the exception says it may have acted. When the success reply's body can't be
read as the order or the transfer, the exception's message says so. Any other such failure, such as
a timeout, a 5xx or a body that isn't JSON, says so in a note in `__notes__`, printed with the
traceback.

Each stock, option and app crypto order method, and
[`deposit_funds_to_robinhood_account`](project:#greenrobin_stocks.Client.deposit_funds_to_robinhood_account)
and [`withdraw_funds_to_bank_account`](project:#greenrobin_stocks.Client.withdraw_funds_to_bank_account),
takes a keyword-only `ref_id`: a UUID in lower case with hyphens, as `str(uuid.uuid4())` writes it.
The POST carries yours, or a fresh one the library draws when you pass none. After one of the
failures above, the exception's `ref_id` holds the id sent, and its note or message ends with it.
An order's note reads "The order may have been placed, so read the open orders and the recent
order history before placing it again; its ref_id is {ref_id}." and a deposit's or withdrawal's
"The transfer may have been made: read the bank transfers before trying again; its ref_id is
{ref_id}.", with the id in place of `{ref_id}`. On every other `RequestFailedError`, `ref_id`
is `None`, and an exception that isn't a `RequestFailedError` has no `ref_id` attribute.

Look an order up by that id, in the account the order was sent to: a stock order with
[`find_stock_orders(ref_id=..., account_number=...)`](project:#greenrobin_stocks.Client.find_stock_orders),
an option order as the `OptionOrder` with that `ref_id` among
[`get_all_option_orders(account_number=...)`](project:#greenrobin_stocks.Client.get_all_option_orders),
and an app crypto order as the `CryptoOrder` with that `ref_id` among
[`get_all_crypto_orders()`](project:#greenrobin_stocks.Client.get_all_crypto_orders). Whether
Robinhood deduplicates a resent or reused `ref_id` is unknown, so don't rely on it: look the order
or transfer up by its `ref_id` before sending it again, even with the same `ref_id`.

For a bank deposit or withdrawal, find it in
[`get_bank_transfers()`](project:#greenrobin_stocks.Client.get_bank_transfers) before calling
again:

1. Keep the record whose `ref_id` is the exception's `ref_id`. If there is one, it is the transfer.
2. If none has it, keep the records whose `ach_relationship` is the call's, whose `direction` is the
   one the call sent (`"deposit"` or `"withdraw"`), and whose `amount` is the call's.
3. Of those, keep the ones whose `created_at` is no earlier than five minutes before the failed
   call began. The five minutes allow for a difference between your clock and Robinhood's.
4. The newest record left is the transfer. Call again only when no record is left.

For a transfer between your accounts made with
[`transfer_funds_between_accounts`](project:#greenrobin_stocks.Client.transfer_funds_between_accounts),
find it in [`get_unified_transfers()`](project:#greenrobin_stocks.Client.get_unified_transfers)
before calling again:

1. Keep the records whose `transfer_type` is `"internal"` and whose amount is the call's.
2. Of those, keep the ones whose `originating_account_id` is the `from_account_number` and whose
   `receiving_account_id` is the `to_account_number`, each as the account listing spells it
   (`Account.account_number`).
3. Of those, keep the ones whose `created_at` in `.raw` is no earlier than five minutes before the
   failed call began. The five minutes allow for a difference between your clock and Robinhood's.
4. The newest record left is the transfer. Call again only when no record is left.

An `UnexpectedResponseError` from this method whose `url` ends `transfer/pre_create/`, raised on
that request's answer (an action Robinhood asks for, an empty answer, or a JSON answer of another
shape), means the transfer's create request wasn't sent, and it carries no note. An answer to that
request that isn't JSON carries the note.

A refusal of either POST whose `body` names a verification workflow asks for an approval in the
Robinhood app. If you approve it there, find the transfer as above before calling again, since what
an approval does to the transfer that asked for it is unknown.

An order refused with any other 4xx status was not placed;
[`RequestRefusedError`](#requestrefusederror) says what to do.

A single cancel, from [`cancel_stock_order`](project:#greenrobin_stocks.Client.cancel_stock_order),
[`cancel_option_order`](project:#greenrobin_stocks.Client.cancel_option_order),
[`cancel_crypto_order`](project:#greenrobin_stocks.Client.cancel_crypto_order),
[`cancel_futures_order`](project:#greenrobin_stocks.Client.cancel_futures_order) or
[`cancel_crypto_api_order`](project:#greenrobin_stocks.Client.cancel_crypto_api_order), may have
been accepted after the same failures. Its exception then carries the note "The cancel may have been
accepted, so read the order back before cancelling it again.", and an `UnexpectedResponseError` for
a success reply it can't read ends its message with the same words, with no note. Read the order
back before cancelling it again. The cancels a cancel-all sends carry no note: its
[`CancelAllError`](#cancelallerror) counts each cancel that failed.

For an official Crypto Trading API order, see [`CryptoApiOrderSentError`](#cryptoapiordersenterror)
instead.

A POST sent with [`post_crypto_api_raw`](project:#greenrobin_stocks.Client.post_crypto_api_raw)
fails with the kinds above, never a `CryptoApiOrderSentError`, so `except CryptoApiOrderSentError`
doesn't catch it, and it carries no `client_order_id`. Unlike the refused order above, a 4xx
answer to it doesn't show that nothing was done: what such a 4xx means is unchecked live, as the
Limitations page says. So after any failure, a 4xx included, look for what the POST did before
sending it again, as the method's reference says for an order and for a cancel. Each failure
listed at the top of this section, and no other, carries the note "Robinhood may have acted on
this request: before sending it again, look for what it did, such as an order's client_order_id in
get_all_crypto_api_orders(), or a cancelled order's state through get_crypto_api_order_info();
whether those reads see an order placed through v2 is unchecked live, as the Limitations page
says, so look in the Robinhood app too."

## The base exception

### GreenrobinStocksError

[`GreenrobinStocksError`](project:#greenrobin_stocks.GreenrobinStocksError) derives from
`Exception` and is never raised on its own. Catch it to handle any failure the library raises on
purpose, without catching errors from your own code. It doesn't catch `TypeError` or
`ValueError`.

## Request failures

### RequestFailedError

[`RequestFailedError`](project:#greenrobin_stocks.RequestFailedError) derives from
`GreenrobinStocksError`. A request to Robinhood failed; each failure raises one of the kinds
below. Catch it to handle every request failure in one place.

It carries `method`, the redacted `url`, `status` and `body`; `status` and `body` are `None` when
Robinhood didn't answer. Its `ref_id` holds the `ref_id` an order's or a bank transfer's POST was
sent with, on an exception after which that order may have been placed or that transfer made, and
is `None` on every other
([When an order may have been placed](#when-an-order-may-have-been-placed)). Read Robinhood's answer from `body`. The message of a
`RequestRefusedError` quotes Robinhood's own reason when the body gives one, cut short and masked
as [`RequestFailedError`](project:#greenrobin_stocks.RequestFailedError) lists: a word of letters
alone or a number of five digits or fewer still shows. Beyond that, the message never holds the
response body, a header value or a query value, so it is safe to log
([Never logged](project:logging.md#never-logged)).

### RequestRefusedError

[`RequestRefusedError`](project:#greenrobin_stocks.RequestRefusedError) derives from
`RequestFailedError`. Robinhood answered with a status outside 200 to 299, such as a rejected
order or a wrong password at login; a redirect the library doesn't follow raises it too, as its
reference entry lists. `status` and `body` hold Robinhood's answer: for a rejection, its reason,
which the message quotes when the body gives it as a `detail` text, such as `Robinhood refused:
POST https://api.robinhood.com/orders/, status 400, saying 'Not enough buying power.'`.

[When an order may have been placed](#when-an-order-may-have-been-placed) says after which statuses
an order may have been placed. An order refused with any other status was not placed: read the
reason in `body`, fix the request, and send it again if you still want it.

### RetryLaterError

[`RetryLaterError`](project:#greenrobin_stocks.RetryLaterError) derives from
`RequestRefusedError`. Robinhood answered 429 or 503 (too many requests, or unavailable) and the
client's retries couldn't wait it out: a GET used up its retries or the total wait, or a POST,
PATCH or DELETE got that answer and is never sent again.
[`retry_after`](project:#greenrobin_stocks.RetryLaterError.retry_after) holds the seconds
Robinhood asked to wait, or `None`.

Wait before calling again, at least `retry_after` when it is set. After a 503 to a POST, first check
that it didn't take effect; a 429 to a POST was refused, like any 4xx but a 408 or 409.
[Robinhood is rate-limiting requests](project:troubleshooting.md#robinhood-is-rate-limiting-requests)
says which requests are retried.

A session refresh answered 429 or 503 holds that session's renewals off for the wait. Meanwhile
a call that needs a renewal raises `RetryLaterError` without sending the refresh, with `status`
and `body` `None` and `retry_after` the time left. `refresh_token()` and `login()` still send the
refresh.

### UnexpectedResponseError

[`UnexpectedResponseError`](project:#greenrobin_stocks.UnexpectedResponseError) derives from
`RequestFailedError`. Robinhood answered with a success status and a body the call can't use,
such as one that isn't JSON or a page without its `results` list; the reference entry lists more
cases. `status` and `body` hold that answer when there is one. It points to a change on
Robinhood's side: the message says so and where to report it, with the method and URL the
message gives.

A success reply with no body to an order's POST, the app's crypto orders included, or to a
deposit's or a withdrawal's POST raises it too, and the order may have been placed or the
transfer made: look for it as
[When an order may have been placed](#when-an-order-may-have-been-placed) says before trying
again.

From [`create_watchlist`](project:#greenrobin_stocks.Client.create_watchlist), it means the
POST's reply has no body, isn't a JSON object or has no `id`, and the list may have been created:
read the lists with
[`get_all_watchlists`](project:#greenrobin_stocks.Client.get_all_watchlists) before creating it
again.

From
[`transfer_funds_between_accounts`](project:#greenrobin_stocks.Client.transfer_funds_between_accounts),
the error's `url` says which of its requests the answer came from. With a page of the account
listing or of `transfer/accounts/`, only reads were sent, so no money moved. With
`bff-mm/transfer/validation`, Robinhood didn't accept the transfer, or its answer can't be used;
only reads were sent, so no money moved. With `transfer/pre_create/`, Robinhood asked for an action
the library can't take, or answered in a way it can't use, and the transfer's create request wasn't
sent; whether that first request leaves a record is unknown, so read `get_unified_transfers()` as
[When an order may have been placed](#when-an-order-may-have-been-placed) says before calling again.
With `transfer/create/`, the transfer may have been made: see the same section.

From a cancel's POST, it means the cancel may have been accepted. From one of the reads
`cancel_crypto_api_order` sends before its POST, it means nothing was cancelled. Read the order
back before cancelling again, with the order lookup of its kind:

- after `cancel_stock_order`, `cancel_option_order` or `cancel_crypto_order`, with
  [`get_stock_order_info`](project:#greenrobin_stocks.Client.get_stock_order_info),
  [`get_option_order_info`](project:#greenrobin_stocks.Client.get_option_order_info) or
  [`get_crypto_order_info`](project:#greenrobin_stocks.Client.get_crypto_order_info);
- after `cancel_crypto_api_order`, or as the cause of `cancel_all_crypto_api_orders`'s
  `CancelAllError`, with
  [`get_crypto_api_order_info`](project:#greenrobin_stocks.Client.get_crypto_api_order_info);
- after [`cancel_futures_order`](project:#greenrobin_stocks.Client.cancel_futures_order), with
  [`get_all_futures_orders`](project:#greenrobin_stocks.Client.get_all_futures_orders), since
  futures orders have no lookup by id
  ([Limitations](project:limitations.md#futures-and-event-contracts)).

### RequestTimeoutError

[`RequestTimeoutError`](project:#greenrobin_stocks.RequestTimeoutError) derives from
`RequestFailedError`. The request timed out connecting, sending, or waiting for the answer or a
connection; the client's `timeout` bounds each wait. `status` and `body` are `None`.

An order or other request that changes something may still have reached Robinhood: see
[When an order may have been placed](#when-an-order-may-have-been-placed).
[A request times out](project:troubleshooting.md#a-request-times-out) says how to allow a longer
wait.

### ConnectionFailedError

[`ConnectionFailedError`](project:#greenrobin_stocks.ConnectionFailedError) derives from
`RequestFailedError`. The request got no answer for another reason: a refused or broken
connection, a host name that doesn't resolve, a protocol error, or too many redirects. `status`
and `body` are `None`.

An order or other request that changes something may still have reached Robinhood: see
[When an order may have been placed](#when-an-order-may-have-been-placed).

A client you closed raises it too, for every later request and
[`stream_quotes`](project:#greenrobin_stocks.Client.stream_quotes) call, whether it uses its own
httpx2 client or the `http_client` you passed: its message says the client was closed, and the
request it refused wasn't sent. Build a new client to go on.

### CancelAllError

[`CancelAllError`](project:#greenrobin_stocks.CancelAllError) derives from
`RequestFailedError`. A cancel-all, such as `cancel_all_stock_orders`, cancelled every open order
it could, but at least one cancel failed, or at least one open order couldn't be cancelled
because its id or record can't be read. Each cancel was sent whether or not an earlier one
failed.

- `cancelled_ids` lists the orders whose cancel Robinhood accepted.
- `failed_ids` lists the orders whose cancel failed. The first failed cancel's exception is the
  `__cause__`, and `method`, `url`, `status` and `body` are that cancel's.
- `uncancelled` counts the open orders whose id or record it couldn't read, which weren't
  cancelled; `0` when it tried them all. Cancel those orders in the Robinhood app.
- When no cancel failed, `method` and `url` are the open-order read's, `status` is `None`, and
  `body` is the list of the records of the open orders it couldn't cancel, to find them by.

A cancel that timed out, lost its connection or got a 5xx or an answer the call can't read after
it was sent may still have gone through. Call the cancel-all again with the same
`account_number` to cancel the rest, or read `get_all_stock_orders` or `get_all_option_orders`,
whichever applies, with the same `account_number`, for the orders that still have a cancel URL
(`cancel` on a stock order, `cancel_url` on an option order); that read raises
`UnreadableFieldError` if any order in the history can't be read. Don't rely on
`get_all_open_stock_orders` or `get_all_open_option_orders` here: they reach back only about 365
days, while a cancel-all reads the whole order history. For a crypto cancel-all, the open orders
cover the whole history: read `get_all_open_crypto_orders` or `get_all_open_crypto_api_orders` to
see what is left. An order `cancel_all_crypto_api_orders` counted as cancelled may still read open
for a few seconds, so read again after a moment. For an order `cancel_all_crypto_api_orders`
couldn't read,
[A crypto cancel-all leaves an unreadable order](project:troubleshooting.md#a-crypto-cancel-all-leaves-an-unreadable-order)
shows how to find it.

## Login and session

### LoginRequiredError

[`LoginRequiredError`](project:#greenrobin_stocks.LoginRequiredError) derives from
`GreenrobinStocksError`. A method that needs a logged-in client was called on one that isn't
logged in; nothing was sent. Call `login()` first.

[`refresh_token`](project:#greenrobin_stocks.Client.refresh_token) raises it too when a
`logout()` on another thread or task ends the client's login during the call; the refresh may
already have been sent then. `FullLoginRequiredError` derives from it, so
`except LoginRequiredError` catches every failure whose remedy is to call `login()`.

### FullLoginRequiredError

[`FullLoginRequiredError`](project:#greenrobin_stocks.FullLoginRequiredError) derives from
`LoginRequiredError`, so a handler for that catches it too. The session can't be renewed, so
only a full login will do; the reference entry lists the reasons. The library doesn't retry the
refresh and never logs in with a password by itself.

Log in again with `login()`, which may need approval in the Robinhood app. Until then, each call
that needs the session raises it again without sending anything.
[The session can no longer be renewed](project:troubleshooting.md#the-session-can-no-longer-be-renewed)
gives the steps, and [Renewal during use](project:authentication.md#renewal-during-use) says when
a session is renewed.

### SessionUsernameMismatchError

[`SessionUsernameMismatchError`](project:#greenrobin_stocks.SessionUsernameMismatchError) derives
from `GreenrobinStocksError`. The session file holds a session that isn't the client's
username's: a full login records its username in the file it writes, and this file records
another username, or none. `login()` raises it, and so does a session renewal that finds another
username's pair in the file; [`login`](project:#greenrobin_stocks.Client.login) and
[`refresh_token`](project:#greenrobin_stocks.Client.refresh_token) say exactly when. The file is
left as it is, and a login that raises it leaves the client logged out. `session_file` names the
file.

Give each account its own session file. A token login that runs beside clients logged in with a
username needs its own file too: build its client with a different `session_name` or
`session_dir`.

### VerificationTimeoutError

[`VerificationTimeoutError`](project:#greenrobin_stocks.VerificationTimeoutError) derives from
`GreenrobinStocksError`. Robinhood asked to verify a login and one step of the verification ran
out of time; `step` names it: `"challenge read"`, `"app approval"`, `"verification code"`,
`"workflow completion"` or `"re-login"`. The client stays logged out: log in again to start a new
verification.

## Lookups and other area errors

### UnreadableFieldError

[`UnreadableFieldError`](project:#greenrobin_stocks.UnreadableFieldError) derives from
`GreenrobinStocksError`, not `RequestFailedError`. A response holds a value the library can't
read, or a reply that should be one record isn't a JSON object. It is raised before the call
returns, so a model you receive has every field readable. A quote stream raises it for such an
update, and the stream ends, as [`stream_quotes`](project:#greenrobin_stocks.Client.stream_quotes)
says.

The message names the model, the field and the kind of value expected, such as
`StockOrder.executions[1].price: expected a decimal number`, and leaves out the value, which may
be account data. `model` and `path` hold the two names the message gives, here `"StockOrder"` and
`"executions[1].price"`, so you can report or route by field without parsing the message; `path`
is `None` when the record itself isn't a JSON object. Robinhood's data changed shape, so retrying
won't help: report the message.

### IncompleteResponseError

[`IncompleteResponseError`](project:#greenrobin_stocks.IncompleteResponseError) derives from
`GreenrobinStocksError`, not `RequestFailedError`: the request succeeded. A record in Robinhood's
answer lacks a field or link the call needs, such as a name, symbol, id or price; `field` names
it. An order call that raises it sent no order. Robinhood's data changed shape, so retrying won't
help: report the message. A link that is present but doesn't parse or is off Robinhood's HTTPS
hosts, such as a market's `todays_hours`, raises `UnexpectedResponseError` instead, with nothing
sent to it.

### UnknownSymbolError

[`UnknownSymbolError`](project:#greenrobin_stocks.UnknownSymbolError) derives from
`GreenrobinStocksError`. Robinhood doesn't know the symbol a single-symbol lookup asked for; an
order call that raises it sent no order. `symbol` holds the symbol as sent, trimmed and
upper-cased. Check the symbol.

Two subclasses name several symbols Robinhood doesn't know:
[`UnknownQuoteSymbolsError`](#unknownquotesymbolserror), for a quote subscription, and
[`UnknownSymbolsError`](#unknownsymbolserror), for a watchlist addition.

### UnknownMarketError

[`UnknownMarketError`](project:#greenrobin_stocks.UnknownMarketError) derives from
`GreenrobinStocksError`. No market in Robinhood's markets list has the MIC asked for; no hours
request was sent. `get_markets` lists the valid ones.

### DefaultAccountError

[`DefaultAccountError`](project:#greenrobin_stocks.DefaultAccountError) derives from
`GreenrobinStocksError`. A call given no `account_number` found no default account in Robinhood's
listing, so it read or acted on no account. The only listed account is the default, marked or
not. When several accounts are listed and none or several are marked, pass `account_number` to
choose one; when the login lists no account, there is none to choose. A bank deposit or withdrawal
can only use the default account: until the listing has a single default account, it raises this
given `account_number` too, and adds a note saying so. Given `account_number`, the number is
checked against the listing first: one the listing doesn't hold, one matching two listed numbers
only when letter case is ignored, or one naming an IRA or an account whose type Robinhood didn't
send raises `ValueError` instead, as every number does when no account is listed.

### NoTradableChainError

[`NoTradableChainError`](project:#greenrobin_stocks.NoTradableChainError) derives from
`GreenrobinStocksError`. The symbol has no tradable option chain, so no option of it can be
looked up. No chain request was sent, and no account was read and no order sent; a spread may
already have read the options its legs name by `option_id`. `symbol` holds the symbol as sent.
The `find_options_by_*` methods don't raise it for one of their tickers: they put a
`NoTradableChain` entry in its place and return the other tickers' results.

### OptionNotFoundError

[`OptionNotFoundError`](project:#greenrobin_stocks.OptionNotFoundError) derives from
`GreenrobinStocksError`. No option matches the contract asked for, or Robinhood has no option of
the id asked. For a contract, `symbol`, `expiration_date` (a `datetime.date`), `strike_price` and
`option_type` hold what was asked; for an id, `option_id` holds it. The attributes not set are
`None`. Check the contract against the symbol's chain.

### AmbiguousOptionError

[`AmbiguousOptionError`](project:#greenrobin_stocks.AmbiguousOptionError) derives from
`GreenrobinStocksError`. Several options, or several chains of one symbol, match what was asked,
and the lookup won't pick one, so no order is built on an option you didn't name.
`candidate_ids` lists the matches, and `candidate_symbols` each match's chain symbol in the same
order, `None` where it has none, which tells an index's chains apart. `expiration_date`, when a
contract was asked, is a `datetime.date`. Narrow the lookup.

### InactiveOptionError

[`InactiveOptionError`](project:#greenrobin_stocks.InactiveOptionError) derives from
`GreenrobinStocksError`. An order or spread leg that names its option by id would open a position
on an option whose `state` isn't `"active"`; no order is sent. `option_id` holds the id,
lower-cased, and `state` the state Robinhood sent. An order by id that closes a position on such
an option is sent, for Robinhood to accept or refuse. Open the position on an active option, such
as one `find_tradable_options` returns.

### NoCryptoAccountError

[`NoCryptoAccountError`](project:#greenrobin_stocks.NoCryptoAccountError) derives from
`GreenrobinStocksError`. The login has no crypto account, so a crypto order can't be placed;
nothing is sent after the crypto account read. Open a crypto account in Robinhood before trading
crypto.

### UnknownCryptoPairError

[`UnknownCryptoPairError`](project:#greenrobin_stocks.UnknownCryptoPairError) derives from
`GreenrobinStocksError`. No crypto currency pair has the asset code, the pair symbol (such as
`DOGE-USD`) or the pair id asked for, through the app's API or the official Crypto Trading API; an
order call that raises it sent no order. Check the symbol or id.

### UnusableCryptoDataError

[`UnusableCryptoDataError`](project:#greenrobin_stocks.UnusableCryptoDataError) derives from
`GreenrobinStocksError`. Robinhood's account, pair or quote data can't place the crypto order
asked for, such as a pair with no price increment or a quote with no price. Both crypto APIs
raise it: the app's crypto orders, and the official Crypto Trading API's `order_crypto_api_*`
methods when the trading pair's `asset_increment` (for a quantity) or `quote_increment` (for a
price) is absent, zero or negative. The order was not sent. `symbol` is the symbol as you gave
it; `field` and `reason` say what can't be used, as values from a fixed list the class
documents; `crypto_id` is the app pair's id once that pair is read, and `None` before then and
from the official API, whose pairs carry no id.

### UnknownWatchlistError

[`UnknownWatchlistError`](project:#greenrobin_stocks.UnknownWatchlistError) derives from
`GreenrobinStocksError`. No watchlist of the login's has the name asked for; names match a list's
`display_name` exactly. Nothing is sent after the lists are read.

### AmbiguousWatchlistError

[`AmbiguousWatchlistError`](project:#greenrobin_stocks.AmbiguousWatchlistError) derives from
`GreenrobinStocksError`. Several of the login's watchlists have the name asked for, so none is
picked, and nothing is sent after the lists are read. Rename one of them in Robinhood.

### WatchlistKindError

[`WatchlistKindError`](project:#greenrobin_stocks.WatchlistKindError) derives from
`GreenrobinStocksError`. The watchlist named isn't of the kind the method takes:
`get_watchlist_by_name` was given an options watchlist, or `get_option_watchlist_by_name` a list of
another kind. Nothing is sent after the lists are read; read the list with the other method.
`post_symbols_to_watchlist` and `delete_symbols_from_watchlist` raise it for an options watchlist,
and nothing is posted: the library doesn't add or remove items on one.

### UnknownSymbolsError

[`UnknownSymbolsError`](project:#greenrobin_stocks.UnknownSymbolsError) derives from
`UnknownSymbolError`, so `except UnknownSymbolError` catches it too. Robinhood doesn't know some
of the symbols `post_symbols_to_watchlist` asked to add, so the watchlist was not changed, not
even for the symbols it knows. `symbols` lists every unknown symbol, and `symbol` holds the first
of them. Remove them and add again.

### SymbolsNotInWatchlistError

[`SymbolsNotInWatchlistError`](project:#greenrobin_stocks.SymbolsNotInWatchlistError) derives
from `GreenrobinStocksError`, not `UnknownSymbolError`: Robinhood may know the symbols. The
watchlist holds no item under some of the symbols `delete_symbols_from_watchlist` asked to remove,
so the watchlist was not changed, not even for the symbols it holds. `name` holds the list's name
and `symbols` every symbol it doesn't hold. Leave them out and call again.

### UnknownContractError

[`UnknownContractError`](project:#greenrobin_stocks.UnknownContractError) derives from
`GreenrobinStocksError`. A futures or event-contract read found no contract, or no quote, for the
symbol or id it asked for; `product` names which product. The attributes tell the cases apart:

- No contract has the symbol or id a contract lookup or a single-contract quote read asked for:
  `symbol` holds the symbol, trimmed and upper-cased, or `contract_id` the id, trimmed and
  lower-cased, and the other is `None`. Check the symbol or id.
- `get_futures_quote` found the contract for the symbol, but the contract has no quote: `symbol`
  holds the symbol asked and `contract_id` the id of the contract found. `contract_id` set beside
  `symbol` means the contract exists.
- `get_futures_quote_by_id` or `get_event_contract_quote_by_id` found no quote for the id:
  `contract_id` holds the id, and the error has no `__cause__`. Robinhood's answer doesn't tell an
  id no contract has from a contract with no quote, so the message says only that no quote was
  found. When Robinhood answers 404 instead, the message says no contract has the id.

A 404 is chained as the `__cause__`, a `RequestRefusedError` holding Robinhood's status and body.
A read of several quotes reports a contract it found no quote for as an `UnknownContract`
instead, which may also stand for an id no contract has.

### NoContractAccountError

[`NoContractAccountError`](project:#greenrobin_stocks.NoContractAccountError) derives from
`GreenrobinStocksError`. `cancel_futures_order` found no futures account for the login, so it
can't cancel the order; nothing is sent after the futures account read. Use a login with a
futures account, or open one in Robinhood.

### MultipleProductAccountsError

[`MultipleProductAccountsError`](project:#greenrobin_stocks.MultipleProductAccountsError) derives
from `GreenrobinStocksError`. Robinhood lists several crypto, futures or event-contract accounts for
the login, and that product's methods act on the login's one account of it: a crypto, futures or
event-contract method, other than a Crypto Trading API method, raises it after the product's
account read, and sends nothing else. `product` names the product and `listed` counts its
accounts. No argument chooses among them: use a login with one account of the product.

### UnknownQuoteSymbolsError

[`UnknownQuoteSymbolsError`](project:#greenrobin_stocks.UnknownQuoteSymbolsError) derives from
`UnknownSymbolError`, so `except UnknownSymbolError` catches it too. Robinhood doesn't know one
or more of the symbols a quote subscription asked for, so no stream was opened and nothing was
subscribed, not even the symbols it knows. `symbols` lists every unknown symbol. Remove them and
subscribe again.

### QuoteStreamError

[`QuoteStreamError`](project:#greenrobin_stocks.QuoteStreamError) derives from
`GreenrobinStocksError`. A quote stream ended without the caller stopping it, with one of the two
kinds below, and its connection is closed. Catch it to handle both, then subscribe again: the
library never reconnects.

While the stream is opening, a lost connection or a handshake gone silent raises
`ConnectionFailedError` or `RequestTimeoutError` instead, which `except RequestFailedError`
catches. An update whose field can't be read ends the stream with `UnreadableFieldError`, which
isn't a `QuoteStreamError`.

### QuoteStreamEndedError

[`QuoteStreamEndedError`](project:#greenrobin_stocks.QuoteStreamEndedError) derives from
`QuoteStreamError`. A quote stream ended without the caller stopping it, and its connection is
closed. `how` says how:

| `how` | The stream ended because |
|---|---|
| `"robinhood"` | Robinhood closed the connection or the channel. A frame the WebSocket layer can't parse reads as this too, with that layer's code, such as 1002 or 1007. |
| `"lost"` | The connection failed; the transport error is the `__cause__`. |
| `"session"` | The session no longer authorizes the stream, as after a refresh rotated it. |
| `"refused"` | Robinhood refused a message. |
| `"unreadable"` | Robinhood sent a message the library can't read. |
| `"oversized"` | Robinhood sent a message over the 1 MiB the library reads in one message. |

`code` holds the close code Robinhood sent, or `None`, and `reason` Robinhood's own text with the
client's tokens masked; the message never holds that text. An `"unreadable"` or `"oversized"` end
may point to a change on Robinhood's side, so report it at the address the message gives; after
any other end, subscribe again.

### QuoteStreamTimeoutError

[`QuoteStreamTimeoutError`](project:#greenrobin_stocks.QuoteStreamTimeoutError) derives from
`QuoteStreamError`, not from `QuoteStreamEndedError`, so it can be caught apart. No message of
any kind arrived on a quote stream for `seconds` (150), so the stream is taken as dead and its
connection is closed. A quiet market doesn't raise it: when observed, Robinhood's stream sent a
keepalive every few seconds, and the client asks it for a 60-second keepalive timeout. Subscribe
again.

## Official Crypto Trading API

### CryptoApiKeysMissingError

[`CryptoApiKeysMissingError`](project:#greenrobin_stocks.CryptoApiKeysMissingError) derives from
`GreenrobinStocksError`. The client holds no keys for Robinhood's official Crypto Trading API, so
`save_crypto_api_keys` wrote no file, a request to the official API sent nothing, or
[`sign_crypto_api_request`](project:#greenrobin_stocks.Client.sign_crypto_api_request), which
sends nothing, signed nothing. Give the client its keys with
[`set_crypto_api_keys`](project:#greenrobin_stocks.Client.set_crypto_api_keys), or load them with
[`load_crypto_api_keys`](project:#greenrobin_stocks.Client.load_crypto_api_keys), first.

### CryptoApiKeysRefusedError

[`CryptoApiKeysRefusedError`](project:#greenrobin_stocks.CryptoApiKeysRefusedError) derives from
`RequestRefusedError`, so `except RequestRefusedError` catches it too. Robinhood answered an
official Crypto Trading API request 401, which the library takes as Robinhood refusing the API
key or the signature, which carries a timestamp. Nothing is sent again. Check the keys you gave
the client and the machine's clock, then call again.

Raised by a cancel in `cancel_all_crypto_api_orders`, it stops the run: the orders cancelled
before it stay cancelled, the cancels left aren't sent, and a note on it counts the orders
cancelled, failed and not attempted. An order counted as cancelled before the stop may still read
open for a few seconds: read the open orders again after a moment.

### CryptoApiOrderSentError

[`CryptoApiOrderSentError`](project:#greenrobin_stocks.CryptoApiOrderSentError) derives from
`GreenrobinStocksError`. An official Crypto Trading API order's POST was sent or tried, then
the call failed, so Robinhood may have placed the order; only a connection that failed before
the POST went out (refused, or a connect or pool timeout) rules that out. The order is never
sent again. Each exception
raised after the POST is one of the kinds below, and also the kind the library raises for that
failure: `except RequestTimeoutError` still catches a timeout, and one
`except CryptoApiOrderSentError` catches them all.

After the failures [When an order may have been placed](#when-an-order-may-have-been-placed)
lists for an app order, the exception carries the note "The order may have been placed, so look
for its client_order_id in get_all_crypto_api_orders() before placing it again; its
client_order_id is {client_order_id}.", with the id sent in place of `{client_order_id}`. A
success answer whose body isn't JSON, or is nested too deeply to decode, carries the note too.
When Robinhood's success answer can't be read as the order in any other way, such as an answer
with no body or `{}`, the message ends with the same words instead.

A POST sent with `post_crypto_api_raw` raises none of these:
[When an order may have been placed](#when-an-order-may-have-been-placed) says what it raises.

Before placing the order again, look for its `client_order_id` among the orders
`get_all_crypto_api_orders(symbol=...)` returns for its pair. Do this after a 401 or another 4xx
refusal too: the library takes those as the order not placed, but a live run has seen only one
such answer, a 400 `validation_error` to an order reusing a `client_order_id` on 2026-12-08, and
has checked neither a 401 nor that every other 4xx means the order wasn't placed
([Limitations](project:limitations.md#the-official-crypto-trading-api) lists both). An
intermediary's 4xx after the order reached Robinhood isn't ruled out either. A 408 or 409 isn't
taken that way: like a 5xx, it may answer an order Robinhood took.

An interrupted placement raises none of these and carries no id: a cancelled task, a timeout
around an `AsyncClient` call or `KeyboardInterrupt` propagates as it is, after the POST may have
gone out. To find the order then:

- give the placement your own `client_order_id`, a UUID as `str(uuid.uuid4())` writes it, keep
  it, and look for it the same way;
- without one, note an aware `datetime` before the placement, read
  `get_all_crypto_api_orders(symbol=..., created_at_start=...)` from it, and look for an order
  with the same symbol, side and amount; that list includes the orders placed in the Robinhood
  app or through the library's other crypto order methods.

### CryptoApiOrderRefusedError

[`CryptoApiOrderRefusedError`](project:#greenrobin_stocks.CryptoApiOrderRefusedError) derives
from `RequestRefusedError` and `CryptoApiOrderSentError`. Robinhood answered the order's POST with a
4xx other than 401 and 429, a 5xx other than 503, or a redirect, which the library doesn't follow.
`status` and `body` hold Robinhood's answer: for a rejected order, its reason. A 4xx other than a
408 or 409, with Robinhood's reason in `body`, is taken as the order not placed; after a 408, a 409,
a 5xx or a redirect it may have been placed. Either way, look for `client_order_id` before placing
the order again.

### CryptoApiOrderRetryLaterError

[`CryptoApiOrderRetryLaterError`](project:#greenrobin_stocks.CryptoApiOrderRetryLaterError)
derives from `RetryLaterError` and `CryptoApiOrderSentError`. Robinhood answered the order's POST
429 or 503, so this is raised at once; `retry_after` holds the wait Robinhood asked for. Look for
`client_order_id` before placing the order again.

### CryptoApiOrderKeysRefusedError

[`CryptoApiOrderKeysRefusedError`](project:#greenrobin_stocks.CryptoApiOrderKeysRefusedError)
derives from `CryptoApiKeysRefusedError` and `CryptoApiOrderSentError`. The order's POST was
answered 401, taken as Robinhood refusing the API key or the signature, and the order as not
placed. Check the keys and the machine's clock, and look for `client_order_id` before placing the
order again.

### CryptoApiOrderTimeoutError

[`CryptoApiOrderTimeoutError`](project:#greenrobin_stocks.CryptoApiOrderTimeoutError) derives
from `RequestTimeoutError` and `CryptoApiOrderSentError`. The order's POST got no answer in time,
and Robinhood may have received the order. Look for `client_order_id` before placing the order
again.

### CryptoApiOrderConnectionFailedError

[`CryptoApiOrderConnectionFailedError`](project:#greenrobin_stocks.CryptoApiOrderConnectionFailedError)
derives from `ConnectionFailedError` and `CryptoApiOrderSentError`. The order's POST failed in
transport, such as a broken connection, after it may have reached Robinhood. Look for
`client_order_id` before placing the order again.

### CryptoApiOrderUnexpectedResponseError

[`CryptoApiOrderUnexpectedResponseError`](project:#greenrobin_stocks.CryptoApiOrderUnexpectedResponseError)
derives from `UnexpectedResponseError` and `CryptoApiOrderSentError`. Robinhood answered the
order's POST with a success status and a body that isn't a readable order, such as `{}`, or holds
a value other than the one sent, so the order may have been placed. `status` and `body` hold that
answer. Look for `client_order_id` before placing the order again.

## Values refused before sending

### TypeError

The built-in `TypeError`, which doesn't derive from `GreenrobinStocksError`. A public method
raises it for an argument of a type it doesn't take, such as a `float` or `bool` price or
quantity where it accepts a `Decimal`, a `str` or an `int`; nothing is sent. The message names the
argument, the types it takes and, for a `float`, how to pass the number exactly. Each method's
`Raises:` section lists its cases, as
[`order_buy_limit`](project:#greenrobin_stocks.Client.order_buy_limit)'s does.

### ValueError

The built-in `ValueError`, which doesn't derive from `GreenrobinStocksError`. A public method raises
it for a value it refuses, such as an empty symbol, a number that isn't greater than zero, or a
price or quantity off the increment Robinhood accepts, which is never rounded. It raises before
anything is sent, except for a check that needs Robinhood's data, such as the account listing or an
option's tick, which raises before the request it guards. Fix the value the message names and call
again. Each method's `Raises:` section lists its cases, as
[`order_buy_limit`](project:#greenrobin_stocks.Client.order_buy_limit)'s does.

An order export's [`UnicodeEncodeError`](#unicodeencodeerror) is a `ValueError` too, but it is
about a value Robinhood sent, not one you passed.

## Built-in exceptions

These are Python's own exceptions, so `except GreenrobinStocksError` doesn't catch them.
`TypeError` and `ValueError` are under
[Values refused before sending](#values-refused-before-sending).

### OSError

The built-in `OSError`, which doesn't derive from `GreenrobinStocksError`. The library raises it
for a file or directory it can't use:

- With `store_session` on, a session file, lock file or directory that can't be read, created or
  locked, such as a `session_dir` that names a file. [`login`](project:#greenrobin_stocks.Client.login),
  [`refresh_token`](project:#greenrobin_stocks.Client.refresh_token) and any call whose session is
  due for renewal raise it before Robinhood issues or rotates any token;
  [When the file can't be used](project:authentication.md#when-the-file-cant-be-used) says what
  each leaves behind.
- A key file that [`save_crypto_api_keys`](project:#greenrobin_stocks.Client.save_crypto_api_keys)
  can't write or [`load_crypto_api_keys`](project:#greenrobin_stocks.Client.load_crypto_api_keys)
  can't read.
- An order export, such as
  [`export_completed_stock_orders`](project:#greenrobin_stocks.Client.export_completed_stock_orders),
  whose path names a directory, a FIFO or another file that isn't a regular file, or a file you
  can't write, raised before any request; or whose file couldn't be written.
- A download, by [`download_document`](project:#greenrobin_stocks.Client.download_document) or
  [`download_all_documents`](project:#greenrobin_stocks.Client.download_all_documents), whose
  directory or file couldn't be written, or whose path names a directory, a FIFO or another file
  that isn't a regular file, which is left as it was.

Fix the path or the permission the error names and call again. `FileNotFoundError`,
`PermissionError` and `IsADirectoryError` derive from it, so `except OSError` catches them too.

### FileNotFoundError

The built-in `FileNotFoundError`, which derives from `OSError`, so `except OSError` catches it.
`load_crypto_api_keys` raises it when no file is at the path. An order export raises it when
`dir_path`, or a folder named in `file_name`, doesn't exist or isn't a directory; nothing is
created. Create the folder, or give the key file's path, and call again.

### PermissionError

The built-in `PermissionError`, which derives from `OSError`, so `except OSError` catches it. It
is raised for a file or directory you can't read or write: an order export's file, checked before
any request; a download's directory or file; the session file, its lock file or their directory;
a key file. Give yourself access to the path, or use another one, and call again.

### IsADirectoryError

The built-in `IsADirectoryError`, which derives from `OSError`, so `except OSError` catches it.
An order export or a download whose file's path names a directory raises it; the directory is
left as it was, and an export raises it before any request. Choose a file name that no directory
has.

### EOFError

The built-in `EOFError`, which doesn't derive from `GreenrobinStocksError`.
[`login`](project:#greenrobin_stocks.Client.login) raises it when standard input ends while it
asks for the username, the password or a code, as it does at once in a job with nothing on
standard input; the client stays logged out. Log in once yourself, then let the job log in from
the stored session, as
[Refreshing from a scheduled job](project:authentication.md#refreshing-from-a-scheduled-job)
shows.

### RuntimeError

The built-in `RuntimeError`, which doesn't derive from `GreenrobinStocksError`. Building a
[`Client`](project:#greenrobin_stocks.Client) or an
[`AsyncClient`](project:#greenrobin_stocks.AsyncClient) raises it when `session_dir` is left at its
default, `~/.tokens`, and there is no home directory, or when `session_dir` starts with a `~` or
`~user` that can't be expanded; nothing is written. `save_crypto_api_keys` and
`load_crypto_api_keys` raise it for a `path` that starts with such a `~` or `~user`, before
reading or writing. Pass an absolute `session_dir` or `path` and try again.

### UnicodeEncodeError

The built-in `UnicodeEncodeError`, which derives from `ValueError`, so `except ValueError`
catches it. An order export raises it when a value Robinhood sent, such as a lone surrogate,
can't be written as UTF-8; no file is written, and one already at the path is left untouched.
The value is Robinhood's, not an argument you passed.

### AttributeError

The built-in `AttributeError`, which doesn't derive from `GreenrobinStocksError`. Reading
[`Fundamentals.symbol`](project:#greenrobin_stocks.Fundamentals.symbol) raises it on a
`Fundamentals` your code built: a client method sets the symbol on each model it returns. Read
the symbol only from a model a client method returned.

### StopIteration

The built-in `StopIteration`, which doesn't derive from `GreenrobinStocksError`. `next()` on a
[`QuoteStream`](project:#greenrobin_stocks.QuoteStream) that is closed raises it, which is how a
`for` loop over the stream ends. It is not a failure: a stream that ends without you stopping it
raises [`QuoteStreamEndedError`](#quotestreamendederror) instead.

### StopAsyncIteration

The built-in `StopAsyncIteration`, which doesn't derive from `GreenrobinStocksError`. It is
`StopIteration`'s counterpart for an
[`AsyncQuoteStream`](project:#greenrobin_stocks.AsyncQuoteStream): `anext()` on a closed one
raises it, which is how an `async for` loop over the stream ends.

## Removed names

### RemovedNameError

[`RemovedNameError`](project:#greenrobin_stocks.RemovedNameError) derives from
`GreenrobinStocksError` and `ImportError`, so `except greenrobin_stocks.RemovedNameError` and
`except ImportError` both catch it. A package-level name that 3.4.16 exported, such as
`greenrobin_stocks.login`, was used; 4.0.0 has it on `Client` instead. Build a client
(`rh = greenrobin_stocks.Client()`) and call the method on it;
[Renamed and removed names](project:migrating.md#renamed-and-removed-names) lists each name's
replacement.
