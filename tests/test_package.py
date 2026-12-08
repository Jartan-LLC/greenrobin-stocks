"""The package and every module in it import, report the installed version, and bring httpx2's
WebSocket support and PyNaCl's Ed25519 signing."""

import base64
import importlib
import importlib.metadata
import pkgutil

import pytest

# pytest, the test runner, requires packaging.
from packaging.requirements import Requirement
from packaging.utils import canonicalize_name
from packaging.version import Version

import greenrobin_stocks

pytestmark = pytest.mark.unit

MODULES = sorted(m.name for m in pkgutil.iter_modules(greenrobin_stocks.__path__))


def test_version_matches_the_installed_distribution():
    assert greenrobin_stocks.__version__ == importlib.metadata.version("greenrobin-stocks")


def test_httpx2_is_required_with_its_websocket_extra():
    requires = importlib.metadata.requires("greenrobin-stocks") or []
    httpx2 = [r for r in map(Requirement, requires) if r.name == "httpx2"]

    assert [(sorted(r.extras), r.marker) for r in httpx2] == [(["ws"], None)]
    importlib.import_module("wsproto")
    assert Version(importlib.metadata.version("wsproto")) >= Version("1.2")


def test_pynacl_is_required_with_no_extra_or_marker():
    requires = importlib.metadata.requires("greenrobin-stocks") or []
    pynacl = [r for r in map(Requirement, requires) if canonicalize_name(r.name) == "pynacl"]

    assert [(sorted(r.extras), r.marker) for r in pynacl] == [([], None)]
    # pyproject.toml gives the floor's reason.
    assert not pynacl[0].specifier.contains("1.6.1")
    assert pynacl[0].specifier.contains(importlib.metadata.version("pynacl"))


def test_pynacl_signs_with_a_seed_given_as_standard_base64():
    # A canary for the installed PyNaCl, not this library: ``_signing_key``
    # (``_crypto_trading_api/keys.py``) builds the signing key this way.
    from nacl.signing import SigningKey  # noqa: PLC0415

    # GIVEN RFC 8032 section 7.1 TEST 2: its 32-byte seed as standard base64 text
    seed_text = "TM0Imyj/ltqdtsNG7BFOD1uKMZ81q6Yk2oz27U+4pvs="
    message = bytes.fromhex("72")

    # WHEN the key is loaded from the decoded seed and signs the message
    seed = base64.b64decode(seed_text, validate=True)
    signing_key = SigningKey(seed)
    signature = signing_key.sign(message).signature

    # THEN the signature is the RFC's 64 bytes, and the key's own public key verifies it
    assert len(seed) == 32
    assert signature == bytes.fromhex(
        "92a009a9f0d4cab8720e820b5f642540a2b27b5416503f8fb3762223ebdb69da"
        "085ac1e43e15996e458f3613d0f11d8c387b2eaeb4302aeeb00d291612bb0c00"
    )
    assert len(signature) == 64
    assert bytes(signing_key.verify_key) == bytes.fromhex(
        "3d4017c3e843895a92b70aa74d1b7ebc9c982ccf2ec4968cc0cd55f12af4660c"
    )
    assert signing_key.verify_key.verify(message, signature) == message


SLOTS = [
    "_request",
    "_models",
    "_sessions",
    "_market_data",
    "_accounts",
    "_banking",
    "_options",
    "_stock_orders",
    "_option_orders",
    "_crypto",
    "_documents",
    "_futures",
    "_streaming",
    "_crypto_trading_api",
    "_ipo",
]


def test_modules_are_found():
    assert [name for name in ["_core", "_clients", *SLOTS] if name not in MODULES] == []


@pytest.mark.parametrize("name", MODULES)
def test_module_imports(name: str):
    importlib.import_module(f"greenrobin_stocks.{name}")
