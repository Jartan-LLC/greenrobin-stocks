# Logging

greenrobin-stocks logs through Python's standard [`logging`](https://docs.python.org/3/library/logging.html)
module. This page says which loggers it uses, what each level is for, what a request logs, what
is never logged, and how contributors write and check the library's messages.

## Loggers

Every record the library emits comes from the `greenrobin_stocks` logger or one of its
children, each named after the module that logs, such as `greenrobin_stocks._request.attempt`
for the request path. One handler on `greenrobin_stocks` therefore receives every library
record.

The HTTP libraries underneath log under their own names: `httpx2`, and `httpcore2` with its
children (`httpcore2.connection`, `httpcore2.http11` and others). See
[httpx2 and httpcore2](#httpx2-and-httpcore2) for what they write.

## Levels

- **DEBUG**: detail for diagnosing the library, such as each request sent and its outcome.
- **INFO**: progress a caller may follow, and a request the library sends again: a retry after
  a 429 or 503, or the one resend after a 401.
- **WARNING**: something the caller must act on, or should know about, while the call goes on,
  such as a prompt to approve a login.
- **ERROR**: a failure the library handles without raising.

A failure the library raises is not also logged above DEBUG. The exception is how the failure
reaches you, so a caller who logs it sees it once. The request path logs nothing above INFO: its
failures raise, and their DEBUG record is the only log trace of them.

## What the request path logs

Every request a `Client` or `AsyncClient` sends goes through one request path, and both clients
emit the same records for the same request: same logger, level and message. The records come
from `greenrobin_stocks._request.attempt`. The URL in each is the one the call asked for, the
page's URL in a paginated read, redacted as [Never logged](#never-logged) states, and the method
is upper-case.

| Level | Message | When |
|---|---|---|
| DEBUG | `Sent %s %s: status %d` | Once per send that got an answer: method, URL and the final status, after any redirect |
| DEBUG | `Sent %s %s: %s` | Once per send that failed: method, URL and the failure's kind, "timed out", "connection failed" or "unexpected answer" |
| INFO | `Retrying %s %s after status %d: waiting %g s before send %d` | Before each retry of a GET answered 429 or 503: method, URL, the status, the wait in seconds (0 when there is none) and the number of the send about to go out |
| INFO | `Sending %s %s once more after the session hook` | Before the one resend after a 401, once the session hook has run: method and URL |

Each send gets exactly one DEBUG record, the first send, each retry and the resend after a 401
alike. For example, a GET answered 429 with `Retry-After: 2` and then 200 logs:

```text
DEBUG Sent GET https://api.robinhood.com/accounts/{id}/: status 429
INFO  Retrying GET https://api.robinhood.com/accounts/{id}/ after status 429: waiting 2 s before send 2
DEBUG Sent GET https://api.robinhood.com/accounts/{id}/: status 200
```

The "unexpected answer" kind is an answer httpx2 can't decode at all. An answer that arrives
but is refused, or whose body isn't JSON, gets the `status` record above, and the exception the
call raises names the reason.

No record is emitted for a redirect hop (the send's record covers its hops) or for a call to the
session hook. An answer the path doesn't send again gets its DEBUG record but no INFO record: a
POST's 429, the last 503, a `Retry-After` longer than the wait left, a second 401, a 401 to a
request that doesn't call the session hook, or a 401 whose session hook raised. The path never
logs a request or response body, a header value or a query value.

## Configuring logging

The library adds no handler to any logger, a `NullHandler` included, sets no logger's level and
configures no root logger: logging is the application's to set up. With nothing configured,
Python's last-resort handler writes WARNING and above to stderr, so a prompt to approve a login
still reaches a script that set nothing up.

To see the request path's DEBUG records, add a handler and turn the level down:

```python
import logging

handler = logging.StreamHandler()
handler.setFormatter(logging.Formatter("%(asctime)s %(name)s %(levelname)s %(message)s"))
logging.getLogger("greenrobin_stocks").addHandler(handler)
logging.getLogger("greenrobin_stocks").setLevel(logging.DEBUG)
```

A formatter, structured output included, is your choice: the library's records carry no
`extra=` fields.

## Never logged

The library never logs:

- tokens, access and refresh alike;
- the `Authorization` header;
- the `x-api-key` and `x-signature` headers, which carry a Crypto Trading API key and a
  request's signature;
- the Crypto Trading API private key;
- passwords;
- the MFA secret;
- the device token.

Account numbers are logged only redacted, in the URL of a record or an exception message. The
rule drops a URL's user name and password, query string and fragment, and shows each path
segment holding a digit as `{id}`, so `https://api.robinhood.com/accounts/5QR00000/?nonzero=true`
is logged as `https://api.robinhood.com/accounts/{id}/`. Order, challenge and machine IDs hold
digits too, so they are redacted the same way. A URL the rule can't split into its parts, such
as one with a full-width number sign in its user name, is logged as `<unparsable URL>`, none of
it shown.

No request or response body is logged, at any level. Exception messages follow the same rule:
a request exception's message names the kind of failure, the method, the redacted URL and the
status, and the body Robinhood sent stays on the exception as its `body` attribute, for you to
inspect.

## httpx2 and httpcore2

httpx2 logs one INFO line for each answer it receives, `HTTP Request: <method> <url> ...`, on
the `httpx2` logger. For the library's own requests, a refused one included, that line carries
the redacted URL: a filter the library adds to the `httpx2` logger when it is imported rewrites
the URL while the library sends, redirect hops included. The quote stream's opening is the one
exception: its line shows the stream's fixed address as httpx2 writes it, which holds no query
and no account ID. The filter drops no record, and it adds no handler and sets no level. If you
enable INFO on `httpx2`, you see that line beside the library's own records and any exception
the call raises.

The filter only touches records emitted while the library sends. The library's requests on an
httpx2 client you pass as `http_client=` are redacted the same way, but a request you send
yourself on any httpx2 client, that one included, keeps httpx2's line as httpx2 writes it, full
URL and query. If you remove the filters from the `httpx2` logger, httpx2's full lines come back
for the library's requests too.

httpcore2 logs at DEBUG only, on its `httpcore2.*` loggers, and the library doesn't filter it.
Its request event names only the method; its response event lists the response headers. Leave
`httpcore2` above DEBUG unless you are diagnosing the connection itself.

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
synthetic values where a credential or an account number would go, run the code inside the
check, and it fails naming each planted value it found and where. It captures every record of
every logger at every level while it runs, and inspects any exception leaving its block or
passed to `check.inspect`, with its cause and context. It also fails if it inspected nothing.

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

Plant values made of letters, digits and `-` only, so their URL, JSON and form encodings equal
them. The leak check's docstring, in `tests/request/leak_check.py`, gives the details.
