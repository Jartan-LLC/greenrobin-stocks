"""Read cases and never-call entries of the documents area (documents, watchlists, exports).

A case that saves files saves them in the run's temporary directory and returns the
files saved there, so its report is their count.
"""

from collections import Counter
from pathlib import Path
from typing import cast

from greenrobin_stocks._documents._account_documents.models import Document
from greenrobin_stocks._documents._watchlists.models import Watchlist
from tests.integration.cases import first, given
from tests.integration.registry import CaseContext, Kind, NeverCall, ReadCase


class NoTypedDocument(Exception):  # noqa: N818 -- the skip line names it as the reason
    """No document the source read has a type, so there is no type to download.

    The account's state, not a failure: the case skips on it.
    """


def _saved(ctx: CaseContext) -> list[Path]:
    return sorted(ctx.tmp_dir.iterdir())


def _download_document(ctx: CaseContext) -> object:
    document = first(ctx.source_value, Document)
    ctx.client.download_document(given(document.download_url), dirpath=ctx.tmp_dir)
    return _saved(ctx)


def _download_all_documents(ctx: CaseContext) -> object:
    types: list[str] = []
    for document in cast("list[object]", ctx.source_value):
        if not isinstance(document, Document):
            raise TypeError("the source holds no Document list")
        if document.type is not None:
            types.append(document.type)
    if not types:
        raise NoTypedDocument("no document has a type")
    # The least frequent type bounds the downloads: the account may hold many statements,
    # and each one is a request.
    counts = Counter(types)
    doctype = min(counts, key=lambda t: (counts[t], t))
    ctx.client.download_all_documents(doctype=doctype, dirpath=ctx.tmp_dir)
    return _saved(ctx)


def _export_stock_orders(ctx: CaseContext) -> object:
    ctx.client.export_completed_stock_orders(ctx.tmp_dir)
    return _saved(ctx)


def _export_option_orders(ctx: CaseContext) -> object:
    ctx.client.export_completed_option_orders(ctx.tmp_dir)
    return _saved(ctx)


def _export_crypto_orders(ctx: CaseContext) -> object:
    ctx.client.export_completed_crypto_orders(ctx.tmp_dir)
    return _saved(ctx)


def _watchlist_by_name(ctx: CaseContext) -> object:
    watchlist = first(ctx.source_value, Watchlist)
    return ctx.client.get_watchlist_by_name(given(watchlist.display_name))


CASES = (
    ReadCase("get_documents", lambda ctx: ctx.client.get_documents()),
    ReadCase("get_all_watchlists", lambda ctx: ctx.client.get_all_watchlists()),
    ReadCase("download_document", _download_document, source="get_documents"),
    ReadCase(
        "download_all_documents",
        _download_all_documents,
        source="get_documents",
        skip_on=(NoTypedDocument,),
    ),
    ReadCase("export_completed_stock_orders", _export_stock_orders),
    ReadCase("export_completed_option_orders", _export_option_orders),
    ReadCase("export_completed_crypto_orders", _export_crypto_orders),
    ReadCase("get_watchlist_by_name", _watchlist_by_name, source="get_all_watchlists"),
)

NEVER_CALL = (
    NeverCall("create_watchlist", Kind.ACCOUNT_EDIT),
    NeverCall("rename_watchlist", Kind.ACCOUNT_EDIT),
    NeverCall("delete_watchlist", Kind.ACCOUNT_EDIT),
    NeverCall("post_symbols_to_watchlist", Kind.ACCOUNT_EDIT),
    NeverCall("delete_symbols_from_watchlist", Kind.ACCOUNT_EDIT),
)
