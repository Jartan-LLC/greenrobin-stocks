# Logging

greenrobin-stocks logs through Python's standard [`logging`](https://docs.python.org/3/library/logging.html)
module. This page says how to see its records, what they hold and what they never hold. Its
last two sections are for contributors.

## Configuring logging

The library adds no handler to any logger, a `NullHandler` included, sets no logger's level and
configures no root logger: logging is the application's to set up. With nothing configured,
Python's last-resort handler writes WARNING and above to stderr, so a prompt to approve a login
still reaches a script that set nothing up.

To see the library's DEBUG records, add a handler and turn the level down:

```python
import logging

handler = logging.StreamHandler()
handler.setFormatter(logging.Formatter("%(asctime)s %(name)s %(levelname)s %(message)s"))
logging.getLogger("greenrobin_stocks").addHandler(handler)
logging.getLogger("greenrobin_stocks").setLevel(logging.DEBUG)
```

Any formatter works, structured output included; the library's records carry no `extra=`
fields.

## Loggers

Every record the library emits comes from the `greenrobin_stocks` logger or one of its
children, each named after the module that logs, such as `greenrobin_stocks._request.attempt`
for the request path. One handler on `greenrobin_stocks` receives every library record.

The HTTP libraries underneath log under their own names: `httpx2`, and `httpcore2` with its
children. See [httpx2 and httpcore2](#httpx2-and-httpcore2).

## Levels

- **DEBUG**: detail for diagnosing the library, such as each request sent and its outcome.
- **INFO**: progress a caller may follow, and a request the library sends again: a retry after
  a 429 or 503, or the one resend after a 401.
- **WARNING**: something the caller must act on, or should know about, while the call goes on,
  such as a prompt to approve a login.
- **ERROR**: a failure the library handles without raising.

A failure the library raises is not also logged above DEBUG: the exception is how it reaches
you, so a caller who logs the exception sees the failure once.

## What the request path logs

Every request a `Client` or `AsyncClient` sends is logged by
`greenrobin_stocks._request.attempt`, with the same records on both clients. The URL in each
record is the one the call asked for (the page's URL in a paginated read), redacted as
[Never logged](#never-logged) says.

| Level | Message | When |
|---|---|---|
| DEBUG | `Sent %s %s: status %d` | Once per send that got an answer: method, URL and the final status, after any redirect |
| DEBUG | `Sent %s %s: %s` | Once per send that failed: method, URL and the failure's kind, "timed out", "connection failed" or "unexpected answer" |
| INFO | `Retrying %s %s after status %d: waiting %g s before send %d` | Before each retry of a GET answered 429 or 503: method, URL, the status, the wait in seconds (what `Retry-After` asks, or without a readable one the backoff [`Client`](project:#greenrobin_stocks.Client) states) and the number of the send about to go out |
| INFO | `Sending %s %s once more after the session hook` | Before the one resend after a 401, once the session hook has run: method and URL |

Each send, retries and the resend after a 401 included, gets exactly one DEBUG record. For
example, a GET answered 429 with `Retry-After: 2` and then 200 logs:

```text
DEBUG Sent GET https://api.robinhood.com/accounts/{id}/: status 429
INFO  Retrying GET https://api.robinhood.com/accounts/{id}/ after status 429: waiting 2 s before send 2
DEBUG Sent GET https://api.robinhood.com/accounts/{id}/: status 200
```

A send logged as "unexpected answer" is one httpx2 can't decode at all. An answer that is refused,
or whose body isn't JSON, gets the `status` record, and the exception the call raises names the
reason. An answer the library doesn't send again, such as a POST's 429, gets its DEBUG record and no
INFO record. The request path logs no header value and no query value.

## Never logged

The library never logs:

- tokens, access and refresh alike;
- the `Authorization` header;
- the `x-api-key` and `x-signature` headers, which carry a Crypto Trading API key and a
  request's signature; `sign_crypto_api_request` returns them to you, and the library logs them
  nowhere;
- the Crypto Trading API private key;
- passwords;
- the MFA secret;
- the device token;
- a request or response body, at any level.

Account numbers appear only redacted, in a record's URL or an exception message. Redaction
drops a URL's user name and password, query string and fragment, and shows each path segment
holding a digit as `{id}`, so `https://api.robinhood.com/accounts/5QR00000/?nonzero=true` is
logged as `https://api.robinhood.com/accounts/{id}/`. Order, challenge and machine IDs hold
digits too, so they are redacted the same way. The library's own URLs hold four words with a
digit, `v1`, `v2`, `sp500` and `oauth2`: fixed endpoint names, never identifiers, so a segment
equal to one of them, letter case included, is shown as it is, and any ID or account number
beside it is still `{id}`. A URL that can't be split into its parts is logged as
`<unparsable URL>`.

A request exception's message names the kind of failure, the method, the redacted URL and the
status, with the library's own fixed words on what failed and, where only a library bug or a
change on Robinhood's side causes it, where to report it. When Robinhood may have acted on an
order or a transfer, the message can end with what it may have done and the `ref_id` or
`client_order_id` the request was sent with, written out in full so you can look the order or
transfer up. A refusal's message also quotes Robinhood's `detail` text from the response body,
cut short and masked as
[`RequestFailedError`](project:#greenrobin_stocks.RequestFailedError) lists: a word of letters
alone or a number of five digits or fewer still shows. The body Robinhood sent stays on the
exception as its `body` attribute, for you to inspect.

## httpx2 and httpcore2

httpx2 logs one INFO line for each answer it receives, `HTTP Request: <method> <url> ...`, on
the `httpx2` logger. For the library's own requests, that line carries the redacted URL: a
filter the library adds to the `httpx2` logger when it is imported rewrites the URL while the
library sends. The quote stream's opening is the one exception: its line shows the stream's
fixed address as httpx2 writes it, which holds no query and no ID. The filter drops no record.
If you enable INFO on `httpx2`, you see that line beside the library's own records.

**Warning:** the filter only touches records emitted while the library sends. A request you
send yourself on any httpx2 client, including one you pass as `http_client=`, keeps httpx2's
line as httpx2 writes it, full URL and query. If you remove the filters from the `httpx2`
logger, httpx2's full lines come back for the library's requests too.

httpcore2 logs at DEBUG only, on its `httpcore2.*` loggers, and the library doesn't filter it.
Its response event lists the response headers. Leave `httpcore2` above DEBUG unless you are
diagnosing the connection itself.

## Writing messages

For contributors, each message the library logs:

- is a plain sentence with `%`-style arguments, `logger.debug("Sent %s %s: status %d", ...)`,
  never an f-string;
- has no level word, such as "ERROR:", in its text, and no `extra=` fields;
- takes plain `str`, `int` or `float` arguments the code built, such as the redacted URL as a
  string, so no argument's `str` or `repr` carries more than the message shows;
- goes to the module's own logger, `logger = logging.getLogger(__name__)`.

## Proving a path clean

For contributors, the leak check proves that a path logs and raises no credential. Plant
synthetic values where a credential or an account number would go and run the code inside the
check: it fails naming each planted value it found and where. It captures every record of every
logger at every level while it runs, and inspects any exception leaving its block or passed to
`check.inspect`, with its cause and context. It also fails if it inspected nothing.

Plant values made of letters, digits and `-` only, so their URL, JSON and form encodings equal
them.

```python
from tests.request.leak_check import leak_check

with leak_check("tok-A1b2", "5QR90001") as check:
    client.do_something()
    check.inspect(obj)  # optional: an exception or any other object
check.records  # the records captured, for presence assertions
```

A clean exception leaving the block propagates as the same object, so pair the check with
`pytest.raises` outside it:

```python
with pytest.raises(RequestRefusedError), leak_check("tok-A1b2"):
    client.do_something()
```

or, with `pytest.raises` inside the block, pass the exception to `inspect`:

```python
with leak_check("tok-A1b2") as check:
    with pytest.raises(RequestRefusedError) as excinfo:
        client.do_something()
    check.inspect(excinfo.value)
```

The leak check's docstring, in `tests/request/leak_check.py`, gives the details.
