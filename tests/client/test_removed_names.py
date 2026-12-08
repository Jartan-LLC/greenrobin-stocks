"""The package root: its exports, and the 3.4.16 names that now raise ``RemovedNameError``.

The removed names are read from ``REMOVED_NAMES`` in ``_core``, the one list of them; no test
here holds a second copy. No test imports an interim module.
"""

import importlib.metadata
import json
import subprocess
import sys

import pytest

import greenrobin_stocks
from greenrobin_stocks import GreenrobinStocksError
from greenrobin_stocks._core import REMOVED_NAMES, RemovedNameError, check_exports

pytestmark = pytest.mark.unit

NEVER_LISTED = "not_a_name"

# The error names the published guide, which an installed package can reach; its docs/ can't.
DOCUMENTATION_URL = dict(
    entry.split(", ", 1)
    for entry in importlib.metadata.metadata("greenrobin-stocks").get_all("Project-URL", [])
)["Documentation"]


def assert_points_to_client(error: BaseException, name: str) -> None:
    assert type(error) is RemovedNameError
    assert isinstance(error, GreenrobinStocksError)
    assert isinstance(error, ImportError)
    message = str(error)
    assert f"greenrobin_stocks.{name} " in message
    assert "greenrobin_stocks.Client" in message
    assert f"{DOCUMENTATION_URL}migrating.html" in message


# Each removed name raises, both forms, caught by the base


@pytest.mark.parametrize("name", sorted(REMOVED_NAMES))
def test_a_removed_name_raises_on_attribute_access(name: str):
    with pytest.raises(GreenrobinStocksError) as raised:
        getattr(greenrobin_stocks, name)

    assert_points_to_client(raised.value, name)


@pytest.mark.parametrize("name", sorted(REMOVED_NAMES))
def test_a_removed_name_raises_on_from_import(name: str):
    with pytest.raises(ImportError) as raised:
        exec(f"from greenrobin_stocks import {name}", {})  # noqa: S102 -- the import statement is what is tested

    assert_points_to_client(raised.value, name)


def test_a_feature_check_on_a_removed_name_raises_instead_of_answering():
    name = min(REMOVED_NAMES)

    # hasattr and getattr's default catch only AttributeError, and the error is an ImportError.
    with pytest.raises(RemovedNameError):
        hasattr(greenrobin_stocks, name)
    with pytest.raises(RemovedNameError):
        getattr(greenrobin_stocks, name, None)


# A name never listed raises Python's ordinary errors


def test_a_never_listed_name_raises_the_ordinary_attribute_error():
    assert NEVER_LISTED not in REMOVED_NAMES
    assert NEVER_LISTED not in greenrobin_stocks.__all__

    with pytest.raises(AttributeError) as raised:
        getattr(greenrobin_stocks, NEVER_LISTED)

    assert not isinstance(raised.value, RemovedNameError)
    assert str(raised.value) == f"module 'greenrobin_stocks' has no attribute {NEVER_LISTED!r}"


def test_a_never_listed_name_raises_the_ordinary_import_error():
    with pytest.raises(ImportError) as raised:
        exec(f"from greenrobin_stocks import {NEVER_LISTED}", {})  # noqa: S102 -- the import statement is what is tested

    assert not isinstance(raised.value, RemovedNameError)
    assert str(raised.value).startswith(f"cannot import name {NEVER_LISTED!r}")
    assert "Client" not in str(raised.value)


# What the root exports


def test_all_starts_with_the_clients_and_exceptions_and_holds_no_removed_name():
    exports = greenrobin_stocks.__all__

    assert exports[:4] == ["Client", "AsyncClient", "GreenrobinStocksError", "LoginRequiredError"]
    assert REMOVED_NAMES.isdisjoint(exports)


def test_every_exported_name_resolves():
    for name in greenrobin_stocks.__all__:
        getattr(greenrobin_stocks, name)


def test_the_version_still_resolves():
    assert greenrobin_stocks.__version__ == importlib.metadata.version("greenrobin-stocks")


def test_star_import_binds_only_the_exports():
    namespace: dict[str, object] = {}

    exec("from greenrobin_stocks import *", namespace)  # noqa: S102 -- the import statement is what is tested

    assert set(namespace) == {*greenrobin_stocks.__all__, "__builtins__"}


# The export check: no function, no duplicate, no removed name, no unbound name


class Sample:
    """A class an exporter may bind."""


def sample_function() -> None:
    """A function an exporter must not export."""


def test_the_export_check_passes_on_the_root():
    check_exports([("greenrobin_stocks", vars(greenrobin_stocks), greenrobin_stocks.__all__)])


def test_the_export_check_refuses_a_function():
    with pytest.raises(TypeError, match=r"^sample exports 'sample_function', a function"):
        check_exports([("sample", {"sample_function": sample_function}, ["sample_function"])])


def test_the_export_check_refuses_a_name_exported_by_two_owners():
    groups = [("first", {"Sample": Sample}, ["Sample"]), ("second", {"Sample": Sample}, ["Sample"])]

    with pytest.raises(TypeError, match=r"^'Sample' is exported twice, by first and by second$"):
        check_exports(groups)


def test_the_export_check_refuses_a_removed_name():
    with pytest.raises(TypeError, match=r"^sample exports 'login', a 3\.4\.16 name"):
        check_exports([("sample", {"login": Sample}, ["login"])])


def test_the_export_check_refuses_an_unbound_name():
    with pytest.raises(TypeError, match=r"^sample exports 'Missing', which it does not bind$"):
        check_exports([("sample", {}, ["Missing"])])


# The root loads no interim module and exposes no interim session or flag

ROOT_PROBE = """
import json, sys
import greenrobin_stocks
print(json.dumps({
    "modules": sorted(m for m in sys.modules if m.startswith("greenrobin_stocks.")),
    "exposed": [n for n in ("SESSION", "LOGGED_IN", "globals", "set_login_state")
                if hasattr(greenrobin_stocks, n)],
}))
"""


def test_importing_the_root_loads_only_private_modules_and_no_interim_state():
    result = subprocess.run(  # noqa: S603 -- runs this interpreter on a fixed script
        [sys.executable, "-c", ROOT_PROBE], capture_output=True, text=True, check=True
    )
    probe = json.loads(result.stdout)

    assert "greenrobin_stocks._core" in probe["modules"]
    public = [m for m in probe["modules"] if not m.split(".")[1].startswith("_")]
    assert public == []
    assert probe["exposed"] == []
