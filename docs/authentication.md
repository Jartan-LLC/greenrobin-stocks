# Authentication

This page covers logging in to Robinhood, the session file that lets later logins skip
approval, how a session is renewed, and the keys for the official Crypto Trading API, which
needs no login. Each `Client` or `AsyncClient` holds its own login, so two clients in one
process can log in as different users.

| You want to | Go to |
|---|---|
| Log in for the first time, with someone at the terminal | [Logging in](#logging-in) |
| Run a script or job that logs in without approval | [Logging in without approval](#logging-in-without-approval) |
| Keep a session alive between runs of a job | [Refreshing from a scheduled job](#refreshing-from-a-scheduled-job) |
| Act on `FullLoginRequiredError` or `RetryLaterError` | [When a renewal fails](#when-a-renewal-fails) |
| Trade crypto through Robinhood's official API | [Keys for the official Crypto Trading API](project:#crypto-api-keys) |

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
`refresh_token` are coroutines with the same parameters: await each one. The other examples on
this page show the `Client` calls.

Leave out `username` and `login` asks for it on the terminal; leave out `password` and it asks
for it without echoing what you type. On an `AsyncClient`, a prompt (the username, the
password or a verification code) waits in a worker thread, and Python can't stop a thread
reading the terminal. Cancelling `login` while a prompt waits, with `asyncio.timeout` or
Ctrl-C for example, takes effect only once the prompt returns: `login` waits until you answer
it or end standard input (Ctrl-D, or Ctrl-Z then Enter on Windows), then raises the
cancellation without asking another prompt or sending anything. For a login a time limit can
end, pass `username` and `password`, so it asks for neither; a login that Robinhood verifies
by a code still asks for the code.

### Approving the login in the app

When Robinhood asks to verify the login, approve it in the Robinhood app. While the login
waits, it logs this WARNING:

```text
Approve this login in the Robinhood app: waiting up to 120 s
```

With no logging configured, Python prints warnings to standard error, so you see it on the
terminal; [Logging](logging.md) says how to configure the library's records.

The login checks for your approval every 15 seconds. Once you approve, it logs
`App approval succeeded` at INFO, waits up to 120 seconds for Robinhood to complete the
verification, and sends the login again.

### Entering a code sent by SMS

When no approval comes within 120 seconds, the login switches the verification to SMS.
`force_sms` asks for SMS from the start:

```python
rh.login("<username>", "<password>", force_sms=True)
```

The login asks on the terminal for the code Robinhood sends (by email, when Robinhood sends it
that way). A code Robinhood rejects logs a WARNING, and the login asks again until the 60
seconds from its first prompt for the code run out.

### Checking the result

`login` returns `None`. Read the client's login state with `get_login_state`: its
`logged_in`, its `kind` (a `LoginKind`: `LoginKind.FULL` for a login with your password) and
its `session_file`.

```python
state = rh.get_login_state()
print(state.logged_in, state.kind, state.session_file)
```

A login that fails raises. Except for a `TypeError`, the client stays logged out with no
session file written:

- `TypeError` when `username`, `password` or `gr_token` isn't a `str` or `None`, or
  `force_sms` isn't a `bool`; the message names the argument. It is raised before anything
  else, so the client's login and the session file are as they were.
- `SessionUsernameMismatchError` when, with `store_session` on, the session file records
  another username than the one given, or none, such as a file `login_with_tokens` wrote; the
  file is left as it is.
  [Its entry](project:error-handling.md#sessionusernamemismatcherror) says what to do.
- `RequestRefusedError` when Robinhood refuses the login, such as for a wrong password; its
  `status` and `body` hold Robinhood's answer.
- `VerificationTimeoutError` when the verification isn't completed in time; its `step` names
  the step that ran out: `"challenge read"`, `"app approval"`, `"verification code"`,
  `"workflow completion"` or `"re-login"`.
- `UnexpectedResponseError` when Robinhood's answer is one the login can't use.
- `RetryLaterError` when Robinhood answers a request of the login 429 or 503.
- Another `RequestFailedError`, such as `RequestTimeoutError` or `ConnectionFailedError`, when
  another request of the login fails.
- `OSError` when, with `store_session` on, the session file, its lock file or their directory
  can't be read, created or locked; it is raised before Robinhood issues or rotates any token, as
  [When the file can't be used](#when-the-file-cant-be-used) says.
- `EOFError` when standard input ends while `login` asks for the username, the password or a
  code, as it does at once in a job with nothing on standard input.

`OSError` and `EOFError` are built-in and don't derive from `GreenrobinStocksError`;
[Built-in exceptions](project:error-handling.md#built-in-exceptions) describes them.

Every login whose arguments have the right types first ends the client's current login, so a
client that was logged in is logged out when a new login fails.

## The CAPTCHA token

Robinhood may ask a login for a CAPTCHA. Pass the CAPTCHA token as `gr_token`; the library
doesn't solve a CAPTCHA or fetch the token for you:

```python
rh.login("<username>", "<password>", gr_token="<captcha-token>")
```

Without `gr_token`, the login logs this WARNING and goes on:

```text
No CAPTCHA token given: Robinhood may refuse the login
```

When Robinhood refuses the login for its missing CAPTCHA, the login raises
`RequestRefusedError`, as for any refused login.

## Logging in without approval

### From the stored session

After a login, the client saves its session to the session file (see
[The session file](#the-session-file)). The next `login` on a client with the same session
settings reads that file first. When Robinhood accepts the stored access token, the client is
logged in from the stored session (`LoginKind.STORED_SESSION`), with no approval and nothing
asked on the terminal. So an unattended job logs in on its own once a person has logged in
once.

When Robinhood refuses the stored access token, or the file holds none, the login refreshes the
stored session and goes on to a full login only when that fails, as
[Refreshing a stored session at login](#refreshing-a-stored-session-at-login) describes. A file
that isn't a usable session is logged at INFO, without its content, and the login goes on to a
full login. When the request fails in another way, such as a timeout, the login raises and
keeps the file, so a passing failure doesn't leave a job at a password prompt.

After upgrading from greenrobin-stocks 3.4.16, `login` ignores the `robinhood*.pickle` file
that version stored its session in, so the first login is a full login, which may need your
approval in the app. Log in once yourself before an unattended job next runs. You can delete
the old file.

### Another account's file

The session file records the username of the full login that wrote it. A `login` given a
username raises `SessionUsernameMismatchError`, before it sends anything, when the file records
another username (ignoring case and leading or trailing spaces) or none, as a file
`login_with_tokens` wrote does. The client stays logged out and the file is left as it is. A
username typed at the prompt is checked the same way, and a full login checks the file again
just before it saves. A `login` given no username uses any file.

A client logged in with a username makes the same check when it renews its session: if
another client sharing the file has saved a pair there for another username, or for none, the
renewal raises `SessionUsernameMismatchError` before it sends anything and leaves the file and
the session as they were. A client logged in by `login_with_tokens` takes whatever pair the
file holds.

To avoid both, give each account's clients, and a client that calls `login_with_tokens`, their
own `session_name` or `session_dir`.

### From tokens you hold

`login_with_tokens` logs in from an access token, a refresh token or both, with the device
token they were issued with when you have it. It sends nothing and asks for nothing; Robinhood
first sees the tokens on the client's next request.

With storing on, the tokens replace whatever session the session file held. When that session
recorded a username, `login_with_tokens` logs a WARNING naming the file, and the clients logged
in with that username and sharing the file raise `SessionUsernameMismatchError` at their next
renewal.

```python
rh.login_with_tokens(
    access_token="<access-token>",
    refresh_token="<refresh-token>",
    device_token="<device-token>",
)
```

Given only a refresh token, the client is logged in with no access token yet. `token_type`,
`"Bearer"` by default, is sent before the access token in the `Authorization` header. Given
neither token, `login_with_tokens` raises `ValueError`; a token that isn't a `str` raises
`TypeError`. After a successful call, the client's `kind` is `LoginKind.TOKEN`, and a later
`login` given no username can reuse the stored tokens.

## The session file

Where the session file is, and whether there is one, are settings of the client, the same on
`Client` and `AsyncClient`:

```python
rh = greenrobin_stocks.Client(
    session_dir="<directory>",
    session_name="-work",
    store_session=True,
    expires_in=86400,
    scope="internal",
)
```

The [`Client`](project:#greenrobin_stocks.Client) reference states each of these settings:
its type, its default and the values it refuses.

**Warning:** choose a `session_dir` only you can write to. The library uses a session file
it finds there even when another user owns it, logging only a WARNING, so in a directory other
users can write to, such as `/tmp`, another user can plant a session file holding their own
tokens, and your calls, orders included, then act on their account.

The file is `<session_dir>/robinhood<session_name>.session.json`, so by default
`~/.tokens/robinhood.session.json`. A `session_name` holding `/`, `..` or the system's path
separator (`\` on Windows) would name a file elsewhere, so building the client with one raises
`ValueError`.

A `session_dir` starting with `~` or `~user` names that home directory, such as
`session_dir="~/robinhood"`; a `~` later in the path is kept as it is. Where it can't be expanded,
because there is no home directory or, on POSIX, no such user, building the client raises
`RuntimeError` before anything is written. A relative `session_dir` is taken from
the working directory when the client is built.

### Keeping it private

The file holds the account's access and refresh tokens, the device token, and the username of
the full login that wrote it. Anyone who reads it can act on the account as you. Never share
it, never copy it into a repository, and never commit it. Add two entries to your `.gitignore`:
`*.session.json`, and `.*.session.json.*.tmp`, the temporary file a save writes first. A save
cut off before it finished, by a power loss or a killed process, can leave that file beside the
session file, holding the tokens, until the next save removes it.

Every write leaves the file mode `0600`, readable and writable by you only. A directory the
library creates for it, such as `~/.tokens`, is mode `0700`; a directory that already exists
keeps its mode. A login from the stored session only reads the file, so a file you copied or
restored keeps its mode. Reading it checks it: when group or others can read the file, or it
isn't owned by the user the process runs as, the library logs a WARNING naming the file, which
of the two applies, and `chmod 600`, and still uses it. Make it yours and private yourself:

```bash
chmod 600 <directory>/robinhood.session.json
```

A file system that reports every file as readable by others, such as a FAT or SMB mount, gets
the WARNING on every load, and `chmod 600` may not take there: keep `session_dir` on a POSIX
file system instead.

On Windows, the file modes don't apply and loading checks nothing: the file relies on your user
profile being private to you, as your home directory is by default.

A `<session file>.lock` file beside the session file lets clients and processes that share the
file take turns. A login or renewal waits for its turn with no time limit.

### Storing off

With `store_session=False`, the client keeps its session in memory and leaves any session file
as it is, so every `login` is a full login.

### When the file can't be used

With storing on, a session file, lock file or directory that can't be read, created or locked
raises `OSError` before Robinhood issues or rotates any token: from `login`, which leaves the
client logged out and the file as it was; from `refresh_token()`; and from any call whose
session is due for renewal, which then isn't sent.

A `login` or `login_with_tokens` whose session can't be written, or a `login_with_tokens` that
can't read the file it would replace, doesn't raise: it logs a WARNING naming the file and the
reason, and the client stays logged in.

## Logging out

`logout` ends the client's login:

```python
rh.logout()
```

It sends nothing to Robinhood and revokes nothing there. It leaves the session file in place,
so a later `login` can still log in from it: to end the stored session too, delete the session
file. Calling `logout` on a client that isn't logged in raises `LoginRequiredError`.

## Why mfa_code is gone

greenrobin-stocks 3.4.16 took `mfa_code`, a one-time code from an authenticator app (TOTP).
Users of the upstream robin_stocks library report that Robinhood has dropped authenticator apps
and asks for app approval at every full login. greenrobin-stocks hasn't checked this against
Robinhood itself, but 4.0.0 removes the parameter: a `login` or `login_with_tokens` call that
passes `mfa_code=` raises `TypeError` before sending anything. Approve the login in the app or
enter the SMS code instead. The [migration guide](migrating.md) lists this removal with the
library's other changes.

## Refreshing a stored session at login

When Robinhood refuses the stored access token at `login`, or the stored session holds only a
refresh token, as a `login_with_tokens` call may store, the login refreshes the session first:
it sends Robinhood the file's refresh token and device token, with the client's `scope` and
`expires_in`, and asks for a new pair. When Robinhood answers with one, the client is logged in
from the stored session (`LoginKind.STORED_SESSION`), with no password, no approval and nothing
asked on the terminal, and the new pair is saved to the session file. When the session can't be
refreshed, the login goes on to a full login with your username and password, reusing the
file's device token.

A refresh rotates the pair: Robinhood gives a new access token and a new refresh token, and the
old refresh token stops working once it has been used. A client sends the refresh for one pair
at most once. If the call sending it is interrupted (a cancelled task, or Ctrl-C) before the
answer arrives, a later call sends the refresh again, and Robinhood refuses it if the first one
reached it.

## Renewal during use

A client logged in by `login` or `login_with_tokens` renews its session by itself while you use
it, with the same refresh, so a long-running job keeps working across token expiry. It renews:

- **Before a request.** Once the token is past the end of its `expires_in`, or within 60
  seconds of it, the next request first renews the session and is then sent with the new
  access token. A session whose `expires_in` is 60 seconds or less renews before every request,
  and a session with no access token yet renews before its first request.
- **On a 401.** When Robinhood answers a request `401`, the client sends the request once more
  with the renewed session, renewing it first unless it was renewed after the request went out.
  A second `401` raises `RequestRefusedError` with `status` 401. When the renewal a `401`
  starts fails, the call raises as [When a renewal fails](#when-a-renewal-fails) says, and the
  next request renews the session before it is sent instead of sending the token Robinhood
  refused; while the client waits after a 429 or 503, that request raises `RetryLaterError`
  without sending anything. A session that records no `expires_in`, such as one from
  `login_with_tokens`, renews only this way until its first renewal records one.

Renewal never logs in with a password and never asks for anything. On an `AsyncClient`, it
never blocks the event loop.

### When a renewal fails

| The refresh | A call during use | `login` |
|---|---|---|
| Is refused, or its answer holds no new pair, or its answer is lost once sent (a timeout or a broken connection); or the session has no refresh token or no device token | Raises `FullLoginRequiredError` | Goes on to a full login |
| Is answered 429 or 503 | Raises `RetryLaterError` | Raises `RetryLaterError` |
| Can't connect: the connection is refused, the host name doesn't resolve, or it times out before connecting | Raises `ConnectionFailedError` or `RequestTimeoutError` | Raises the same |

`FullLoginRequiredError` means only a full login will do: call `login()`, which may need your
approval in the app. An unattended job that gets it should alert a person, who runs `login()`
and approves it. A refresh whose answer was lost isn't sent again, since Robinhood may already
have rotated the pair. Until a `login()` succeeds, or another client sharing the session file
saves a new pair there, each call that needs the session raises `FullLoginRequiredError`
without sending anything.

`RetryLaterError` means Robinhood didn't act on the refresh, and the session and its file are
unchanged. The client then waits before it sends that session's refresh again: as long as the
answer's Retry-After header asks but at least 60 seconds and at most 900 seconds (15 minutes),
or 60 seconds when it gives none.
Each call in the wait that needs a renewal, the next call after a `401` among them, raises
`RetryLaterError`, with `retry_after` the time left, and sends no refresh. The wait ends early when the session changes. `refresh_token()` and
`login()` don't wait.

`ConnectionFailedError` or `RequestTimeoutError` from a refresh that couldn't connect means
nothing was sent, so the session and its file are unchanged, and the next call sends the
refresh again.

A call during use whose renewal fails isn't sent, except after a keep-alive refresh whose token
still works, as [Keeping a session alive](#keeping-a-session-alive) says.

## Sharing one session file

Any number of processes, threads, clients and coroutines logged in to one account may share one
session file: give each client the same `session_dir` and `session_name`, with
`store_session` on. When the session needs renewing, one of them renews it and saves the new
pair, and the others pick that pair up from the file, so the pair rotates once however many
share it.

On an NFS mount, processes on different machines take turns only through the NFS server's
locking, so the server must support locking. A mount with the NFS option `local_lock=flock` or
`local_lock=all` keeps the turns to one machine; there, give each machine its own session, as
the warning below says.

A client logged in with a username takes from the file only a pair saved for that username:
any other pair makes its next renewal raise `SessionUsernameMismatchError`, as
[Another account's file](#another-accounts-file) says.

**Warning:** a copy of the session file is not shared. A copy on another machine, in a backup
or in a synced home directory is a second session holding the same pair: renewing one copy
retires the other's pair, and the other's next renewal raises `FullLoginRequiredError`. Give
each machine its own session, with its own login. A client with `store_session=False` keeps its
session in memory, renews it for itself and shares it with no one.

When a renewal can't write the file after Robinhood has rotated the pair (a full disk, a file
the process may not write), the renewing client goes on with the new pair and logs a WARNING
naming the session file and the reason. The file still holds the old pair, so the other clients
sharing it need a full login: their next renewal raises `FullLoginRequiredError`.

## Refreshing from a scheduled job

A client renews its session only when it makes a call, so a session nobody uses for longer than
the session lasts expires. To keep it alive, run a short script on a schedule (a cron entry, a
systemd timer or the Windows Task Scheduler) that logs in from the session file and calls
`refresh_token()`.

Log in once yourself before you schedule the job. With no usable session in the file, `login()`
goes on to a full login, which asks on the terminal for your username and password, and a job
with no one at the terminal can't complete it: the job's `login()` raises `EOFError`. When that
happens, run `login()` yourself again to give the job a session.

```python
import greenrobin_stocks

with greenrobin_stocks.Client() as rh:
    rh.login()
    rh.refresh_token()
```

On an `AsyncClient`, the script is the same with `async with` and both calls awaited. The
client uses the default session settings, so it reads the same session file as your other
clients that use them.

Run the job more often than the session lasts. Robinhood doesn't say how long that is; the
token lifetime a login asks for by default is 24 hours. Run it more often if your sessions end
sooner.

`refresh_token()` renews the session once and saves the new pair to the session file, however
many clients and processes share it; when another of them received a new pair from Robinhood
after the call started, the call takes that pair and sends nothing. It returns `None`. Each
renewal rotates the pair, so a copy of the session file elsewhere stops working: its refresh
token at once, its access token within minutes.

What it raises, and what to do:

- `FullLoginRequiredError`: the session can't be renewed. Alert a person, who runs `login()`.
- `RetryLaterError`: Robinhood didn't act on the refresh. Run the job again later.
- `ConnectionFailedError` or `RequestTimeoutError`: the refresh couldn't connect, so nothing
  was sent. Run the job again later. `login()` raises them too, for its own requests.

## Keeping a session alive

A client also renews its session once the session is older than the client's keep-alive age,
`keep_alive_age`, in seconds, counted from when its pair was issued. Every renewal restarts the
count. The next call that needs the session first renews it, then goes ahead with the new
access token, so a script that runs every few days starts each run with a fresh session.

The default age is 24 hours (`86400` seconds), the token lifetime a login asks for by default
(`expires_in`). Robinhood doesn't say how long a session lasts: if your sessions end sooner,
choose a shorter age. Set it when you build the client, on `Client` and `AsyncClient` alike, as
a positive number of seconds; `keep_alive_age=None` turns the keep-alive off, so the client
renews only near expiry and on a 401:

```python
import greenrobin_stocks

hourly = greenrobin_stocks.Client(keep_alive_age=3600)
no_keep_alive = greenrobin_stocks.Client(keep_alive_age=None)
```

The keep-alive runs no timer and no thread: a session nobody uses gets no keep-alive however old
it grows, so keep such a session alive with the scheduled `refresh_token()` of
[Refreshing from a scheduled job](#refreshing-from-a-scheduled-job). `login()` never renews a
session for its age; the first call after it does.

A session of unknown age, such as one from a token login (`login_with_tokens`) or from the
session file a token login stored, gets no keep-alive until its first renewal records when its
pair was issued.

When a keep-alive refresh is answered 429 or 503, or can't connect, the session is unchanged:

- **The access token is not within 60 seconds of expiry.** The call goes ahead with that token,
  and the client logs a WARNING naming the status or the connection failure. It tries the
  keep-alive again after the wait [Renewal during use](#renewal-during-use) describes, or after
  60 seconds following a connection failure, or sooner when the session changes. A call in that
  wait that needs a renewal raises `RetryLaterError` after a 429 or 503, and sends the refresh
  after a connection failure.
- **The access token is within 60 seconds of expiry, or past it.** The call raises
  `RetryLaterError`, or `ConnectionFailedError` or `RequestTimeoutError` when the refresh can't
  connect, and its own request isn't sent.

Any other failure raises `FullLoginRequiredError`, as any renewal does.

(crypto-api-keys)=

## Keys for the official Crypto Trading API

Robinhood's official Crypto Trading API is a second way to read crypto data and place crypto
orders. Its methods are the ones whose names hold `crypto_api`, such as
`get_crypto_api_account` and `order_crypto_api_limit`, on `Client` and `AsyncClient` alike.
They need no login: each request is signed with an API key and an Ed25519 private key that you
create. The other crypto methods, such as `order_crypto`, use the login session instead.

For an endpoint the library doesn't wrap, such as v2's orders and prices, `get_crypto_api_raw`
and `post_crypto_api_raw` send a signed request to any official API path and return the decoded
JSON, and `sign_crypto_api_request` signs a request you send yourself. `post_crypto_api_raw` can
place or cancel a real order; there is no sandbox. [Examples](project:#raw-crypto-api-requests)
shows the GET and the signing method.

Place small orders first; [Limitations](project:limitations.md#the-official-crypto-trading-api)
says which of these calls are not yet proven.

### Creating the keys

The API credential is made in your crypto account's settings, so a crypto account comes first.
If you have none, the app may ask you to sign its Crypto Customer Agreement when you start your
first crypto buy.

The snippet below saves a file holding the private key. Before running it, add two entries to
your `.gitignore`: `*.crypto-api-keys.json`, and `.*.crypto-api-keys.json.*.tmp`, the temporary
file a save writes first, which a crash can leave holding the key.

The snippet makes the key pair with PyNaCl, which this library installs, and prints only the
public key. When it asks for the API key, open your
[crypto account settings](https://robinhood.com/account/crypto) on Robinhood's website, create
an API credential with that public key, and paste the API key Robinhood shows. The snippet then
saves both keys and makes a first read. Running it again with the default path replaces the
saved file and loses the earlier pair's private key: copy the earlier file somewhere safe
first, or pass `path=` to `save_crypto_api_keys` for a second pair.

```python
import base64

import nacl.signing

import greenrobin_stocks

private_key = nacl.signing.SigningKey.generate()
print("Public key:", base64.b64encode(private_key.verify_key.encode()).decode())
api_key = input("API key: ").strip()

with greenrobin_stocks.Client() as rh:
    rh.set_crypto_api_keys(api_key, base64.b64encode(private_key.encode()).decode())
    rh.save_crypto_api_keys()
    print("Keys saved.")
    rh.get_crypto_api_account()
    print("Keys accepted.")
```

If the snippet stops before it prints that the keys were saved, the private key is gone while
the public key may be registered: delete that credential in the crypto account settings and
run the snippet again.

If the first read raises `CryptoApiKeysRefusedError`:

1. Check the machine's clock ([Errors](#errors)).
2. If the clock is right, make the read once more, from the saved keys: on a new `Client`,
   call `load_crypto_api_keys()`, then `get_crypto_api_account()`. Don't run the snippet again
   for this: it would replace the saved file.
3. If it is refused again, delete the credential and the [keys file](#the-keys-file), and run
   the snippet again.

### Giving the keys to a client

A later run loads the saved keys, passing `load_crypto_api_keys` the same `path=` for a pair
saved to another file:

```python
rh = greenrobin_stocks.Client()
rh.load_crypto_api_keys()
```

For a key pair made elsewhere, give both keys to `set_crypto_api_keys`, reading the private
key with `getpass.getpass` so it isn't written into the script or shown, then save them with
`save_crypto_api_keys`. The private key must be the base64 of a 32-byte Ed25519 seed; a 64-byte
private key, which some libraries export as the seed and the public key together, is refused.

A client holds its keys alone; no other client sees them.

### The keys file

`save_crypto_api_keys` writes `<session_dir>/robinhood<session_name>.crypto-api-keys.json`, beside
the session file, so by default `robinhood.crypto-api-keys.json` in `~/.tokens`. Pass `path=` to
save or load another file. A `path` starting with `~` or `~user` names that home directory; one that
can't be expanded makes the call raise `RuntimeError` before anything is read or written (no home
directory, or on POSIX an unknown user). A relative `path` is taken from the working directory when
the method is called. A file whose name doesn't end in `.crypto-api-keys.json` falls outside the two
`.gitignore` entries above: add its own two before saving it, such as `keys.json` and
`.keys.json.*.tmp` for a file named `keys.json`.

The file holds the private key, which lets anyone who reads it trade crypto on your account.
Never share it, never copy it into a repository, and never commit it. It is written as the
session file is: on POSIX, mode `0600` after every write; on Windows, the file modes don't
apply. Loading checks it as a login checks the session file: on POSIX, a file group or others
can read, or one you don't own, logs a WARNING naming it and `chmod 600`, and still loads, so
make a copied or restored file private yourself.

### Errors

A `crypto_api` call on a client with no keys raises `CryptoApiKeysMissingError` and sends
nothing. A 401 is taken as Robinhood refusing the keys or the signature (the signature carries a
timestamp from the machine's clock), and the call raises `CryptoApiKeysRefusedError`;
[Error handling](project:error-handling.md) describes both.

## Log records

The login, the session file and renewal log these records, each from the logger named after
its module: `greenrobin_stocks.` followed by the module the table gives.
[Logging](logging.md) says how to see them. None
holds a token, a password, a verification code, a username, an id, a response body or the
session file's content. A `%s` or `%g` is the value the record names.

| Level | Module | Message | When |
|---|---|---|---|
| WARNING | `_sessions.verification` | `Approve this login in the Robinhood app: waiting up to %g s` | Robinhood asks to verify a full login and the login waits for your approval in the app; the wait in seconds |
| INFO | `_sessions.verification` | `App approval succeeded` | You approved the login in the app |
| INFO | `_sessions.verification` | `No app approval within %g s: switching the verification to SMS` | No approval came within the wait; the wait in seconds |
| WARNING | `_sessions.verification` | `Robinhood rejected the %s verification code` | Robinhood rejected a code typed at the prompt, which the login then asks for again; how the code was sent, by SMS or email |
| WARNING | `_sessions.login` | `No CAPTCHA token given: Robinhood may refuse the login` | A full login posts without `gr_token` |
| WARNING | `_sessions.login` | `The session could not be saved to %s (%s); the client is logged in` | With storing on, a login's session file can't be locked, read or written, the client staying logged in; the file and the reason |
| WARNING | `_sessions.login` | `login_with_tokens replaced the session file %s, which recorded a username: the clients logged in with that username and sharing the file raise SessionUsernameMismatchError at their next renewal` | `login_with_tokens` replaced a session file a full login wrote; the file |
| INFO | `_sessions.store` | `The stored session in %s can't be used` | A session file read at a login or a renewal isn't a usable session; the file |
| WARNING | `_core.files` | `%s is %s, so others may read what it holds: make it yours and run chmod 600 on it` | On POSIX, the session file or the keys file loaded is readable by group or others, or not owned by the user the process runs as; the file and which of the two applies |
| INFO | `_sessions.renewal` | `The session was renewed (%s): Robinhood rotated the pair` | A renewal gave the client Robinhood's new pair; what renewed it, such as `before_request` or `refresh_token` |
| INFO | `_sessions.renewal` | `The session was renewed (%s) from the pair another sharer saved in %s` | A renewal took the pair another client sharing the file saved there, sending nothing; what renewed it and the file |
| WARNING | `_sessions.renewal` | `The renewed session could not be saved to %s (%s); this client goes on with it, and other sharers of the file will need a full login` | A renewal can't write the pair Robinhood rotated to; the file and the reason |
| WARNING | `_sessions.renewal` | `The keep-alive renewal failed (%s); the request goes ahead with the current access token, and the keep-alive tries the renewal again in %g seconds` | A keep-alive refresh was answered 429 or 503, or couldn't connect, while the access token still works; the status or the connection failure, and the wait in seconds |
