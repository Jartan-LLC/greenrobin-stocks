"""The private core that ``Client`` and ``AsyncClient`` are built on.

It imports httpx2 and its transport httpcore2, the standard library and its own submodules
only, no other ``greenrobin_stocks`` module. Every name the slots use is imported from here,
except the decode scope, which ``_request``'s answer decode and ``_models``' number kind import
from ``_core.decode_scope``, and ``replace_whole``, which the CSV export and the document
downloads import from ``_core.files``. The package root imports ``set_public_module`` from
``_core.seam``.

Each client method is written once, as a routine: a generator that yields effects (send a
request, wait, run a blocking call, take a named lock) through the sub-routines ``send``,
``wait``, ``blocking`` and ``lock``, and returns the method's result. ``Client`` runs it on
the blocking driver and ``AsyncClient`` on the awaiting one. A routine sees only the
``ClientState`` it is given. Its ``finally`` blocks must yield no effect: a cancellation or
``KeyboardInterrupt`` closes the routine, and an effect yielded while it closes raises
``RuntimeError`` in place of the interrupt and skips the rest of that ``finally``.

A routine whose results arrive over time, such as a stream of updates, keeps a WebSocket
open across several routines, each run by the same driver: an opening routine
(``open_connection``) returns a ``Connection``, and each later routine waits for its next
message (``receive_message``, bounded on the client's clock), sends one
(``send_message``) or closes it (``close_connection``). ``Client`` runs each step blocking
in the calling thread and ``AsyncClient`` awaits it in the calling task; the caller holds
the connection between steps. ``Connection.stop`` from another thread (``Client``) or task
(``AsyncClient``) ends a pending wait with no message. A wait or a send never closes the
connection: the holder closes it, through ``close_stream_sync`` or ``close_stream_async``,
which also drop it from the state's open stream connections. The driver records each
connection an open effect returns among those connections before the routine resumes with
it, so the client's close ends it whatever ends the run, best effort: a cancellation or
``KeyboardInterrupt`` landing inside the connection's construction, or before the driver
records it, leaves it unrecorded.

Concurrency: one ``Client`` may be used from several threads at once, so its state must
tolerate concurrent method calls. ``ClientState`` changes a header in one step under its lock,
hands out headers as one snapshot, and changes the login flag (``set_logged_in``) and the
clock (``set_clock``) each by one assignment in its own method, and records each open stream
connection (``add_stream``, ``keep_stream``, ``remove_stream``, ``open_streams``), each
upgrade in flight (``begin_upgrade``, ``end_upgrade``) and the closed mark
(``mark_closed``, never cleared) in one step under its lock.
Every slot's own state class must hold to the same rule: no read-modify-write of shared state
outside a lock; an idempotent cache fill is allowed.
"""

from greenrobin_stocks._core.client import (
    AsyncCore,
    SyncCore,
    close_stream_async,
    close_stream_sync,
    requires_login,
)
from greenrobin_stocks._core.clock import Clock, SystemClock
from greenrobin_stocks._core.connection import (
    MAX_MESSAGE_BYTES,
    SWITCHING_PROTOCOLS,
    AsyncConnection,
    Connection,
    Quiet,
    Received,
    SyncConnection,
    closed_over_bound,
)
from greenrobin_stocks._core.drivers import run_async, run_sync
from greenrobin_stocks._core.effects import (
    BlockingEffect,
    CloseEffect,
    Effect,
    LockEffect,
    LockHandle,
    MessageEffect,
    OpenEffect,
    ReceiveEffect,
    Routine,
    SendEffect,
    WaitEffect,
    blocking,
    close_connection,
    lock,
    open_connection,
    receive_message,
    send,
    send_message,
    wait,
)
from greenrobin_stocks._core.errors import (
    REPORT_ANSWER,
    REPORT_BUG,
    GreenrobinStocksError,
    LoginRequiredError,
    RemovedNameError,
)
from greenrobin_stocks._core.files import make_private_dirs, read_private, write_private
from greenrobin_stocks._core.headers import DEFAULT_HEADERS
from greenrobin_stocks._core.marker import OMITTED
from greenrobin_stocks._core.removed import REMOVED_NAMES
from greenrobin_stocks._core.seam import check_exports, check_members
from greenrobin_stocks._core.state import (
    ClientState,
    new_async_state,
    new_sync_state,
)

__all__ = [
    "DEFAULT_HEADERS",
    "MAX_MESSAGE_BYTES",
    "OMITTED",
    "REMOVED_NAMES",
    "REPORT_ANSWER",
    "REPORT_BUG",
    "SWITCHING_PROTOCOLS",
    "AsyncConnection",
    "AsyncCore",
    "BlockingEffect",
    "ClientState",
    "Clock",
    "CloseEffect",
    "Connection",
    "Effect",
    "GreenrobinStocksError",
    "LockEffect",
    "LockHandle",
    "LoginRequiredError",
    "MessageEffect",
    "OpenEffect",
    "Quiet",
    "ReceiveEffect",
    "Received",
    "RemovedNameError",
    "Routine",
    "SendEffect",
    "SyncConnection",
    "SyncCore",
    "SystemClock",
    "WaitEffect",
    "blocking",
    "check_exports",
    "check_members",
    "close_connection",
    "close_stream_async",
    "close_stream_sync",
    "closed_over_bound",
    "lock",
    "make_private_dirs",
    "new_async_state",
    "new_sync_state",
    "open_connection",
    "read_private",
    "receive_message",
    "requires_login",
    "run_async",
    "run_sync",
    "send",
    "send_message",
    "wait",
    "write_private",
]
