"""The loopback server ends a connection whose client went away while its upgrade was held.

A client that closes while the server holds its upgrade answer leaves the server's sends to
a socket the client reset. The connection's thread must end without raising: in a child
process, an exception escaping a daemon thread writes its traceback to ``stderr``, which can
race the interpreter's shutdown and abort the child.
"""

import socket
import struct
import threading

import pytest
from wsproto import ConnectionType, WSConnection
from wsproto.events import Request

from tests.streaming.loopback import LIMIT, LoopbackServer

pytestmark = pytest.mark.unit


def test_a_client_gone_while_its_upgrade_is_held_ends_the_connection_thread_quietly(
    monkeypatch: pytest.MonkeyPatch,
):
    raised: list[BaseException | None] = []

    def record(args: threading.ExceptHookArgs) -> None:
        raised.append(args.exc_value)

    monkeypatch.setattr(threading, "excepthook", record)
    server = LoopbackServer()
    server.answer_upgrades.clear()
    before = set(threading.enumerate())
    client = socket.create_connection(("127.0.0.1", server.port), timeout=LIMIT)
    # Linger 0: the close resets the connection, so the server's next send fails at once.
    client.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("ii", 1, 0))
    upgrade = Request(host="127.0.0.1", target="/", subprotocols=["any"])
    client.sendall(WSConnection(ConnectionType.CLIENT).send(upgrade))
    assert server.upgrade_seen.wait(LIMIT)
    (serving,) = (t for t in set(threading.enumerate()) - before if t.name == "loopback-serve")

    client.close()
    server.answer_upgrades.set()
    serving.join(LIMIT)
    server.close()

    assert not serving.is_alive()
    assert raised == []
