"""``Client`` and ``AsyncClient`` no longer take ``session_path``: it is ``session_dir`` now.

There is no alias, so the old keyword raises Python's own ``TypeError`` for an unexpected
keyword when the client is built. This module is the one place outside the changelog and the
specs that names the old setting.
"""

from pathlib import Path

import pytest

from greenrobin_stocks import AsyncClient, Client

pytestmark = pytest.mark.unit


@pytest.mark.parametrize("client_class", [Client, AsyncClient])
def test_the_old_session_path_keyword_raises_type_error(
    client_class: type[Client | AsyncClient], tmp_path: Path
) -> None:
    with pytest.raises(TypeError, match="unexpected keyword argument 'session_path'"):
        client_class(session_path=tmp_path)  # type: ignore[call-arg]
