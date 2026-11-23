# Authentication

Each `Client` or `AsyncClient` holds its own login: two clients in one process can log in as
different users, or one can stay logged out. Each account needs its own session file, so give
the clients of different accounts a different `session_name` or `session_path` (see
[The session file](#the-session-file)).
[Keys for the official Crypto Trading API](project:#crypto-api-keys) says how
to give a client keys for that API, which needs no login.

The examples use placeholders: replace `<username>`, `<password>` and the paths with your
own.

## Logging in

Call `login` on a client with your Robinhood username and password:

```python
import greenrobin_stocks

rh = greenrobin_stocks.Client()
rh.login("<username>", "<password>")
```

On an `AsyncClient`, `login`, `login_with_tokens`, `logout`, `get_login_state` and
`refresh_token` are coroutines with the same parameters, so await each one; the other examples
on this page show the `Client` calls. While `login` waits for your approval or your code, it
never blocks the event loop:

```python
import asyncio

import greenrobin_stocks


async def main() -> None:
    async with greenrobin_stocks.AsyncClient() as rh:
        await rh.login("<username>", "<password>")


asyncio.run(main())
```

Leave out `username` and `login` asks for it on the terminal; leave out `password` and it asks
for it without echoing what you type. On an `AsyncClient`, a prompt waits in a worker thread,
which can't be interrupted: cancelling `login` while a prompt for the username, the password
or the code waits, with `asyncio.timeout` for example, takes effect only once you answer it.

**App approval.** When Robinhood asks to verify the login, approve it in the Robinhood app.
While the login waits, it logs this WARNING:

```text
Approve this login in the Robinhood app: waiting up to 120 s
```

With no logging configured, Python prints warnings to standard error, so you see it on the
terminal; [Logging](logging.md) says how to configure the library's records. The login checks
for your approval every 15 seconds and stops checking as soon as you approve. It logs
`App approval succeeded` once at INFO, then waits up to 120 seconds for Robinhood to complete
the verification, and sends the login again; while Robinhood answers that it is still
processing the verification, it sends it again, up to three times in all.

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
  the step that ran out (reading the challenge, the app approval, the verification code, the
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

When Robinhood answers that request 401, or the file holds no access token, the login first
refreshes the stored session, and goes on to a full login only when the stored session can't
be refreshed, as [Refreshing a stored session at login](#refreshing-a-stored-session-at-login)
describes. A file that isn't a usable session (such as one that isn't JSON, or has no token
type or neither token) is logged at INFO without its content, and the login goes on to a full
login. When the request fails in another way, such as a timeout, the login raises that
exception and keeps the file, so a passing failure doesn't stop a job at a password prompt.

**Another account's file.** The session file records the username of the full login that wrote
it. A `login` given a username raises `SessionUsernameMismatchError` before it sends anything
when the file records another username, ignoring case and leading or trailing spaces, or
records none, such as a file `login_with_tokens` wrote: nothing says whose session that is. The
client stays logged out and the file is left as it is. Give that account's client, or the
client that calls `login_with_tokens`, a different `session_name` or `session_path`. A `login`
given no username uses any file. When it goes on to a full login, the username you type at the
prompt is checked the same way against a file that records one, before the login is sent. A
full login reads the file again before it saves: when another account's login has saved its
session there in the meantime, the login raises `SessionUsernameMismatchError`, leaves that
file as it is, and the client stays logged out.

A client logged in with a username also checks the file when it renews its session. When
another client sharing the file has saved there a pair for another username, or one that
records none, such as a `login_with_tokens` call's, the call that renews raises
`SessionUsernameMismatchError` before it sends anything, and leaves the file and the client's
session as they were. A client logged in by `login_with_tokens` knows no username, and takes
whatever pair the file holds.

`login` ignores the `robinhood*.pickle` file greenrobin-stocks 3.4.16 stored its session in, so
the first login after upgrading is a fresh one: a full login, which may need your approval in
the Robinhood app. Log in once yourself after upgrading, before an unattended job next runs.
You can delete the old file.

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
neither token, `login_with_tokens` raises `ValueError` naming both; a token that isn't a `str`
raises `TypeError`. After a successful call, the client's `kind` is `LoginKind.TOKEN`, and with
storing on the tokens are written to the session file, so a later `login` given no username can
reuse them. They replace whatever session the file held, unasked. When that session recorded a
username, `login_with_tokens` logs a WARNING naming the file, and the clients logged in with
that username and sharing the file raise `SessionUsernameMismatchError` at their next renewal.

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

- `session_path`: the file's directory. `None` or `""`, the default, is `~/.tokens` in your home
  directory. A relative directory is resolved against the working directory when the client is
  built; `~` is not expanded. Where there is no home directory, pass `session_path`: without
  it, building the client raises `RuntimeError`. Choose a directory only you can write to: the
  library uses the session file it finds there without checking who owns it, so in a directory
  other users can write to, such as `/tmp`, another user can plant a session file holding their
  own tokens, and your calls, orders included, then act on their account.
- `session_name`: added to the file's name, `""` by default, to keep several sessions apart,
  such as one for each account.
- `store_session`: whether a login uses and writes the session file, `True` by default.
- `expires_in` and `scope`: the token lifetime in seconds and the scope a login asks for.

The file is `<session_path>/robinhood<session_name>.session.json`, so by default
`~/.tokens/robinhood.session.json`. A setting of the wrong type raises `TypeError` when the
client is built, before any request, and an `expires_in` below 1 raises `ValueError`.

**What it holds.** The file holds the account's access token and refresh token, the device
token they were issued to, the token type, when they were issued, the lifetime and scope
Robinhood granted, and the username of the full login that wrote it. Anyone who reads it can
act on the account as you. Never share it, never copy it into a repository, and never commit
it: add `*.session.json` to your `.gitignore`.

**How it is kept private.** Every write replaces the file whole and leaves it mode `0600`,
readable and writable by you only, whatever its mode was before. A directory the library creates
for it, such as `~/.tokens`, is mode `0700`. A directory that already exists keeps its mode: the
library doesn't change it. A login whose stored access token Robinhood accepts only reads the
file and doesn't change its mode, so check a file you copied or restored, and make it private
yourself:

```bash
chmod 600 <directory>/robinhood.session.json
```

A file `<session file>.lock` sits beside the session file. It holds nothing; clients and
processes that share one session file lock it to take turns, and a login or renewal waits for
its turn with no time limit. A save cut off before it finished, by a power loss or a killed
process, can leave beside the session file a file named after it, with a leading dot and `.tmp`
at the end, which holds the session.

On Windows, the file modes don't apply: the file relies on your user profile being private to
you, as your home directory is by default.

**Storing off.** With `store_session=False`, the client keeps its session in memory and
leaves any session file as it is: no login, renewal or logout reads, writes or deletes it, so
every `login` is a full login.

**When the file can't be used.** With storing on, a session file, lock file or directory that
can't be read, created or locked raises `OSError` before Robinhood issues or rotates any token:
from `login`, which leaves the client logged out and the file as it was; from
`refresh_token()`; and from any call whose session is due for renewal, which then isn't sent.
Writing the session is different: a `login` or `login_with_tokens` whose session can't be
written, or a `login_with_tokens` that can't read the file it would replace, logs a WARNING
naming the file and the reason, and the client stays logged in, since raising would throw away
tokens Robinhood has already issued or the caller holds.

## Logging out

`logout` ends the client's login:

```python
rh.logout()
```

It sends nothing to Robinhood, and revokes nothing there. It leaves the session file in place,
so a later `login` can still log in from it. To end the stored session too, delete the session
file. Calling `logout` on a client that isn't logged in raises `LoginRequiredError`.

With `store_session` on, a renewal under way in another thread or task when you log out or
log in again still saves its new pair to the session file.

Logins on one client take turns: a `login` or `login_with_tokens` called while another runs on
the same client, in another thread or task, waits for it to end, then replaces what it left.

## Why mfa_code is gone

greenrobin-stocks 3.4.16 took `mfa_code`, a one-time code from an authenticator app (TOTP), to
answer Robinhood's verification. Users of the upstream robin_stocks library report that
Robinhood has dropped authenticator apps and asks for app approval at every full login.
greenrobin-stocks hasn't checked this against Robinhood itself, but 4.0.0 treats TOTP login as
no longer offered and removes the parameter: neither `login` nor `login_with_tokens` takes it,
and a call that passes `mfa_code=` raises `TypeError` before sending anything. Approve the
login in the app or enter the SMS code instead. The [migration guide](migrating.md) lists this
removal with the library's other changes.

## Refreshing a stored session at login

When Robinhood refuses the stored session's access token at `login`, the login refreshes the
session first: it sends Robinhood the file's refresh token and device token, with the client's
`scope` and `expires_in`, and asks for a new pair. When Robinhood answers with one, the client
is logged in from the stored session (`LoginKind.STORED_SESSION`), with no password, no approval
and nothing asked on the terminal, and the new pair is written to the session file. A stored
session that holds only a refresh token, as a `login_with_tokens` call may store, is refreshed
the same way. Only when the stored session can't be refreshed, for one of the reasons listed
under "When only a full login will do" further down this section, does the login go on to a
full login with your username and password, reusing the file's device token. A session with no
device token is never refreshed, since the refresh needs the device token its pair was issued
to.

A refresh rotates the pair: Robinhood gives a new access token and a new refresh token, and
the old refresh token no longer works once it has been used. A client sends the refresh for
one pair at most once, unless the call sending it is interrupted (a cancelled task, or Ctrl-C)
before the answer arrives: the client then keeps the pair, and a later call sends the refresh
again, which Robinhood refuses if the first one reached it.

**When only a full login will do.** `FullLoginRequiredError` means the session can't be
renewed and only a full login will do: call `login()`, which may need your approval in the
Robinhood app. It is raised when Robinhood refuses the refresh, when its answer holds no new
pair, when the session has no refresh token or no device token, and when the refresh's answer
is lost once it was sent (the answer times out or the connection breaks). A lost refresh isn't
sent again: Robinhood may already have rotated the pair, as described above, and the new pair
never arrived. The client can't know the pair Robinhood now holds, and only a full login can
start a new session. An unattended job that gets `FullLoginRequiredError` should alert a person,
who runs `login()` and approves it in the app.

**When the refresh can't connect.** A refresh whose connection to Robinhood is never made (the
connection is refused, the host name doesn't resolve, or the refresh times out before its
connection is made) sent nothing, so Robinhood can't have rotated the pair. The call raises
`ConnectionFailedError`, or `RequestTimeoutError` when it timed out, and the session and its
file stay as they were, so a later call can send the refresh.

Within `login`, `FullLoginRequiredError` never reaches you: the login catches it and goes on to
the full login. When Robinhood answers the refresh 429 or 503, or the refresh can't connect,
`login` raises `RetryLaterError`, `ConnectionFailedError` or `RequestTimeoutError` instead,
goes on to no full login, and leaves the session file as it was, so a later `login` can
refresh it.

## Renewal during use

A client logged in by `login` or `login_with_tokens` renews its session by itself while you use
it, with the same refresh, so a long-running job keeps working across token expiry:

- **Before a request.** The session records when its token was issued and its `expires_in`.
  Once the token is past the end of its `expires_in`, or within 60 seconds of it, the next
  request first renews the session and is then sent with the new access token. A session whose
  `expires_in` is 60 seconds or less is within that margin as soon as it is issued, so it
  renews before every request. A session that holds no access token yet, such as one
  `login_with_tokens` was given only a refresh token for, renews before its first request.
- **On a 401.** When Robinhood answers a request `401`, the client renews the session once and
  sends the request once more, with the new access token. A second `401` raises
  `RequestRefusedError` with `status` 401. A session that records no `expires_in`, such as one
  from `login_with_tokens` given an access token, renews only this way; its first renewal
  records the `expires_in` Robinhood's answer carries.

Renewal never logs in with a password and never asks for anything. When it can't renew the
session, the call raises `FullLoginRequiredError` for the same reasons as above, and its own
request isn't sent or sent again. The client still reads logged in, and each later call that
needs the session raises `FullLoginRequiredError` again without sending anything, until a
`login()` succeeds or another client sharing the session file saves a new pair there, which
the next call picks up.

When Robinhood answers the refresh 429 or 503, the call raises `RetryLaterError`: Robinhood
didn't act on the refresh, and the session and its file are unchanged. The client then waits
before it sends that session's refresh again, as long as the answer's Retry-After header asks
but at least 60 seconds, or 60 seconds when it gives none. Each call in the wait that needs a
renewal raises `RetryLaterError` and sends no refresh; its `retry_after` is the time left. The
first call after the wait renews as usual, and the wait ends early when the session changes.
`refresh_token()` and `login()` don't wait: either sends the refresh, and a new pair it brings
ends the wait.

A refresh that can't connect raises `ConnectionFailedError` or `RequestTimeoutError`, with the
session unchanged and no wait: the next call sends the refresh again. A keep-alive renewal
whose token still works lets the call go ahead instead, as
[Keeping a session alive](#keeping-a-session-alive) says.

On an `AsyncClient`, a renewal never blocks the event loop: other tasks run while it waits for
Robinhood or for another client to finish its own renewal.

## Sharing one session file

Any number of processes, threads, clients and coroutines logged in to one account may share one
session file: give each client the same `session_path` and `session_name`, with `store_session`
on. When the session needs renewing, one of them renews it and saves the new pair, and the
others pick that pair up from the file instead of refreshing again. They take turns through the
lock file beside the session file, so the pair rotates once however many share it, and no one
retires a pair another has just been given.

A client logged in with a username takes from the file only a pair saved for that username,
as [Another account's file](#logging-in-without-approval) says: any other pair makes its next
renewal raise `SessionUsernameMismatchError`.

This holds for the clients that share one file. Two copies of one session file are not shared:
a copy on another machine, in a backup or in a synced home directory is a second session that
holds the same pair. Renewing one copy retires the pair the other holds, and the other's next
renewal raises `FullLoginRequiredError`. Give each machine its own session, with its own login.
A client with `store_session=False` keeps its session in memory: it renews it for itself and
shares it with no one.

**When a renewal can't save the file.** If the file can't be written after Robinhood has
rotated the pair (a full disk, a file the process may not write), the renewing client goes on
with the new pair and logs a WARNING naming the session file and the reason. The file still
holds the old session, whose refresh token Robinhood no longer accepts, so the other clients
sharing it will need a full login: their next renewal raises `FullLoginRequiredError`. The
client that renewed saves the file again at its next renewal.

## Refreshing from a scheduled job

Renewal during use acts only when the client makes a call, so it can't save a session nobody
uses for longer than the session lasts. To keep such a session alive, renew it on a schedule:
a short script, run by a scheduled job, logs in from the session file and calls
`refresh_token()`:

```python
import greenrobin_stocks

with greenrobin_stocks.Client() as rh:
    rh.login()
    rh.refresh_token()
```

On an `AsyncClient`, the script is the same with `async with` and both calls awaited.

The client uses the default session settings, so it reads the same session file as your other
clients. `login()` with no username or password logs in from the stored session and asks for
nothing. When the file holds no usable session, it goes on to a full login, which asks on the
terminal for your username and password; a job with no one at the terminal can't complete it,
so log in once yourself before you schedule the job.

`refresh_token()` renews the session once and saves the new pair to the session file, however
many clients, threads and processes share the file: when another sharer saved a new pair after
the call started, the call takes that pair and sends nothing. It returns `None`; the new pair
goes to the client and the file, not to you. Each renewal rotates the pair, as
[Refreshing a stored session at login](#refreshing-a-stored-session-at-login) says, so a copy of
the session file on another machine or in a backup stops working: its next renewal raises
`FullLoginRequiredError`. When Robinhood refused the stored access token, `login()` has already
refreshed the session, and `refresh_token()` still sends its own refresh, so that run rotates
the pair twice.

What it raises, and what to do:

- `FullLoginRequiredError`: the session can't be renewed, for the reasons in
  [Refreshing a stored session at login](#refreshing-a-stored-session-at-login). The job should
  alert a person, who runs `login()`.
- `RetryLaterError`: Robinhood didn't act on the refresh, so run the job again later.
- `ConnectionFailedError` or `RequestTimeoutError`: when the refresh couldn't connect, nothing
  was sent, so run the job again later. `login()` raises them too, for its own requests.

Scheduling the job is yours: a cron entry, a systemd timer or the Windows Task Scheduler. Run
it more often than the session lasts. Robinhood doesn't say how long that is; the token
lifetime a login asks for by default is 24 hours. Run it more often if your sessions end
sooner.

## Keeping a session alive

A client also renews its session once the session is older than the client's keep-alive age,
`keep_alive_age`, in seconds. A session's age is the time since its pair was issued, by the
client's clock, and every renewal restarts it, whatever made the renewal. When a call needs the
session and the session is older than the age, the client first renews it, as it does when the
token nears expiry, and then sends the call with the new access token. So a script that runs
every few days starts each run by renewing a session that has gone unused for days.

The default age is 24 hours (`86400` seconds), the token lifetime a login asks for by default
(`expires_in`). Robinhood doesn't say how long a session lasts. While it grants the 86400
seconds a login asks for, the default adds no renewals. If Robinhood grants a longer lifetime,
the keep-alive renews the session sooner than the renewal near expiry would. If your sessions
end sooner, choose a shorter age.

Set a different age, or turn the keep-alive off with `keep_alive_age=None`, when you build the
client, on `Client` and `AsyncClient` alike. The first client below renews its session once the
session is an hour old; the second has no keep-alive, and renews only near expiry and on a 401:

```python
import greenrobin_stocks

hourly = greenrobin_stocks.Client(keep_alive_age=3600)
no_keep_alive = greenrobin_stocks.Client(keep_alive_age=None)
```

The age is a positive number of seconds, or `None`; any other value is refused when the client
is built, before anything is sent. It stays fixed for the client's life.

The keep-alive acts only when the client makes a call: it runs no timer and no thread, so a
session nobody uses gets no keep-alive however old it grows. To keep such a session alive, run
the scheduled `refresh_token()` of
[Refreshing from a scheduled job](#refreshing-from-a-scheduled-job). `login()` never renews a
session for its age: from a stored session older than the age, it logs in as it would anyway,
and the first call after it renews the session. Clients sharing a session file renew it once
between them, as [Sharing one session file](#sharing-one-session-file) describes.

The keep-alive needs to know when the session's pair was issued. A session of unknown age, such
as one from a token login (`login_with_tokens`) or from the session file a token login stored,
records no issue time, so it gets no keep-alive until its first renewal, on a 401 for example,
records when its pair was issued; from then on its age counts from that renewal. A session
with no refresh token or no device token can't be renewed, so the keep-alive leaves it alone.

When Robinhood answers a keep-alive refresh 429 or 503, or the refresh can't connect, Robinhood
didn't act on it and the session is unchanged. What happens next depends on the access token:

- **Not within 60 seconds of expiry.** The call goes ahead with that token, and the client logs
  a WARNING naming the status or the connection failure. The client then waits before it tries
  the keep-alive again: after a 429 or 503, the wait
  [Renewal during use](#renewal-during-use) describes, and after a connection failure,
  60 seconds. The wait ends early when the session changes, for example when the client picks
  up a pair that another client sharing its session file saved.
- **A later call in the wait that nears expiry or is answered 401.** It needs a renewal: after
  a 429 or 503 it raises `RetryLaterError` and sends no refresh, and after a connection failure
  it sends the refresh.
- **Within 60 seconds of expiry, or past it, when the refresh fails.** The call raises, as
  [Renewal during use](#renewal-during-use) says, and its own request isn't sent:
  `RetryLaterError`, or `ConnectionFailedError` or `RequestTimeoutError` when the refresh can't
  connect.

Any other failure raises `FullLoginRequiredError`, as any renewal does, and the request isn't
sent. With the default, the first call of a run on a session older than 24 hours is where any of
this can happen.

(crypto-api-keys)=

## Keys for the official Crypto Trading API

Robinhood's official Crypto Trading API is a second way to read crypto data and place crypto
orders. Its methods are the ones whose names hold `crypto_api`, such as
`get_crypto_api_account` and `order_crypto_api_limit`, on `Client` and `AsyncClient` alike.
They need no login: each request is signed with an API key and an Ed25519 private key that you
create. The other crypto methods, such as `order_crypto`, use the login session instead.

First create a key pair. The private key must be the base64 of a 32-byte Ed25519 seed; a 64-byte
private key, which some libraries export as the seed and the public key together, is refused.
PyNaCl, which this library installs, makes one with the snippet below. The private key this prints
is a secret: anyone who has it can trade crypto on your account, so don't paste it anywhere others
can read it, such as a shared log, a chat or a repository.

```python
import base64

import nacl.signing

private_key = nacl.signing.SigningKey.generate()
print("Private key:", base64.b64encode(private_key.encode()).decode())
print("Public key:", base64.b64encode(private_key.verify_key.encode()).decode())
```

Then create an API credential on Robinhood's website. These website steps are not yet proven
against Robinhood. In your [crypto account settings](https://robinhood.com/account/crypto),
create the credential with the public key; Robinhood shows the credential's API key.

The save below writes a file holding the private key, so before running it add two entries to
your `.gitignore`: `*.crypto-api-keys.json`, and `.*.crypto-api-keys.json.*.tmp`, the temporary
file a save writes first, which a crash can leave holding the key. Then give the API key and the
private key to a client, save them, and make a first read. This example asks for both keys when
it runs, so neither is written into the script:

```python
import getpass

import greenrobin_stocks

rh = greenrobin_stocks.Client()
rh.set_crypto_api_keys(input("API key: "), getpass.getpass("Private key: "))
rh.save_crypto_api_keys()
print(rh.get_crypto_api_account())
```

A later run loads the saved keys instead of giving them again:

```python
rh = greenrobin_stocks.Client()
rh.load_crypto_api_keys()
```

`save_crypto_api_keys` writes `<session_path>/robinhood<session_name>.crypto-api-keys.json`, beside
the session file, so by default `robinhood.crypto-api-keys.json` in `~/.tokens`; pass `path=` to
save or load another file. A file whose name doesn't end in `.crypto-api-keys.json` falls outside
the two `.gitignore` entries above: add its own two before saving it, such as `keys.json` and
`.keys.json.*.tmp` for a file named `keys.json`. The file holds the private key, which lets
anyone who reads it trade crypto on your account. Never share it, never copy it into a repository,
and never commit it. It is written as the session file is: on POSIX, mode `0600` after every write;
on Windows, the file modes don't apply (see [The session file](#the-session-file)). Loading doesn't
check its mode, so make a copied or restored file private yourself.

A client holds its keys alone; no other client sees them. A `crypto_api` call on a client with no
keys raises `CryptoApiKeysMissingError` and sends nothing. A 401 is taken as Robinhood refusing
the keys or the signature (the signature carries a timestamp from the machine's clock), and the
call raises `CryptoApiKeysRefusedError`; [Error handling](project:error-handling.md) describes
both.

These calls are not yet proven against Robinhood either, so place small orders first;
[Limitations](project:limitations.md#not-yet-proven-against-robinhood) says what is unchecked,
the website steps included.
