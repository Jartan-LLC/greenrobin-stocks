"""A WebSocket server on the loopback interface, and the transport route that reaches it.

``LoopbackServer`` listens on ``127.0.0.1`` at a port the OS picks, in daemon threads, and
speaks the server side of a WebSocket with ``wsproto``: it counts each upgrade request,
answers it with 101 (or holds the answer until ``answer_upgrades`` is set), sends the
handshake messages Robinhood sends (unless ``handshake`` is false) and records what each
connection's client did: the close code it sent, and the end of its socket.

``route`` patches httpx2's default transports so a request to the stream's address goes to
the server through httpx2's own transport, with its URL rewritten to the loopback port, and
every other request to ``fallback`` (the suite mock in a test, ``answer_reads`` in a child
process). So a client's own httpx2 client and a caller-built one, both on the default
transport, reach a real socket that their close or a connection's close acts on. The
originals are read at this module's import, before the suite's autouse fixture patches
them.

``logged_in`` marks a client logged in with the harness's synthetic header, and
``SCRIPT_HEAD`` is the start of a child process's script: it routes to a new server and
builds a logged-in client.
"""

import contextlib
import socket
import sys
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import cast

import httpx2
from wsproto import ConnectionType, WSConnection
from wsproto.events import AcceptConnection, CloseConnection, Request, TextMessage

from greenrobin_stocks import AsyncClient, Client
from greenrobin_stocks._streaming import protocol
from tests.harness import SYNTHETIC_AUTHORIZATION
from tests.streaming import messages

# A failing case's own limit on any wait, in real seconds, never reached when it passes.
LIMIT = 10.0

_SYNC_SEND = httpx2.HTTPTransport.handle_request
_ASYNC_SEND = httpx2.AsyncHTTPTransport.handle_async_request
assert _SYNC_SEND.__module__.startswith("httpx2"), "imported after the transport was patched"

_STREAM = httpx2.URL(protocol.STREAM_URL)


@dataclass
class Peer:
    """What one connection's client did: its close frame's code, and its socket's end."""

    close_code: int | None = None
    closed: threading.Event = field(default_factory=threading.Event)
    ended: threading.Event = field(default_factory=threading.Event)


class LoopbackServer:
    """A WebSocket server on ``127.0.0.1``; ``close`` stops listening."""

    def __init__(self, *, handshake: bool = True) -> None:
        """Listen at once; answer every upgrade at once unless ``answer_upgrades`` is cleared."""
        self.handshake = handshake
        self.answer_upgrades = threading.Event()
        self.answer_upgrades.set()
        self.upgrade_seen = threading.Event()
        self.upgrades = 0
        self.peers: list[Peer] = []
        self._listener = socket.create_server(("127.0.0.1", 0))
        self.port: int = self._listener.getsockname()[1]
        threading.Thread(target=self._accept, name="loopback-accept", daemon=True).start()

    def close(self) -> None:
        """Stop accepting connections."""
        self._listener.close()

    def peer(self, index: int = 0) -> Peer:
        """The ``index``-th connection to upgrade, waiting for it."""
        until(lambda: len(self.peers) > index)
        return self.peers[index]

    def _accept(self) -> None:
        while True:
            try:
                sock, _ = self._listener.accept()
            except OSError:
                return
            threading.Thread(
                target=self._serve, args=(sock,), name="loopback-serve", daemon=True
            ).start()

    def _serve(self, sock: socket.socket) -> None:
        ws = WSConnection(ConnectionType.SERVER)
        peer: Peer | None = None
        with sock:
            while True:
                try:
                    data = sock.recv(65536)
                except OSError:
                    data = b""
                if not data:
                    if peer is not None:
                        peer.ended.set()
                    return
                ws.receive_data(data)
                for event in ws.events():
                    if isinstance(event, Request):
                        peer = self._upgrade(sock, ws, event)
                    elif isinstance(event, CloseConnection) and peer is not None:
                        peer.close_code = event.code
                        peer.closed.set()
                        _send(sock, ws.send(event.response()))

    def _upgrade(self, sock: socket.socket, ws: WSConnection, event: Request) -> Peer:
        self.upgrades += 1
        self.upgrade_seen.set()
        if not self.answer_upgrades.wait(LIMIT):
            raise AssertionError("a held upgrade was never answered")
        _send(sock, ws.send(AcceptConnection(subprotocol=event.subprotocols[0])))
        peer = Peer()
        self.peers.append(peer)
        if self.handshake:
            for text in messages.HANDSHAKE:
                _send(sock, ws.send(TextMessage(data=text)))
        return peer


def _send(sock: socket.socket, data: bytes) -> None:
    # The client may have gone away already, even while its upgrade was held: the
    # connection's next recv then sees its end, and its thread returns.
    with contextlib.suppress(OSError):
        sock.sendall(data)


SyncFallback = Callable[[httpx2.Request], httpx2.Response]


def _to_loopback(server: LoopbackServer, request: httpx2.Request) -> bool:
    if request.url.copy_with(query=None) != _STREAM:
        return False
    request.url = request.url.copy_with(scheme="http", host="127.0.0.1", port=server.port)
    return True


def route(server: LoopbackServer, fallback: SyncFallback) -> Callable[[], None]:
    """Patch httpx2's default transports: the stream to ``server``, the rest to ``fallback``.

    Returns:
        A function that restores the transports as they were before.
    """
    before = (httpx2.HTTPTransport.handle_request, httpx2.AsyncHTTPTransport.handle_async_request)

    def handle_request(self: httpx2.HTTPTransport, request: httpx2.Request) -> httpx2.Response:
        if _to_loopback(server, request):
            return _SYNC_SEND(self, request)
        return fallback(request)

    async def handle_async_request(
        self: httpx2.AsyncHTTPTransport, request: httpx2.Request
    ) -> httpx2.Response:
        if _to_loopback(server, request):
            return await _ASYNC_SEND(self, request)
        await request.aread()
        return fallback(request)

    httpx2.HTTPTransport.handle_request = handle_request
    httpx2.AsyncHTTPTransport.handle_async_request = handle_async_request

    def restore() -> None:
        httpx2.HTTPTransport.handle_request, httpx2.AsyncHTTPTransport.handle_async_request = before

    return restore


def answer_reads(request: httpx2.Request) -> httpx2.Response:
    """Answer the opening's lookup and token read for ``messages.SYMBOLS``; 404 otherwise."""
    url = str(request.url.copy_with(query=None))
    if url == messages.QUOTES_URL:
        return httpx2.Response(200, json=messages.quotes_answer(messages.SYMBOLS))
    if url == messages.TOKEN_URL:
        return httpx2.Response(200, json=messages.token_answer())
    return httpx2.Response(404)


def logged_in(client: Client | AsyncClient) -> None:
    """Mark ``client`` logged in, with the harness's synthetic ``Authorization`` header."""
    state = client._state
    state.set_logged_in(True)
    state.set_header("Authorization", SYNTHETIC_AUTHORIZATION)


def waiting_in(thread: threading.Thread, function: Callable[..., object]) -> bool:
    """Whether ``thread`` is blocked in a wait (an event's or a condition's) under ``function``."""
    frame = sys._current_frames().get(cast("int", thread.ident))
    waits = {threading.Event.wait.__code__, threading.Condition.wait.__code__}
    in_wait = False
    while frame is not None:
        in_wait = in_wait or frame.f_code in waits
        if in_wait and frame.f_code is function.__code__:
            return True
        frame = frame.f_back
    return False


def until(condition: Callable[[], bool]) -> None:
    """Return once ``condition`` holds, polling; fail after ``LIMIT`` seconds."""
    deadline = time.monotonic() + LIMIT
    while not condition():
        if time.monotonic() > deadline:
            raise AssertionError("the condition never held")
        time.sleep(0.005)


SCRIPT_HEAD = """
import sys, threading
from greenrobin_stocks import Client
from tests.streaming import loopback
server = loopback.LoopbackServer()
loopback.route(server, loopback.answer_reads)
client = Client()
loopback.logged_in(client)
"""
