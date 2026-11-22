"""No 4.0.0 code reaches the unified-account hosts.

Phoenix's host is dead. Bonfire's ``accounts/unified`` endpoint is its reported
replacement (issue 51), which nobody has captured and this package doesn't use yet.

The scan reads every ``.py`` file under the package whose first path component below it
starts with ``_``: the package root, ``_clients.py`` and every slot.
"""

from pathlib import Path

import pytest

import greenrobin_stocks

pytestmark = pytest.mark.unit

# The bonfire entry goes when a read is ported onto that endpoint, after a live capture of it.
DEAD_HOSTS = ("phoenix.robinhood.com", "bonfire.robinhood.com/accounts/unified")


def dead_host_files(root: Path) -> list[Path]:
    """Every 4.0.0 source file under ``root`` that names a unified-account host, sorted."""
    return sorted(
        path
        for path in root.rglob("*.py")
        if path.relative_to(root).parts[0].startswith("_")
        and any(host in path.read_text(encoding="utf-8") for host in DEAD_HOSTS)
    )


def test_no_shipped_4_0_0_file_names_a_dead_host():
    assert dead_host_files(Path(greenrobin_stocks.__file__).parent) == []


def test_the_scan_flags_a_dead_host_in_slot_files_only(tmp_path: Path):
    files = {
        "__init__.py": "",
        "_slot/reads.py": 'URL = "https://phoenix.robinhood.com/accounts/unified"\n',
        "_other.py": 'URL = "https://bonfire.robinhood.com/accounts/unified/"\n',
        "_slot/clean.py": 'URL = "https://api.robinhood.com/accounts/"\n',
        "account.py": 'URL = "https://phoenix.robinhood.com/accounts/unified"\n',
        "_banking/transfers.py": (
            'URL = "https://bonfire.robinhood.com/paymenthub/unified_transfers/"\n'
        ),
    }
    for name, text in files.items():
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    assert dead_host_files(tmp_path) == [tmp_path / "_other.py", tmp_path / "_slot/reads.py"]
