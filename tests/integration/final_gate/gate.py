"""The final-gate tool's approval gate: the one place a request that isn't a read leaves its client.

Every request the tool's client sends goes through ``Gate.check`` before the network. A GET and the
session's refresh-token request pass; a token request with any other grant, a password login's
included, is refused in every window, before an approval screen could show it. Any other request
passes only inside a window the tool opens for it: ``armed`` lets out up to ``approvals`` distinct
requests of the step (an order, a transfer or a watchlist write; one by default), each shown on its
own approval screen and sent only on the typed approval word (with its identical resend after a 401
when the step allows it: only the watchlist writes do; every money request is sent once). A step
whose request carries a signature stamped when it was built passes a restamp, which signs it again
right after the approval word, so the owner's wait doesn't age the timestamp; the approved method,
URL and body are those the screen showed. ``cancelling`` passes the cancel of one order this run
placed, and ``refusing`` refuses every order request, for the no-crypto-account check (#90) and for
the refresh after a real 401, whose read and refresh are the only requests it lets out. Outside a
window every other request is refused. A decline or a refusal raises the gate's own exception, which
is neither a library nor an httpx2 error, so it leaves the order method unchanged with nothing sent.
"""

import io
import json
import sys
from collections.abc import Callable, Generator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Final, TextIO, cast

import httpx2

from greenrobin_stocks._sessions.wire import TOKEN_URL
from tests.integration.final_gate.output import Screen, request_screen

if sys.platform != "win32":
    import termios

APPROVAL_WORD: Final = "approve"
UNCLEARABLE: Final = (
    "this terminal can't drop input typed before an approval screen; run the tool on Linux or macOS"
)

Handler = Callable[[httpx2.Request], httpx2.Response]


class Declined(Exception):  # noqa: N818 -- an answer
    """The owner answered the approval screen with anything but the approval word."""

    def __init__(self) -> None:
        """Hold fixed text only, nothing of the request."""
        super().__init__("the owner declined the order; nothing was sent")


class UnclearableTerminal(Exception):  # noqa: N818 -- the gate's refusal to ask, before any screen
    """The owner's terminal can't drop input typed ahead, so the gate shows no approval screen."""


class Refused(Exception):  # noqa: N818 -- an answer
    """The gate refused a request it wasn't armed for."""

    def __init__(self) -> None:
        """Hold fixed text only, nothing of the request."""
        super().__init__("the gate refused a request it was not armed for; nothing was sent")


_Sent = tuple[str, str, bytes]


@dataclass
class Armed:
    """An approval window: its screen, whether the resend passes, and the requests approved.

    ``approved`` stays ``None`` until the owner types the approval word and ``restamp``, when
    given, has run without raising, so a step interrupted while it is ``None`` sent no order
    request; it then holds the first request approved, and ``given`` every one. ``on_approve``
    runs at each approval, before that request is let out.
    """

    screen: Screen
    resend: bool
    on_approve: Callable[[], None] | None = None
    restamp: Callable[[httpx2.Request], None] | None = None
    approvals: int = 1
    given: list[_Sent] = field(default_factory=list[_Sent])

    @property
    def approved(self) -> _Sent | None:
        """The first request approved, or ``None`` before any."""
        return self.given[0] if self.given else None


def window_approved(window: Armed | None) -> bool:
    """Whether ``window`` let a request out: from then on what it guards may have been sent.

    ``None`` is a window that was never opened, as when the step raised before ``with`` bound it.
    """
    return window is not None and window.approved is not None


@dataclass(frozen=True)
class _Cancelling:
    order_id: str


class _Refusing:
    """Holds the gate's one window open, so no order or cancel window opens inside it."""


_TOKEN: Final = httpx2.URL(TOKEN_URL)


def _is_token_request(request: httpx2.Request) -> bool:
    return (request.url.host, request.url.path) == (_TOKEN.host, _TOKEN.path)


def _is_refresh(request: httpx2.Request) -> bool:
    if request.method != "POST" or str(request.url) != TOKEN_URL:
        return False
    try:
        body: object = json.loads(request.content)
    except ValueError:
        return False
    if not isinstance(body, dict):
        return False
    return cast("dict[str, object]", body).get("grant_type") == "refresh_token"


_CANCEL_HOSTS: Final = frozenset(
    {
        "api.robinhood.com",  # stock and option orders
        "nummus.robinhood.com",  # crypto orders
        "trading.robinhood.com",  # the official Crypto Trading API's orders
    }
)


def _is_cancel_of(request: httpx2.Request, order_id: str) -> bool:
    return (
        request.method == "POST"
        and request.url.host in _CANCEL_HOSTS
        and request.url.path.endswith(f"/{order_id}/cancel/")
    )


def _sent(request: httpx2.Request) -> _Sent:
    return request.method, str(request.url), request.content


class Gate:
    """Lets out reads and, one window at a time, the requests the tool's current step needs."""

    def __init__(self, stdin: TextIO, stdout: TextIO) -> None:
        """Read the owner's answers from ``stdin`` and show approval screens on ``stdout``."""
        self._stdin = stdin
        self._stdout = stdout
        self._window: Armed | _Cancelling | _Refusing | None = None

    @property
    def stdin(self) -> TextIO:
        """The owner's input, which the approval answers are read from."""
        return self._stdin

    @property
    def stdout(self) -> TextIO:
        """The owner's screen, which the approval screens are written to."""
        return self._stdout

    def check(self, request: httpx2.Request) -> None:
        """Pass ``request``, or raise before anything is sent.

        Args:
            request: The request the client is about to send.

        Raises:
            Declined: The approval screen was answered with anything but the approval word.
            Refused: The request isn't one the current window lets out, or is a token request
                other than the session's refresh, whatever the window.
        """
        request.read()
        if request.method == "GET" or _is_refresh(request):
            return
        if _is_token_request(request):
            raise Refused
        window = self._window
        if isinstance(window, Armed):
            self._check_armed(window, request)
            return
        if isinstance(window, _Cancelling) and _is_cancel_of(request, window.order_id):
            return
        raise Refused

    def _check_armed(self, window: Armed, request: httpx2.Request) -> None:
        if _sent(request) in window.given:
            if not window.resend:
                raise Refused
            return
        if len(window.given) >= window.approvals:
            raise Refused
        if not self.ask(request_screen(request, window.screen)):
            raise Declined
        shown = _sent(request)
        if window.restamp is not None:
            window.restamp(request)
            if _sent(request) != shown:
                msg = "a restamp changed the request's method, URL or body, which were approved"
                raise ValueError(msg)
        window.given.append(shown)
        if window.on_approve is not None:
            window.on_approve()

    def ask(self, lines: Sequence[str]) -> bool:
        """Show ``lines`` and read one answer.

        Args:
            lines: The approval screen.

        Returns:
            Whether the answer, stripped, is the approval word; end of input is not.

        Raises:
            UnclearableTerminal: The input is a terminal on Windows, which can't drop what was
                typed before the screen; the screen isn't shown.
        """
        self._discard_typed_ahead()
        self.show(lines)
        return self._stdin.readline().strip() == APPROVAL_WORD

    def show(self, lines: Sequence[str]) -> None:
        """Write ``lines`` to the owner's screen, each ended by a newline, and flush it.

        Args:
            lines: The lines shown, in order.
        """
        self._stdout.write("".join(f"{line}\n" for line in lines))
        self._stdout.flush()

    def _discard_typed_ahead(self) -> None:
        # Input typed before the screen is dropped, so a paste can't answer a screen not yet
        # shown: a terminal hands each line to a read on its own, the rest staying queued. A
        # stream with no descriptor has no queue to drop.
        if not self._stdin.isatty():
            return
        try:
            descriptor = self._stdin.fileno()
        except io.UnsupportedOperation:
            return
        # Windows has no termios: rather than ask without dropping it, no screen is shown.
        if sys.platform == "win32":
            raise UnclearableTerminal(UNCLEARABLE)
        termios.tcflush(descriptor, termios.TCIFLUSH)

    @contextmanager
    def armed(
        self,
        screen: Screen,
        *,
        resend: bool = False,
        on_approve: Callable[[], None] | None = None,
        restamp: Callable[[httpx2.Request], None] | None = None,
        approvals: int = 1,
    ) -> Generator[Armed, None, None]:
        """Let out up to ``approvals`` distinct requests, each on its own approval, and resends.

        Args:
            screen: The step and the gate account the approval screen shows.
            resend: Whether the identical resend of the approved request, the request
                path's after a 401, passes too; ``False``, the default, refuses it.
            on_approve: Runs when the owner types the approval word, before the request is
                let out, so the caller can count the order as possibly placed from then on.
            restamp: Called once with the request right after the approval word, before
                ``on_approve``; it may change the request's headers only. If it raises, the
                request isn't let out and the window stays unapproved. With a restamp,
                ``resend=True`` is refused: a resend is matched without its headers and would
                pass as it comes, not restamped. The library doesn't resend the official API's
                orders, the ones restamped, after a 401: it raises ``CryptoApiKeysRefusedError``.
            approvals: How many distinct requests the window asks about, each on its own
                screen; a request beyond them is refused.

        Yields:
            The window, which shows whether its request was approved; it closes on exit.

        Raises:
            ValueError: ``restamp`` is given with ``resend=True``; nothing is let out. Also,
                from the request, when the restamp changed its method, URL or body: the screen
                showed them, so the request isn't let out and the window stays unapproved.
        """
        if restamp is not None and resend:
            raise ValueError("a restamped window can't let a resend pass: it would go unstamped")
        window = Armed(screen, resend, on_approve=on_approve, restamp=restamp, approvals=approvals)
        with self._open(window):
            yield window

    @contextmanager
    def cancelling(self, order_id: str) -> Generator[None, None, None]:
        """Let out, with no prompt, the cancel of ``order_id`` and its resend after a 401.

        A cancel is a POST, on the host of the library's stock, option or crypto orders or
        of the official Crypto Trading API, whose URL path ends in ``/<order_id>/cancel/``:
        the shape every order cancel of the library takes. A product step's cancel passes
        only in that shape too.

        Args:
            order_id: The id of an order this run placed.

        Yields:
            Nothing; the window closes on exit.

        Raises:
            ValueError: ``order_id`` is empty, so it names no order.
        """
        if not order_id:
            msg = "a cancel window needs the order's id"
            raise ValueError(msg)
        with self._open(_Cancelling(order_id)):
            yield

    @contextmanager
    def refusing(self) -> Generator[None, None, None]:
        """Refuse every order request until the window closes, as when the gate is disarmed.

        Yields:
            Nothing; the window closes on exit.
        """
        with self._open(_Refusing()):
            yield

    @contextmanager
    def _open(self, window: Armed | _Cancelling | _Refusing) -> Generator[None, None, None]:
        if self._window is not None:
            msg = "a gate window is already open"
            raise RuntimeError(msg)
        self._window = window
        try:
            yield
        finally:
            self._window = None

    def guard(self, handler: Handler) -> Handler:
        """Wrap a transport handler so the gate checks each request first.

        Args:
            handler: Answers the requests the gate lets out (offline, ``http.handle``).

        Returns:
            A handler that calls ``check`` and then ``handler``.
        """

        def guarded(request: httpx2.Request) -> httpx2.Response:
            self.check(request)
            return handler(request)

        return guarded


class GatedTransport(httpx2.BaseTransport):
    """A transport that hands each request to the gate before its inner transport."""

    def __init__(self, gate: Gate, inner: httpx2.BaseTransport) -> None:
        """Check each request with ``gate``, then send it through ``inner``."""
        self._gate = gate
        self._inner = inner

    def handle_request(self, request: httpx2.Request) -> httpx2.Response:
        """Send ``request`` through the inner transport once the gate passes it."""
        self._gate.check(request)
        return self._inner.handle_request(request)

    def close(self) -> None:
        """Close the inner transport."""
        self._inner.close()


def gated_http_client(gate: Gate) -> httpx2.Client:
    """Build the live tool's HTTP client: the network transport behind ``gate``.

    It follows redirects and sets no timeout, as a library client's own does, so waiting for
    the owner's answer inside the transport runs no request timeout.

    Args:
        gate: The gate every request passes first.

    Returns:
        The HTTP client for ``Client(http_client=...)``.
    """
    return httpx2.Client(
        transport=GatedTransport(gate, httpx2.HTTPTransport()),
        follow_redirects=True,
        timeout=None,
    )
