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

    The first GET is ``url`` as given, with no query string, and each later page its ``next``
    link. Records are built only after the last page is read.
    """
    items = yield from paginate(state, url)
    return [build(model, item) for item in items]
