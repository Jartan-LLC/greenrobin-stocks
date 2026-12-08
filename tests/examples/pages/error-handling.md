<!-- markdownlint-disable-next-line MD041 -->
greenrobin-stocks raises an exception when a call fails. Each entry below says when the
exception is raised, what it carries and what to do, and links its reference entry.

Every exception class the library defines derives from
[`GreenrobinStocksError`](project:#greenrobin_stocks.GreenrobinStocksError), so
`except GreenrobinStocksError` catches every library exception and none from your own code.
Every failed request, and every answer a call can't use as a whole, raises a kind of
[`RequestFailedError`](project:#greenrobin_stocks.RequestFailedError), so
`except RequestFailedError` catches every request failure. A record that lacks a field the
call needs raises
[`IncompleteResponseError`](project:#greenrobin_stocks.IncompleteResponseError), and a value
the library can't read
[`UnreadableFieldError`](project:#greenrobin_stocks.UnreadableFieldError); neither is a
`RequestFailedError`. A quote stream that ends without the caller stopping it raises a kind of
[`QuoteStreamError`](project:#greenrobin_stocks.QuoteStreamError), unless an update's field
can't be read. The built-in `TypeError` and `ValueError` the library raises for an argument it
can't accept derive from none of these.

A caller-built `http_client` runs its own event hooks and transport: an exception they raise
that isn't an httpx2 timeout, transport, redirect or decoding error reaches you as raised, such
as the `HTTPStatusError` of a hook that calls `raise_for_status()`, and
[httpx2](https://github.com/pydantic/httpx2)'s documentation describes it.

## The base exception

### GreenrobinStocksError

Derives from `Exception`. It is raised only through the classes below, never on its own.
Catch it to handle any failure the library raises on purpose, without catching errors from
your own code; it doesn't catch `TypeError` or `ValueError`
([`GreenrobinStocksError`](project:#greenrobin_stocks.GreenrobinStocksError)).

## Request failures

### RequestFailedError

Derives from `GreenrobinStocksError`. A request to Robinhood failed. Each failure raises one of
the kinds below; a cancel-all with a failed cancel, or with an open order it couldn't cancel,
raises `CancelAllError`, except that an official Crypto Trading API cancel answered 401 stops
`cancel_all_crypto_api_orders` with
[`CryptoApiKeysRefusedError`](#cryptoapikeysrefusederror) instead. It carries `method`, the
redacted `url`, `status` (the HTTP status, or `None` without an answer) and `body` (Robinhood's
answer, or `None` without one). The message names the kind, the method, the redacted URL, the
status when Robinhood answered and a short reason; it never holds the response body, a header
value or a query value, so it is safe to log.
[Never logged](project:logging.md#never-logged) gives the redaction rule. Read the answer from
`body`. When the POST of an order or a bank transfer fails after it was sent, other than by a 4xx
refusal, the exception carries a note saying the order may have been placed, or the transfer
made, and what to read before sending it again: it is in `__notes__` and printed with the
traceback, not in the message. Catch it to handle every request failure in one place
([`RequestFailedError`](project:#greenrobin_stocks.RequestFailedError)).

### RequestRefusedError

Derives from `RequestFailedError`. Robinhood answered with a status outside 200 to 299, such as
a rejected order or a wrong password at login; an unfollowed redirect raises it too. `status`
and `body` hold Robinhood's answer: for a rejection, its reason. An order refused with a 4xx
status and Robinhood's reason in `body` was not placed: read the reason, fix the request, and
send it again if you still want it. After a 5xx answer, such as 500, 502 or 504, an order or
other request that changes something may still have reached Robinhood: the library never sends
a POST, PATCH or DELETE again, and an order's or a transfer's error carries a note saying so.
Look it up before sending it again; for an order, among the
[open orders](project:#greenrobin_stocks.Client.get_all_open_stock_orders) and the
[order history](project:#greenrobin_stocks.Client.get_all_stock_orders), or their option and
crypto counterparts, since an order that filled in the meantime is no longer open. For an
official Crypto Trading API order, see [`CryptoApiOrderSentError`](#cryptoapiordersenterror)
instead
([`RequestRefusedError`](project:#greenrobin_stocks.RequestRefusedError)).

### RetryLaterError

Derives from `RequestRefusedError`. Robinhood answered 429 or 503 (too many requests, or
unavailable) and the client's retries can't wait it out: for a GET, the retries or the total
wait are used up, or a POST, PATCH or DELETE was answered so and is never sent again. `status` and
`body` hold the last answer, and
[`retry_after`](project:#greenrobin_stocks.RetryLaterError.retry_after) the seconds Robinhood
asked to wait, or `None`; the message ends with the wait. A session refresh answered so holds
that session's renewals off for the wait: meanwhile a call that needs a renewal, before its
request or after a 401, raises it without sending the refresh, with `status` and `body` `None`
and `retry_after` the time left; `refresh_token()` and `login()` still send the refresh. Wait
before calling again, at least `retry_after` when it is set; for a POST, check first that it
didn't take effect.
[Robinhood is rate-limiting requests](project:troubleshooting.md#robinhood-is-rate-limiting-requests)
says which requests are retried
([`RetryLaterError`](project:#greenrobin_stocks.RetryLaterError)).

### UnexpectedResponseError

Derives from `RequestFailedError`. Robinhood answered with a success status and a body the call
can't use: not JSON where JSON is expected, a page without a `results` list, a `next` link off
Robinhood's HTTPS hosts (for an official Crypto Trading API read, off `trading.robinhood.com`), a
`next` link or cursor that would ask again for a page already read, a `next` cursor that is empty or
not a string, or entries that don't match what was asked one to one, such as a batched answer whose
results don't match the values sent. `status` and `body` hold that answer; when the call finds the
wrong shape after the request returned, `status` is `None` and `body` holds the answer or the
records read from it. An answer whose content encoding can't be decoded raises it with no status or
body. It points to a change on Robinhood's side: report it with the method and URL from the message
([`UnexpectedResponseError`](project:#greenrobin_stocks.UnexpectedResponseError)).

From [`cancel_futures_order`](project:#greenrobin_stocks.Client.cancel_futures_order), an answer
that isn't an order means the cancel may have been accepted: read the order back with
[`get_all_futures_orders`](project:#greenrobin_stocks.Client.get_all_futures_orders) before
cancelling again, as [Limitations](project:limitations.md#not-yet-proven-against-robinhood) says. An
official-API cancel's answer that isn't JSON or `text/plain`, can't be read as an order, or is a
non-empty object with no order id or another order's id raises it too. For
`cancel_crypto_api_order`, or as the cause of `cancel_all_crypto_api_orders`'s `CancelAllError`
after a failed cancel, it means the cancel may have been accepted: read the order back with
[`get_crypto_api_order_info`](project:#greenrobin_stocks.Client.get_crypto_api_order_info) before
cancelling again. A `CancelAllError` raised with no failed cancel is for open orders it couldn't
read or name, which weren't cancelled and which its `uncancelled` counts; its cause is then an
`UnexpectedResponseError` for the open-order read, with no status or body. Cancel those orders in
the Robinhood app.

### RequestTimeoutError

Derives from `RequestFailedError`. The request timed out connecting, sending, or waiting for
the answer or a connection; the client's `timeout` bounds each wait. There is no answer, so
`status` and `body` are `None`; the message ends with the httpx2 timeout's class name. An order
or other request that changes something may still have reached Robinhood: the library never
sends a POST, PATCH or DELETE again. Look it up before sending it again; for an order, among
the [open orders](project:#greenrobin_stocks.Client.get_all_open_stock_orders) and the
[order history](project:#greenrobin_stocks.Client.get_all_stock_orders), or their option and
crypto counterparts, since an order that filled in the meantime is no longer open. For an
official Crypto Trading API order, see [`CryptoApiOrderSentError`](#cryptoapiordersenterror)
instead
([`RequestTimeoutError`](project:#greenrobin_stocks.RequestTimeoutError)).

### ConnectionFailedError

Derives from `RequestFailedError`. The request got no answer for another reason: a refused or
broken connection, a host name that doesn't resolve, a protocol error, or too many redirects.
`status` and `body` are `None`; the message ends with the httpx2 error's class name. As after a
timeout, a request that changes something may have reached Robinhood and is never sent again:
look it up before sending it again; for an order, among the
[open orders](project:#greenrobin_stocks.Client.get_all_open_stock_orders) and the
[order history](project:#greenrobin_stocks.Client.get_all_stock_orders), or their option and
crypto counterparts, since an order that filled in the meantime is no longer open. For an
official Crypto Trading API order, see [`CryptoApiOrderSentError`](#cryptoapiordersenterror)
instead
([`ConnectionFailedError`](project:#greenrobin_stocks.ConnectionFailedError)).

### CancelAllError

Derives from `RequestFailedError`. A cancel-all, such as `cancel_all_stock_orders`, cancelled
every open order it could, and at least one cancel failed or at least one open order couldn't be
cancelled: one with no id, an id it can't use, or a record it can't read. Each cancel was sent
whether or not an earlier one failed; one through the API the Robinhood app uses is sent again
only after a 401, and one through the official Crypto Trading API never. `cancelled_ids` lists the
orders whose cancel Robinhood accepted and `failed_ids` those whose cancel failed, both in the
order sent; `uncancelled` counts the open orders it couldn't cancel, `0` when it tried them all.
When a cancel failed, the first failed cancel's exception is its `__cause__`, and `method`,
`url`, `status` and `body` are that cancel's. When none failed, its `__cause__` is an
`UnexpectedResponseError` for the open-order read, `status` is `None`, and `body` is `None`
except from `cancel_all_stock_orders`, where it holds the records of the open orders not
cancelled. The message gives how many cancels failed and the first failure's kind, and how many
open orders weren't cancelled, never an order id. Cancel those orders in the Robinhood app. A
cancel that timed out, lost its connection or got a 5xx or an answer the call can't read after
it was sent may still have gone through: read the open orders to see what is left before
cancelling again
([`CancelAllError`](project:#greenrobin_stocks.CancelAllError)).

From `cancel_all_crypto_api_orders`, an open order it couldn't read can be found with
`get_all_crypto_api_orders`, which raises `UnreadableFieldError`, naming the model and the
field, for any order in the list it can't read. Narrow the list with its filters:
`state="open"`, then `state="partially_filled"`, the two open states the API publishes (that
filter isn't yet confirmed against Robinhood); an order in a state the API doesn't publish, or
in none, has no `state` filter. Split a list that still raises by `symbol`, `side` or a
`created_at_start` and `created_at_end` window: the narrowest list that raises brackets the
symbol, side and creation time of the order. Then cancel it in the Robinhood app, or with
`cancel_crypto_api_order` by the id its placement returned.

## Login and session

### LoginRequiredError

Derives from `GreenrobinStocksError`. A method that needs a logged-in client was called on one
that isn't logged in; nothing is sent. Call `login()` first
([`LoginRequiredError`](project:#greenrobin_stocks.LoginRequiredError)).

### FullLoginRequiredError

Derives from `GreenrobinStocksError`. The session can't be renewed, so only a full login will
do: Robinhood refused the refresh, its answer was lost, it held no new pair, the session has no
refresh or device token, or an earlier failure already marked the pair dead. The library doesn't
retry the refresh and never falls back to a password login. The fix is to log in again with
`login()`, which may need approval in the Robinhood app; until then each call that needs the
session raises it again without sending anything. The message is fixed text and holds no token
([Never logged](project:logging.md#never-logged)); when Robinhood's answer, or the lack of one,
is the reason, the request's exception is its `__cause__`.
[The session can no longer be renewed](project:troubleshooting.md#the-session-can-no-longer-be-renewed)
gives the steps, and [Renewal during use](project:authentication.md#renewal-during-use) when it
happens ([`FullLoginRequiredError`](project:#greenrobin_stocks.FullLoginRequiredError)).

### SessionUsernameMismatchError

Derives from `GreenrobinStocksError`. The session file holds a session that isn't the client's
username's; a full login records its username in the file it writes. Each account needs its own
session file, and so does a token login beside clients logged in with a username, so build the
other client with a different `session_name` or `session_path`. `session_file` names the file,
and so does the message, which names neither username. It is raised:

- by `login()` given a username, before it sends anything, when the file records another
  username, ignoring case and leading or trailing spaces, or records none, such as one a token
  login wrote;
- by `login()` given no username, which uses any session file, when the username typed at its
  prompt differs from one the file records, before that full login is posted;
- by a full login whose file, by the time it saves, records another username, saved by another
  account's login meanwhile;
- by a client whose session records a username when, renewing its session, it finds in the file
  a pair saved for another username or for none: it sends nothing, and the file and the client's
  session are left as they are.

A login that raises it leaves the client logged out and the file as it is
([`SessionUsernameMismatchError`](project:#greenrobin_stocks.SessionUsernameMismatchError)).

### VerificationTimeoutError

Derives from `GreenrobinStocksError`. Robinhood asked to verify a login and one step of the
verification ran out of time. `step` names that step, such as `"app approval"`, and so does the
message. The client stays logged out: log in again to start a new verification
([`VerificationTimeoutError`](project:#greenrobin_stocks.VerificationTimeoutError)).

## Lookups and other area errors

### UnreadableFieldError

Derives from `GreenrobinStocksError`, not `RequestFailedError`. A response holds a value the
library can't read, or a reply that should be one record isn't a JSON object; it is raised
before the call returns, so a model you receive has every field readable. A quote stream also
raises it while you iterate, for an update with such a field, and the stream ends, as
[`stream_quotes`](project:#greenrobin_stocks.Client.stream_quotes) says. The message names the
model, the path to the field and the kind of value expected, such as
`StockOrder.executions[1].price: expected a decimal number`, or `StockOrder: expected a JSON
object`. It leaves out the value, which may be account data, and chains no other exception, so
a logged traceback carries none either ([Never logged](project:logging.md#never-logged)).
Robinhood's data changed shape, so retrying won't help: report the message
([`UnreadableFieldError`](project:#greenrobin_stocks.UnreadableFieldError)).

### IncompleteResponseError

Derives from `GreenrobinStocksError`, not `RequestFailedError`: the request succeeded. A record
in Robinhood's answer, well formed otherwise, lacks a field or link the call needs (a name,
symbol, id or price); an answer of another shape raises `UnexpectedResponseError`. `field`
names what is missing and `subject` what was asked about, or `None`; the message never holds a
value from the answer. An order call that raises it sent no order. Robinhood's data changed
shape, so retrying won't help: report the message
([`IncompleteResponseError`](project:#greenrobin_stocks.IncompleteResponseError)).

### UnknownSymbolError

Derives from `GreenrobinStocksError`. Robinhood doesn't know the symbol a single-symbol lookup
asked for; an order call that raises it sent no order. `symbol` holds the symbol as sent,
trimmed and upper-cased. Check the symbol
([`UnknownSymbolError`](project:#greenrobin_stocks.UnknownSymbolError)).

### UnknownMarketError

Derives from `GreenrobinStocksError`. No market in Robinhood's markets list has the MIC asked
for; no hours request is sent. `market` holds the MIC as looked up, and the message points to
`get_markets` for the valid ones
([`UnknownMarketError`](project:#greenrobin_stocks.UnknownMarketError)).

### DefaultAccountError

Derives from `GreenrobinStocksError`. A call given no `account_number` found no single account
marked as the default in Robinhood's listing, so it acted on no account. `listed` and `marked`
give how many accounts were listed and marked; the message never says which. Pass
`account_number` to choose one
([`DefaultAccountError`](project:#greenrobin_stocks.DefaultAccountError)).

### NoTradableChainError

Derives from `GreenrobinStocksError`. The symbol has no tradable option chain, so no option of
it can be looked up; no chain or option request is sent. `symbol` holds the symbol as sent
([`NoTradableChainError`](project:#greenrobin_stocks.NoTradableChainError)).

### OptionNotFoundError

Derives from `GreenrobinStocksError`. No option matches the contract asked for, or Robinhood
has no option of the id asked. A lookup by contract sets `symbol`, `expiration_date`,
`strike_price` and `option_type`; a lookup by id sets `option_id`; the others are `None`. Check
the contract against the symbol's chain
([`OptionNotFoundError`](project:#greenrobin_stocks.OptionNotFoundError)).

### AmbiguousOptionError

Derives from `GreenrobinStocksError`. Several options, or several chains of one symbol, match
what was asked, and the lookup won't pick one, so no order is built on an option you didn't
name. `candidate_ids` lists the matches, beside the values asked for. Narrow the lookup
([`AmbiguousOptionError`](project:#greenrobin_stocks.AmbiguousOptionError)).

### InactiveOptionError

Derives from `GreenrobinStocksError`. Raised when an order or spread leg that names its option
by id would open a position on an option whose `state` isn't `"active"`; no order is sent.
`option_id` holds the id, lower-cased, and `state` the state Robinhood sent. An order by id that
closes a position on such an option is sent, for Robinhood to accept or refuse. Open the
position on an active option, such as one `find_tradable_options` returns
([`InactiveOptionError`](project:#greenrobin_stocks.InactiveOptionError)).

### NoCryptoAccountError

Derives from `GreenrobinStocksError` only. The login has no crypto account, so a crypto order
can't be placed; after the crypto account read, nothing else is sent. Open a crypto account in
Robinhood before trading crypto
([`NoCryptoAccountError`](project:#greenrobin_stocks.NoCryptoAccountError)).

### UnknownCryptoPairError

Derives from `GreenrobinStocksError`. No crypto currency pair has the asset symbol or the pair
id asked for, through the app's API or the official Crypto Trading API; an order call that
raises it sent no order. `symbol` holds the symbol as given, or `None` for a lookup by id, and
`crypto_id` the id, or `None` for a lookup by symbol. Check the symbol or id
([`UnknownCryptoPairError`](project:#greenrobin_stocks.UnknownCryptoPairError)).

### UnusableCryptoDataError

Derives from `GreenrobinStocksError` only. Robinhood's account, pair or quote data can't place
the crypto order asked for, such as a pair with no price increment or a quote with no price; it
is raised before the order is sent, and nothing is sent after it. `symbol`, `pair_id`, `field`
and `reason` say what can't be used; the message never holds a value Robinhood sent
([`UnusableCryptoDataError`](project:#greenrobin_stocks.UnusableCryptoDataError)).

### UnknownWatchlistError

Derives from `GreenrobinStocksError`. No watchlist of the login's has the name asked for; names
match a list's `display_name` exactly. `name` holds the name asked for. Nothing is sent after
the lists are read ([`UnknownWatchlistError`](project:#greenrobin_stocks.UnknownWatchlistError)).

### AmbiguousWatchlistError

Derives from `GreenrobinStocksError`. Several of the login's watchlists have the name asked
for, so none is picked and nothing is sent after the lists are read. `name` holds the name.
Rename one of them in Robinhood
([`AmbiguousWatchlistError`](project:#greenrobin_stocks.AmbiguousWatchlistError)).

### UnknownSymbolsError

Derives from `GreenrobinStocksError`. Robinhood doesn't know some of the symbols a watchlist
edit asked for, so the watchlist was not changed, not even for the symbols it knows. `symbols`
lists every unknown symbol. Remove them and edit again
([`UnknownSymbolsError`](project:#greenrobin_stocks.UnknownSymbolsError)).

### UnknownContractError

Derives from `GreenrobinStocksError`. No futures or event contract has the symbol or the id a
contract lookup or a single-contract quote read asked for: Robinhood answered 404, or with no
contract or quote for it. A read by symbol sets `symbol`, and a read by id sets
`contract_id`. `product` is `"futures"` or `"event contracts"`. A read of several quotes
reports such a contract as an `UnknownContract` instead. Check the symbol or id
([`UnknownContractError`](project:#greenrobin_stocks.UnknownContractError)).

### NoContractAccountError

Derives from `GreenrobinStocksError` only. `cancel_futures_order` found no futures account
for the login, so it can't cancel the order; after the futures account read, nothing else is
sent. `product` is `"futures"`. Use a login with a futures account, or open one in Robinhood
([`NoContractAccountError`](project:#greenrobin_stocks.NoContractAccountError)).

### UnknownQuoteSymbolsError

Derives from `UnknownSymbolError`, so a caller catching `UnknownSymbolError` catches it too.
Robinhood doesn't know one or more of the symbols a quote subscription asked for, so no stream
was opened and nothing was subscribed, not even the symbols it knows. `symbols` lists every
unknown symbol, trimmed and upper-cased, in the order asked, and `symbol` holds the first.
Remove them and subscribe again
([`UnknownQuoteSymbolsError`](project:#greenrobin_stocks.UnknownQuoteSymbolsError)).

### QuoteStreamError

Derives from `GreenrobinStocksError`. A quote stream ended without the caller stopping it and
raised one of the two kinds below; its connection is closed. Catch it to handle both in one
place, then subscribe again. An update whose field can't be read ends the stream with
`UnreadableFieldError` instead, which isn't one. While the stream is opening, only Robinhood's
end, a refused message or one the library can't read raises a `QuoteStreamEndedError`; a
connection lost or a handshake gone silent raises a `ConnectionFailedError` or
`RequestTimeoutError`, which `except RequestFailedError` catches
([`QuoteStreamError`](project:#greenrobin_stocks.QuoteStreamError)).

### QuoteStreamEndedError

Derives from `QuoteStreamError`. A quote stream ended without the caller stopping it, and its
connection is closed; while it was opening, only a `"robinhood"`, `"refused"`, `"unreadable"` or
`"oversized"` end raises it. `how` says how: `"robinhood"` (Robinhood
closed the connection or the channel), `"lost"` (the connection failed, the transport error
chained as `__cause__`), `"session"` (the session no longer authorizes the stream, as after a
refresh rotated it), `"refused"` (Robinhood refused a message), `"unreadable"` (Robinhood sent
a message the library can't read) or `"oversized"` (Robinhood sent a message over the 1 MiB the
library reads in one message). `code` holds the close code Robinhood sent, or `None`, and
`reason` its own text with the client's tokens masked; the message never holds that text. A
frame the WebSocket layer can't parse reads as Robinhood's close, with that layer's code, such
as 1002 or 1007, and its text as `reason`. The
library never reconnects: subscribe again
([`QuoteStreamEndedError`](project:#greenrobin_stocks.QuoteStreamEndedError)).

### QuoteStreamTimeoutError

Derives from `QuoteStreamError`, not from `QuoteStreamEndedError`, so it can be caught
apart. No message of any kind arrived on a quote stream for `seconds` (150), so the stream is
taken as dead and its connection is closed. A quiet market doesn't raise it: when observed,
Robinhood's stream sent a keepalive every few seconds, and the client asks it for a 60-second
keepalive timeout. Subscribe again
([`QuoteStreamTimeoutError`](project:#greenrobin_stocks.QuoteStreamTimeoutError)).

## Official Crypto Trading API

### CryptoApiKeysMissingError

Derives from `GreenrobinStocksError` only. The client holds no keys for Robinhood's official
Crypto Trading API: `save_crypto_api_keys` was called before any were given, so no file was
written, or a request to the official API was asked for, so nothing was sent. Give the client
its keys with
[`set_crypto_api_keys`](project:#greenrobin_stocks.Client.set_crypto_api_keys), or load them
with [`load_crypto_api_keys`](project:#greenrobin_stocks.Client.load_crypto_api_keys), first
([`CryptoApiKeysMissingError`](project:#greenrobin_stocks.CryptoApiKeysMissingError)).

### CryptoApiKeysRefusedError

Derives from `RequestRefusedError`, so `except RequestRefusedError` catches it too. Robinhood
answered an official Crypto Trading API request 401. A signed request has no session to renew,
so the library takes the 401 as Robinhood refusing the API key or the signature, which carries
a timestamp. `status` and `body` hold Robinhood's answer; neither the message nor an
attribute holds a key or the signature. Nothing is sent again. Check the keys you gave the
client and the machine's clock, then call again. Raised by a cancel in
`cancel_all_crypto_api_orders`, it stops the run: the orders cancelled before it stay
cancelled, the cancels left aren't sent, and a note on it counts the orders cancelled, failed
and not attempted. Read the open orders again to see what is left
([`CryptoApiKeysRefusedError`](project:#greenrobin_stocks.CryptoApiKeysRefusedError)).

### CryptoApiPairUnusableError

Derives from `GreenrobinStocksError` only. An official Crypto Trading API placement read the
trading pair, and the increment the order needs, `asset_increment` for a quantity or
`quote_increment` for a price, is absent, zero or negative, so no value can be checked against
it. Nothing else was sent. `symbol` and `field` name the pair and the increment; the order
can't be placed on that pair until Robinhood gives a usable increment
([`CryptoApiPairUnusableError`](project:#greenrobin_stocks.CryptoApiPairUnusableError)).

### CryptoApiOrderSentError

Derives from `GreenrobinStocksError` only. An official Crypto Trading API order's POST went out,
then the call failed, so Robinhood may have placed the order. A 401
(`CryptoApiOrderKeysRefusedError`) or a 4xx refusal (`CryptoApiOrderRefusedError`) is taken as
Robinhood refusing the order, which then wasn't placed, but no live run has checked this
([Limitations](project:limitations.md#not-yet-proven-against-robinhood) lists it), and an
intermediary's 4xx after the order reached Robinhood isn't ruled out. `client_order_id` holds the
client order id the POST carried; the message leaves it out, as
[Never logged](project:logging.md#never-logged) asks of a request exception's message. Every
exception raised after the POST is one of the kinds below: each is also the kind the library raises
for that failure, so `except RequestTimeoutError` still catches a timeout, and one
`except CryptoApiOrderSentError` catches them all. The order is never sent again. After any of them,
look for its `client_order_id` among the orders `get_all_crypto_api_orders()` returns before placing
it again. An interrupted placement raises none of these and carries no id: a cancelled task, a
timeout around an `AsyncClient` call or `KeyboardInterrupt` propagates as it is, after the POST may
have gone out. To know the id then, give the placement your own `client_order_id` and keep it, and
look for it the same way. Without one, read `get_all_crypto_api_orders(created_at_start=...)` from
an aware `datetime` noted before the placement, and look for an order with the same symbol, side
and amount
([`CryptoApiOrderSentError`](project:#greenrobin_stocks.CryptoApiOrderSentError)).

### CryptoApiOrderRefusedError

Derives from `RequestRefusedError` and `CryptoApiOrderSentError`. Robinhood answered the
order's POST with a 4xx other than 401 and 429, a 5xx other than 503, or a redirect, which the
library doesn't follow. `status` and `body` hold Robinhood's answer, as for any
`RequestRefusedError`: for a rejected order, its reason. The order is not sent again. A 4xx with
Robinhood's reason in `body` is taken as the order not placed; no live run has checked this
([Limitations](project:limitations.md#not-yet-proven-against-robinhood) lists it), and
an intermediary's 4xx after the order reached Robinhood isn't ruled out. After a 5xx or a
redirect it may have been placed. Either way, `client_order_id` holds the id the POST carried,
so look for it among the orders `get_all_crypto_api_orders()` returns before placing the order
again
([`CryptoApiOrderRefusedError`](project:#greenrobin_stocks.CryptoApiOrderRefusedError)).

### CryptoApiOrderRetryLaterError

Derives from `RetryLaterError` and `CryptoApiOrderSentError`. Robinhood answered the order's
POST 429 or 503. A POST is never sent again, so this is raised at once; `retry_after` holds the
wait Robinhood asked for. `client_order_id` holds the id the POST carried: look for it among
the orders `get_all_crypto_api_orders()` returns before placing the order again
([`CryptoApiOrderRetryLaterError`](project:#greenrobin_stocks.CryptoApiOrderRetryLaterError)).

### CryptoApiOrderKeysRefusedError

Derives from `CryptoApiKeysRefusedError` and `CryptoApiOrderSentError`. The order's POST was
answered 401, taken as Robinhood refusing the API key or the signature, as for
`CryptoApiKeysRefusedError`, and the order as not placed; no live run has checked this
([Limitations](project:limitations.md#not-yet-proven-against-robinhood) lists it), and an
intermediary's 401 after the order reached Robinhood isn't ruled out. Check the keys and the
machine's clock. `client_order_id` holds the id the POST carried: look for it among the orders
`get_all_crypto_api_orders()` returns before placing the order again
([`CryptoApiOrderKeysRefusedError`](project:#greenrobin_stocks.CryptoApiOrderKeysRefusedError)).

### CryptoApiOrderTimeoutError

Derives from `RequestTimeoutError` and `CryptoApiOrderSentError`. The order's POST got no
answer in time; the message names the httpx2 timeout's class. Robinhood may have received the
order. `client_order_id` holds the id the POST carried: look for it among the orders
`get_all_crypto_api_orders()` returns before placing the order again
([`CryptoApiOrderTimeoutError`](project:#greenrobin_stocks.CryptoApiOrderTimeoutError)).

### CryptoApiOrderConnectionFailedError

Derives from `ConnectionFailedError` and `CryptoApiOrderSentError`. The order's POST failed in
transport, such as a broken connection, after it may have reached Robinhood. `client_order_id`
holds the id the POST carried: look for it among the orders `get_all_crypto_api_orders()`
returns before placing the order again
([`CryptoApiOrderConnectionFailedError`](project:#greenrobin_stocks.CryptoApiOrderConnectionFailedError)).

### CryptoApiOrderUnexpectedResponseError

Derives from `UnexpectedResponseError` and `CryptoApiOrderSentError`. Robinhood answered the
order's POST with a success status and a body that isn't a readable order: not JSON, JSON that
can't be read as an order (no JSON object, or a field the model can't read, which the message
names without its value), or JSON with no order id, such as `{}`. The order may have been
placed, and the message says so. `status` and `body` hold that answer. `client_order_id` holds
the id the POST carried: look for it among the orders `get_all_crypto_api_orders()` returns
before placing the order again
([`CryptoApiOrderUnexpectedResponseError`](project:#greenrobin_stocks.CryptoApiOrderUnexpectedResponseError)).

## Values refused before sending

### TypeError

The built-in `TypeError`, which doesn't derive from `GreenrobinStocksError`. A public method
raises it for an argument of a type it doesn't take, such as a `float` or `bool` price or
quantity, where it accepts a `Decimal`, a `str` or an `int`; nothing is sent. The message names
the argument, the types it takes and, for a `float`, how to pass the number exactly. Each
method's `Raises:` section lists its cases, as
[`order_buy_limit`](project:#greenrobin_stocks.Client.order_buy_limit)'s does.

### ValueError

The built-in `ValueError`, which doesn't derive from `GreenrobinStocksError`. A public method
raises it for a value it refuses, such as an empty symbol, a number that isn't greater than
zero, or a price or quantity off the increment Robinhood accepts, which is never rounded;
nothing is sent. The message says what is wrong, so fix the value and call again. Each method's
`Raises:` section lists its cases, as
[`order_buy_limit`](project:#greenrobin_stocks.Client.order_buy_limit)'s does.

## Removed names

### RemovedNameError

Derives from `GreenrobinStocksError` and `ImportError`. A package-level name that 3.4.16
exported, such as `greenrobin_stocks.login`, was used; 4.0.0 has it on `Client` instead. The
message names the removed name and points to `Client` and the migration guide. Build a client
(`rh = greenrobin_stocks.Client()`) and call the method on it;
[Renamed and removed names](project:migrating.md#renamed-and-removed-names) lists each name's
replacement.
