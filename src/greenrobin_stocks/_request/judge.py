"""Turn a final response into an entry's result, or the request exception it calls for.

The rules, by final status:

- 200 to 299, empty body: ``None`` for a POST, PATCH or DELETE, ``b""`` for a document,
  and an unexpected answer for a GET.
- 200 to 299, a JSON body: the decoded value; a document's bytes, undecoded.
- 200 to 299, a body that isn't JSON: an unexpected answer, or ``None`` for a
  ``text/plain`` one when the entry opts in (``plain_text_ok``); a document's bytes.
- Any other status, a redirect left unfollowed included: refused.

"Empty" means no bytes at all; whitespace is a body that isn't JSON.

Inside a client call (an open ``_core.decode_scope``), a JSON body holding a float is decoded
a second time with each float read as an exact ``Decimal``, and each float leaf is paired with
its twin for the call, so a model's number field reads every digit. The value returned keeps
plain ``float`` leaves.
"""

import enum
import json
import math
from decimal import Context, Decimal, InvalidOperation, localcontext
from typing import NoReturn, cast

import httpx2

from greenrobin_stocks._core import REPORT_BUG
from greenrobin_stocks._core.decode_scope import is_open, pair
from greenrobin_stocks._request.errors import RequestRefusedError, UnexpectedResponseError
from greenrobin_stocks._request.values import JSONValue


class _NotJSON(enum.Enum):
    NOT_JSON = enum.auto()


# Traps InvalidOperation so a token past Decimal's range never sets the caller's flag.
_EXACT_CONTEXT = Context(traps=[InvalidOperation])
# The twin of a token past Decimal's range: not finite, so the number kind refuses it.
_UNREADABLE = Decimal("NaN")


def _decoded(content: bytes) -> JSONValue | _NotJSON:
    try:
        value = cast("JSONValue", json.loads(content))
    # Nesting too deep to decode raises RecursionError, which isn't a ValueError.
    except (ValueError, RecursionError):
        return _NotJSON.NOT_JSON
    if is_open() and _holds_float(value):
        _pair_floats(content, value)
    return value


def _holds_float(value: JSONValue) -> bool:
    pending: list[object] = [value]
    while pending:
        item = pending.pop()
        if isinstance(item, float):
            return True
        if isinstance(item, dict):
            pending.extend(cast("dict[str, object]", item).values())
        elif isinstance(item, list):
            pending.extend(cast("list[object]", item))
    return False


def _exact_float(token: str) -> Decimal:
    try:
        return Decimal(token)
    except InvalidOperation:
        return _UNREADABLE


def _exact_tree(content: bytes) -> object | None:
    """The body decoded with each float as a ``Decimal``; ``None`` past the recursion limit."""
    with localcontext(_EXACT_CONTEXT):
        try:
            return json.loads(content, parse_float=_exact_float)
        # The hook's own frame can tip a body at the limit over it: it stays unpaired.
        except RecursionError:
            return None


def _pair_floats(content: bytes, plain: JSONValue) -> None:
    """Pair each float leaf of ``plain`` with its twin in the exact decode of ``content``.

    Raises:
        RuntimeError: The two decodes disagree on the answer's structure, a library defect.
    """
    exact = _exact_tree(content)
    if exact is None:
        return
    pending: list[tuple[object, object]] = [(plain, exact)]
    while pending:
        leaf, twin = pending.pop()
        if isinstance(leaf, float):
            _pair_float(leaf, twin)
        elif isinstance(leaf, dict):
            if not isinstance(twin, dict):
                _disagree()
            leaves = cast("dict[str, object]", leaf)
            twins = cast("dict[str, object]", twin)
            if list(leaves) != list(twins):
                _disagree()
            pending.extend((leaves[key], twins[key]) for key in leaves)
        elif isinstance(leaf, list):
            if not isinstance(twin, list):
                _disagree()
            leaf_items = cast("list[object]", leaf)
            twin_items = cast("list[object]", twin)
            if len(leaf_items) != len(twin_items):
                _disagree()
            pending.extend(zip(leaf_items, twin_items, strict=True))
        elif type(leaf) is not type(twin) or leaf != twin:
            _disagree()


def _pair_float(leaf: float, twin: object) -> None:
    if isinstance(twin, Decimal):
        pair(leaf, twin)
    # The NaN and Infinity literals decode as floats in both trees and stay unpaired.
    elif not isinstance(twin, float) or math.isfinite(leaf) or math.isfinite(twin):
        _disagree()


def _disagree() -> NoReturn:
    msg = f"the two decodes of one answer disagree; {REPORT_BUG}"
    raise RuntimeError(msg)


def response_body(response: httpx2.Response) -> object:
    """Return the body a request exception carries: decoded JSON, else the text, ``""`` if empty."""
    if not response.content:
        return ""
    value = _decoded(response.content)
    return response.text if value is _NotJSON.NOT_JSON else value


def _is_plain_text(response: httpx2.Response) -> bool:
    media_type = response.headers.get("Content-Type", "").partition(";")[0]
    return media_type.strip().lower() == "text/plain"


def _refuse_failure(response: httpx2.Response, *, method: str, url: str) -> None:
    if not response.is_success:
        raise RequestRefusedError(
            method=method, url=url, status=response.status_code, body=response_body(response)
        )


def json_result(
    response: httpx2.Response, *, method: str, url: str, empty_ok: bool, plain_text_ok: bool = False
) -> JSONValue | None:
    """Return the decoded body of a successful answer.

    Args:
        response: The final response.
        method: The request's method, for the message.
        url: The URL the routine asked for, for the message.
        empty_ok: An empty body gives ``None`` rather than an unexpected answer.
        plain_text_ok: A ``text/plain`` body that isn't JSON, an empty one included, gives
            ``None`` rather than an unexpected answer; a body of any other type that isn't
            JSON is still one.

    Returns:
        The decoded JSON value, or ``None`` for an empty body when ``empty_ok`` or a
        ``text/plain`` body that isn't JSON when ``plain_text_ok``.

    Raises:
        RequestRefusedError: The status is outside 200 to 299.
        UnexpectedResponseError: The body isn't JSON, unless it is ``text/plain`` and
            ``plain_text_ok`` is on.
    """
    _refuse_failure(response, method=method, url=url)
    if empty_ok and not response.content:
        return None
    value = _decoded(response.content)
    if value is _NotJSON.NOT_JSON:
        if plain_text_ok and _is_plain_text(response):
            return None
        raise UnexpectedResponseError(
            method=method,
            url=url,
            status=response.status_code,
            body=response_body(response),
            detail="the body isn't JSON",
        )
    return value


def document_result(response: httpx2.Response, *, method: str, url: str) -> bytes:
    """Return a successful answer's body, undecoded.

    Raises:
        RequestRefusedError: The status is outside 200 to 299.
    """
    _refuse_failure(response, method=method, url=url)
    return response.content
