"""The accounts tests' reference page, built once for the whole run."""

import pytest

from tests.client.test_reference_page import build_page, sections


@pytest.fixture(scope="session")
def reference_page(tmp_path_factory: pytest.TempPathFactory) -> dict[str, str]:
    """The reference page's sections, each documented object's name mapped to its section."""
    return sections(build_page(tmp_path_factory.mktemp("reference"), "greenrobin_stocks"))
