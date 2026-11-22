<!-- markdownlint-disable-next-line MD041 -->
Each section below starts from a symptom, says what is happening and how to recover, and links
the page or reference entry it rests on.

## The login waits for an approval

Robinhood asked to verify the login: approve it in the Robinhood app while `login` waits, or
enter the code Robinhood sends by SMS or email when it asks on the terminal.
[Logging in](project:authentication.md#logging-in) gives the waits, the switch to SMS and
what a failed verification raises.

## The session can no longer be renewed

A call raises [`FullLoginRequiredError`](project:error-handling.md#fullloginrequirederror): the
client couldn't renew the session, and only a full login will do. The library doesn't retry it
and never logs in with a password by itself; each later call that needs the session raises it
again without sending anything. Call `login()` again with your username and password, which may
need approval in the Robinhood app.

A session renews only when a client makes a call, so one nobody uses can outlive its tokens. A
scheduled job keeps it alive by logging in from the session file and calling `refresh_token()`
more often than the session lasts, as
[Refreshing from a scheduled job](project:authentication.md#refreshing-from-a-scheduled-job)
shows; a script that runs every few days can rely on the keep-alive instead, as
[Keeping a session alive](project:authentication.md#keeping-a-session-alive) says.

## Robinhood is rate-limiting requests

Robinhood answers 429 (too many requests) or 503 (unavailable). The library retries a GET
answered so, waiting as Robinhood's `Retry-After` asks; it never retries a POST, PATCH or
DELETE, which raise at once. The number of retries is the client's `max_retries` setting, and
the total wait and the backoff are fixed; [`Client`](project:#greenrobin_stocks.Client) states
the numbers. When the retries or the wait run out, the call raises
[`RetryLaterError`](project:error-handling.md#retrylatererror), whose
[`retry_after`](project:#greenrobin_stocks.RetryLaterError.retry_after) holds the seconds
Robinhood last asked to wait: wait before calling again.

For other retry behaviour, such as retrying other statuses, pass `http_client=` with your own
httpx2 client and its own transport.

## A request times out

A call raises [`RequestTimeoutError`](project:error-handling.md#requesttimeouterror): connecting,
sending, or waiting for the answer took longer than the client's `timeout=` setting, whose
default [`Client`](project:#greenrobin_stocks.Client) states. Pass a larger `timeout=` when you
build the client if your network is slow.

An order request that timed out may still have been placed: the library never sends it again.
Look among the open orders and the recent order history before placing it again, as the
[`RequestTimeoutError`](project:error-handling.md#requesttimeouterror) entry says: an order that
filled in the meantime is no longer open.

## Seeing what the library is doing

The library logs on the `greenrobin_stocks` logger and its children, and adds no handler of its
own ([Loggers](project:logging.md#loggers)). Configure a handler and choose a level, as the
program below does at DEBUG, to see each request sent and its outcome:

```python
import logging

import greenrobin_stocks

logging.basicConfig(format="%(levelname)s %(name)s: %(message)s")
logging.getLogger("greenrobin_stocks").setLevel(logging.DEBUG)

with greenrobin_stocks.Client() as rh:
    rh.login("username", "password")
```

[Configuring logging](project:logging.md#configuring-logging) says what the library leaves to
you, [Levels](project:logging.md#levels) says what each level holds, and
[Never logged](project:logging.md#never-logged) lists what no level ever shows.
