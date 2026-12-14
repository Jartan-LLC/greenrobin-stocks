<!-- markdownlint-disable-next-line MD041 -->
Each section starts from what you see and says how to recover.
[Error handling](project:error-handling.md) starts from the exception instead.

## The login waits for an approval

Robinhood asked to verify the login: approve it in the Robinhood app while `login` waits, or
enter the code Robinhood sends by SMS or email when it asks on the terminal.
[Logging in](project:authentication.md#logging-in) gives the waits, the switch to SMS and what a
failed verification raises.

## The session can no longer be renewed

A call raises [`FullLoginRequiredError`](project:error-handling.md#fullloginrequirederror): the
client couldn't renew the session, and only a full login will do. The library doesn't retry it
and never logs in with a password by itself; each later call that needs the session raises it
again without sending anything. Call `login()` again with your username and password, which may
need approval in the Robinhood app.

A session renews only when a client makes a call, so one nobody uses can outlive its tokens. To
keep it alive:

- from a scheduled job, log in from the session file and call `refresh_token()` more often than
  the session lasts, as
  [Refreshing from a scheduled job](project:authentication.md#refreshing-from-a-scheduled-job)
  shows;
- from a script that runs every few days, rely on the keep-alive, as
  [Keeping a session alive](project:authentication.md#keeping-a-session-alive) says.

## Robinhood is rate-limiting requests

Robinhood answers 429 (too many requests) or 503 (unavailable). The library retries a GET
answered so, waiting as Robinhood's `Retry-After` asks; it never retries a POST, PATCH or
DELETE, which raise at once. The number of retries is the client's `max_retries` setting, and the
total wait and the backoff are fixed; [`Client`](project:#greenrobin_stocks.Client) states the
numbers.

When the retries or the wait run out, the call raises
[`RetryLaterError`](project:error-handling.md#retrylatererror). Wait before calling again, at
least the seconds in its [`retry_after`](project:#greenrobin_stocks.RetryLaterError.retry_after).

For other retry behaviour, such as retrying other statuses, pass `http_client=` with your own
httpx2 client and its own transport.

## A request times out

A call raises [`RequestTimeoutError`](project:error-handling.md#requesttimeouterror): connecting,
sending, or waiting for the answer took longer than the client's `timeout=` setting, whose
default [`Client`](project:#greenrobin_stocks.Client) states. If your network is slow, pass a
larger `timeout=` when you build the client.

An order that timed out may still have been placed, and the library never sends it again. Look
among the open orders and the order history before placing it again, as
[When an order may have been placed](project:error-handling.md#when-an-order-may-have-been-placed)
says.

## A crypto cancel-all leaves an unreadable order

`cancel_all_crypto_api_orders` raised
[`CancelAllError`](project:error-handling.md#cancelallerror) with `uncancelled` above `0`: an open
order it couldn't read was not cancelled. To find it:

1. Call `get_all_crypto_api_orders` with `state="open"`, then with `state="partially_filled"`,
   the two open states the filter takes. It raises `UnreadableFieldError`, naming the model and
   the field, for any order in the list it can't read. Robinhood takes both values, but that the
   `state` filter returns only the orders in that state is confirmed for `canceled` alone, and an
   order in a state the API doesn't publish, or in none, has no `state` filter.
2. Split a list that still raises by `symbol`, `side`, or a `created_at_start` and
   `created_at_end` window. The narrowest list that raises brackets the order's symbol, side and
   creation time.
3. Cancel the order in the Robinhood app, or, for an order placed through the official API, with
   `cancel_crypto_api_order` by the id its placement returned. For one placed through the library's
   other crypto order methods, use `cancel_crypto_order`.

## Seeing what the library is doing

The library logs on the `greenrobin_stocks` logger and its children, and adds no handler of its
own ([Loggers](project:logging.md#loggers)). Configure a handler and choose a level, as the
program below does at DEBUG, to see each request sent and its outcome:

```python logging-debug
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
