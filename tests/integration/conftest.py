"""
Pytest configuration and fixtures for greenrobin_stocks testing.
Provides shared setup for authentication testing with environment variables.
"""

import contextlib
import os
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pyotp
import pytest
from dotenv import load_dotenv

from greenrobin_stocks import authentication
from greenrobin_stocks.request import JSONObject

# The checkout's own .env, by explicit path: a search from a worktree under
# .worktrees/ would find the main checkout's .env instead.
ENV_FILE = Path(__file__).resolve().parents[2] / ".env"


@pytest.fixture(scope="session", autouse=True)
def load_env_file() -> None:
    """Load the checkout's .env before any integration test or setup_class runs."""
    load_dotenv(ENV_FILE)


@pytest.fixture(scope="session")
def env_config() -> dict[str, str]:
    """
    Load and validate environment configuration for testing.

    Returns:
        dict: Environment variables needed for testing
    """
    required_vars = ["ROBINHOOD_USERNAME", "ROBINHOOD_PASSWORD"]
    config: dict[str, str] = {}

    for var in required_vars:
        value = os.getenv(var)
        if not value:
            pytest.skip(f"Missing required environment variable: {var}")
        config[var] = value

    # Optional variables
    optional_vars = ["ROBINHOOD_MFA_SECRET", "ROBINHOOD_DEVICE_TOKEN", "ROBINHOOD_CAPTCHA_TOKEN"]
    for var in optional_vars:
        value = os.getenv(var)
        if value:
            config[var] = value

    return config


@pytest.fixture(scope="session")
def authenticated_session(env_config: dict[str, str]) -> Iterator[JSONObject]:
    """
    Create an authenticated Robinhood session for testing.

    Args:
        env_config: Environment configuration from env_config fixture

    Yields:
        dict: Login result containing token information
    """
    login_kwargs: dict[str, Any] = {
        "username": env_config["ROBINHOOD_USERNAME"],
        "password": env_config["ROBINHOOD_PASSWORD"],
        "store_session": True,
    }

    # Add MFA if available
    if "ROBINHOOD_MFA_SECRET" in env_config:
        totp = pyotp.TOTP(env_config["ROBINHOOD_MFA_SECRET"])
        login_kwargs["mfa_code"] = totp.now()

    # Add CAPTCHA token if available
    if "ROBINHOOD_CAPTCHA_TOKEN" in env_config:
        login_kwargs["gr_token"] = env_config["ROBINHOOD_CAPTCHA_TOKEN"]

    # Attempt login
    result = authentication.login(**login_kwargs)

    if not result or "access_token" not in result:
        pytest.fail("Failed to authenticate with Robinhood")

    yield result

    # Cleanup
    with contextlib.suppress(BaseException):
        authentication.logout()


@pytest.fixture
def clean_session() -> Iterator[None]:
    """
    Ensures we start with a clean session (logged out).
    """
    with contextlib.suppress(BaseException):
        authentication.logout()
    yield
    with contextlib.suppress(BaseException):
        authentication.logout()
