"""httpx2's request record, redacted for the library's own sends.

httpx2 logs ``HTTP Request: <method> <url> ...`` at INFO on its ``httpx2`` logger, with
the full URL, query included, as an argument. ``send_gated`` sets ``SENDING`` around each
send the request path yields, redirect hops included, and ``HttpxRecordFilter``, put on the
``httpx2`` logger when this module is imported, replaces each ``httpx2.URL`` argument of a
record emitted while it is set with the redacted URL. A context variable is per thread and
per task, so a request a caller sends on their own httpx2 client, outside the library, keeps
httpx2's record as httpx2 wrote it. No handler is added and no level set.
"""

import logging
from collections.abc import Mapping
from contextvars import ContextVar

import httpx2

from greenrobin_stocks._core import Routine, send
from greenrobin_stocks._request.redaction import redacted_url


def send_gated(
    request: httpx2.Request, *, follow_redirects: bool | None = None, client_auth: bool = True
) -> Routine[httpx2.Response]:
    """Send ``request`` with ``SENDING`` set, reset however the send ends.

    Args:
        request: The request to send, as the core's ``send`` takes it.
        follow_redirects: As the core's ``send`` takes it: ``None`` keeps the httpx2
            client's own setting.
        client_auth: As the core's ``send`` takes it: ``False`` leaves out the httpx2
            client's own ``auth``.

    Returns:
        The response, as ``send`` returns it.
    """
    token = SENDING.set(True)
    try:
        return (
            yield from send(request, follow_redirects=follow_redirects, client_auth=client_auth)
        )
    finally:
        SENDING.reset(token)


def _redacted(value: object) -> object:
    return redacted_url(str(value)) if isinstance(value, httpx2.URL) else value


class HttpxRecordFilter(logging.Filter):
    """Redact the URLs of httpx2 records emitted while the request path sends."""

    def __init__(self, sending: ContextVar[bool]) -> None:
        """Build the filter.

        Args:
            sending: The variable ``send_gated`` sets while the request path sends.
        """
        super().__init__()
        self.sending = sending

    def filter(self, record: logging.LogRecord) -> bool:
        """Replace each ``httpx2.URL`` argument by its redacted string; keep every record.

        Args:
            record: The record httpx2 emitted.

        Returns:
            ``True``: the record is never dropped.
        """
        if not self.sending.get():
            return True
        if isinstance(record.args, Mapping):
            record.args = {key: _redacted(value) for key, value in record.args.items()}
        elif record.args:
            record.args = tuple(_redacted(value) for value in record.args)
        return True


def install_filter() -> ContextVar[bool]:
    """Put one ``HttpxRecordFilter`` of this module on the ``httpx2`` logger.

    A reload of this module, or an import after the package was removed from ``sys.modules``,
    finds the filter an earlier copy put there, and that copy's ``send_gated`` may still be
    called. That filter, matched by class module and name, is replaced by one of this copy's
    class reading the same variable, so the logger holds one filter, of the current code, and
    a send through either copy is redacted. A matched filter with no ``sending``, left by a
    version of this module whose filter class lacks that attribute (an in-place upgrade
    followed by a reload), is replaced the same way, with a new variable.

    The new filter is added before the earlier one is removed, so a record another thread
    emits during the swap still meets a filter that redacts it.

    Returns:
        The variable the installed filter reads, for ``send_gated`` to set.
    """
    logger = logging.getLogger("httpx2")
    name = (HttpxRecordFilter.__module__, HttpxRecordFilter.__qualname__)
    earlier = [f for f in logger.filters if (type(f).__module__, type(f).__qualname__) == name]
    sending: ContextVar[bool] | None = getattr(earlier[0], "sending", None) if earlier else None
    if sending is None:
        sending = ContextVar("greenrobin_stocks_sending", default=False)
    logger.addFilter(HttpxRecordFilter(sending))
    for f in earlier:
        logger.removeFilter(f)
    return sending


# The installed filter's variable, so after a reload or re-import every copy sets the one it reads.
SENDING = install_filter()
