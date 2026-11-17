# Authentication

A `Client` or an `AsyncClient` logs in by itself: each holds its own login, so two clients in
one process can log in as different users, or one can stay logged out. This page says how to
log in, what the CAPTCHA token is for, how to log in without approving again, what the session
file holds and how to keep it safe, how to log out, and why `mfa_code` is gone.

The examples use placeholders: replace `<username>`, `<password>` and the paths with your
own. They are illustrations, not tests.

## Logging in

Call `login` on a client with your Robinhood username and password:

```python
import greenrobin_stocks

rh = greenrobin_stocks.Client()
rh.login("<username>", "<password>")
```

On an `AsyncClient`, `login` is a coroutine with the same parameters. While it waits for your
approval or your code, it never blocks the event loop:

```python
import asyncio

import greenrobin_stocks


async def main() -> None:
    async with greenrobin_stocks.AsyncClient() as rh:
        await rh.login("<username>", "<password>")


asyncio.run(main())
```

Leave out `username` and `login` asks for it on the terminal; leave out `password` and it asks
for it without echoing what you type.

**App approval.** When Robinhood asks to verify the login, approve it in the Robinhood app.
While the login waits, it logs this WARNING:

```text
Approve this login in the Robinhood app: waiting up to 120 s
```

With no logging configured, Python prints warnings to standard error, so you see it on the
terminal; [Logging](logging.md) says how to configure the library's records. The login checks
for your approval every 15 seconds and stops checking as soon as you approve. It logs
`App approval succeeded` once at INFO, then waits up to 120 seconds for Robinhood to complete
the verification, waits 3 seconds and sends the login again. While Robinhood answers that it
is still processing the verification, the login waits 2 seconds, then 4 seconds, and sends it
again, three times at most.

**SMS.** When no approval comes within 120 seconds, the login switches the verification to
SMS. `force_sms` asks for the verification by SMS from the start:

```python
rh.login("<username>", "<password>", force_sms=True)
```

The login then asks on the terminal for the code Robinhood sends (by email, when Robinhood
sends it that way). A code Robinhood rejects logs a WARNING, and the login asks again while
the 60 seconds from its first prompt for the code last.

**What it returns.** `login` returns `None`. Read the client's login state with
`get_login_state`: its `logged_in`, its `kind` (a `LoginKind`: `LoginKind.FULL` for a login
with your password) and its `session_file`.

```python
state = rh.get_login_state()
print(state.logged_in, state.kind, state.session_file)
```

**What it raises.** A login that fails raises, and the client stays logged out with no session
file written:

- `RequestRefusedError` when Robinhood refuses the login, such as for a wrong password; its
  `status` and `body` hold Robinhood's answer.
- `VerificationTimeoutError` when the verification isn't completed in time; its `step` names
  the step that ran out (reading the challenge, the app approval, the SMS code, the
  workflow's completion or the re-login).
- Another `RequestFailedError`, such as `RequestTimeoutError` or `ConnectionFailedError`, when
  a request of the login fails; `UnexpectedResponseError` when Robinhood's answer is one the
  login can't use.

Every login first ends the client's current login, so a client that was logged in is logged
out when a new login fails.

## The CAPTCHA token

Robinhood may ask a login for a CAPTCHA. `gr_token` is the CAPTCHA token, sent with the login
request; the library doesn't solve a CAPTCHA or fetch the token for you:

```python
rh.login("<username>", "<password>", gr_token="<captcha-token>")
```

Without `gr_token`, the login logs this WARNING and goes on:

```text
No CAPTCHA token given: Robinhood may refuse the login
```

When Robinhood does refuse a login for its missing CAPTCHA, the login raises
`RequestRefusedError` with Robinhood's `status` and `body`, as for any refused login, and asks
for no verification.

## Logging in without approval

**From the stored session.** After a login, the client writes its session to the session file
(see [The session file](#the-session-file)). The next `login` on any client with the same
settings reads that file first. When the file holds an access token, the login sends one
request with it: when Robinhood accepts the token, the client is logged in from the stored
session (`LoginKind.STORED_SESSION`), with no approval and nothing asked on the terminal. So
an unattended job logs in without anyone approving it, once a person has logged in once.

When Robinhood answers that request 401, the token is no longer valid, and the login goes on
to a full login with your username and password, reusing the file's device token; its write
replaces the file. A file that isn't a usable session (not JSON, no token type, or neither token) is logged
at INFO without its content, and the login goes on to a full login. When the request fails in
another way, such as a timeout, the login raises that exception and keeps the file, so a
passing failure doesn't stop a job at a password prompt.

A session file written by robin_stocks 3.4 is reused the same way, so upgrading doesn't send
you through the app approval again.

**From tokens you hold.** `login_with_tokens` logs in from an access token, a refresh token or
both, with the device token they were issued with when you have it. It sends nothing and asks
for nothing; Robinhood first sees the tokens on the client's next request:

```python
rh.login_with_tokens(
    access_token="<access-token>",
    refresh_token="<refresh-token>",
    device_token="<device-token>",
)
```

Given only a refresh token, the client is logged in with no access token yet. `token_type`,
`"Bearer"` by default, is sent before the access token in the `Authorization` header. Given
neither token, `login_with_tokens` raises `ValueError` naming both; a token that isn't a
`str` raises `TypeError`. The client's `kind` is then `LoginKind.TOKEN`, and with storing on
the tokens are written to the session file, so a later `login` can reuse them.

## The session file

Where the session file is, and whether there is one, are settings of the client, the same on
`Client` and `AsyncClient`:

```python
rh = greenrobin_stocks.Client(
    session_path="<directory>",
    session_name="-work",
    store_session=True,
    expires_in=86400,
    scope="internal",
)
```

- `session_path`: the file's directory. `None` or `""`, the default, is `~/.tokens` in your
  home directory. A relative directory is resolved against the working directory when the
  client is built; `~` is not expanded. Where there is no home directory, pass
  `session_path`.
- `session_name`: added to the file's name, `""` by default, to keep several sessions apart.
- `store_session`: whether a login uses and writes the session file, `True` by default.
- `expires_in` and `scope`: the token lifetime in seconds and the scope a login asks for.

The file is `<session_path>/robinhood<session_name>.session.json`, so by default
`~/.tokens/robinhood.session.json`. A setting of the wrong type raises `TypeError` when the
client is built, before any request.

**What it holds.** The file holds the account's access token and refresh token, the device
token they were issued to, the token type, when they were issued, and the lifetime and scope
asked for. Anyone who reads it can act on the account as you. Never share it, never copy it
into a repository, and never commit it: add `*.session.json` to your `.gitignore`.

**How it is kept private.** Every write replaces the file whole and leaves it mode `0600`,
readable and writable by you only, whatever its mode was before. A directory the library
creates for it, such as `~/.tokens`, is mode `0700`. A directory that already exists keeps its
mode, since you may have chosen to share it. A login from the stored session only reads the
file and doesn't change its mode, so check a file you copied or restored, and make it private
yourself:

```bash
chmod 600 <directory>/robinhood.session.json
```

A file `<session file>.lock` sits beside the session file. It holds nothing; clients and
processes that share one session file lock it to take turns, and a login waiting for its turn
tries again every 0.1 seconds.

On Windows, the file modes don't apply: the file relies on your user profile being private to
you, as your home directory is by default.

**Storing off.** With `store_session=False`, a login deletes an existing session file and
writes none, so every `login` is a full login.

When a login succeeds but its session can't be written, it logs a WARNING naming the file, and
the client stays logged in.

## Logging out

`logout` ends the client's login:

```python
rh.logout()
```

It sends nothing to Robinhood, and revokes nothing there. It leaves the session file in place,
so a later `login` can still log in from it. To end the stored session too, delete the session
file. Calling `logout` on a client that isn't logged in raises `LoginRequiredError`.

## Why mfa_code is gone

robin_stocks 3.4 took `mfa_code`, a one-time code from an authenticator app (TOTP), to answer
Robinhood's verification. Robinhood no longer offers TOTP login, so 4.0.0 removes the
parameter: neither `login` nor `login_with_tokens` takes it, and a call that passes
`mfa_code=` raises `TypeError` before sending anything. Approve the login in the app or enter
the SMS code instead. The migration guide lists this removal with the library's other changes.
