"""One document saved on Windows, where a backslash in the URL's name is a separator."""

import os
from pathlib import Path

import pytest

from greenrobin_stocks import Client
from tests.conftest import API, HttpMock
from tests.documents.account_documents.support import files_under

pytestmark = [
    pytest.mark.unit,
    pytest.mark.skipif(os.name != "nt", reason="only Windows reads a backslash as a separator"),
]


# test_download_document.py proves the same URL names one file inside dir_path elsewhere.
def test_a_backslash_in_the_url_that_climbs_out_raises_before_any_request(
    client: Client, http: HttpMock, tmp_path: Path
):
    url = f"{API}/documents/..\\..\\out/download/"

    with pytest.raises(
        ValueError,
        match=(
            r"^the name taken from url must name a file inside the directory: "
            r"no root, drive or '\.\.' part$"
        ),
    ):
        client.download_document(url, dir_path=tmp_path)

    assert http.calls == []
    assert files_under(tmp_path) == []
