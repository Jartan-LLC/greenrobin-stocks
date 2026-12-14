"""Banking's paged read: every page of a list, then one model per record.

``_activity`` and ``_bank_reads`` both read through it, and neither may import a sibling
sub-package, so it sits beside them in ``_banking`` rather than in one of them.
"""

from typing import TypeVar

from greenrobin_stocks._core import ClientState, Routine
from greenrobin_stocks._models.base import Model, build
from greenrobin_stocks._request import paginate

M = TypeVar("M", bound=Model)


def read_records(state: ClientState, url: str, model: type[M]) -> Routine[list[M]]:
    """Read every page from ``url`` and build one ``model`` per record, in page order.

    No query string is sent: the first GET is ``url`` as given, and each later page is its
    ``next`` link. Records are built only after the last page, so a failed page raises the
    request path's exception and an unreadable record raises ``UnreadableFieldError``;
    neither returns a list.
    """
    items = yield from paginate(state, url)
    return [build(model, item) for item in items]
