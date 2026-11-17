#!/usr/bin/env python3
"""
Test setup for Robinhood authentication using environment variables from .env file.
This module provides utilities for testing the greenrobin_stocks authentication functionality.
"""

import contextlib
import os
import sys
from pathlib import Path
from typing import Any

import httpx2
import pyotp
import pytest
from dotenv import load_dotenv

from greenrobin_stocks import authentication, profiles

pytestmark = pytest.mark.integration

# The checkout's own .env, by explicit path: a search from a worktree under
# .worktrees/ would find the main checkout's .env instead.
ENV_FILE = Path(__file__).resolve().parents[2] / ".env"


def load_test_environment() -> dict[str, str] | None:
    """
    Load environment variables from .env file for testing.

    Returns:
        dict: Dictionary containing loaded environment variables
    """
    load_dotenv(ENV_FILE)

    # Define required environment variables for testing
    required_vars = ["ROBINHOOD_USERNAME", "ROBINHOOD_PASSWORD"]

    optional_vars = [
        "ROBINHOOD_MFA_SECRET",  # TOTP secret for 2FA
        "ROBINHOOD_DEVICE_TOKEN",  # Existing device token
        "ROBINHOOD_CAPTCHA_TOKEN",  # reCAPTCHA token if needed
    ]

    env_vars: dict[str, str] = {}
    missing_vars: list[str] = []

    # Check for required variables
    for var in required_vars:
        value = os.getenv(var)
        if value:
            env_vars[var] = value
        else:
            missing_vars.append(var)

    # Load optional variables
    for var in optional_vars:
        value = os.getenv(var)
        if value:
            env_vars[var] = value

    if missing_vars:
        print(f"ERROR: Missing required environment variables: {missing_vars}")
        print("Please create a .env file with the following variables:")
        print("ROBINHOOD_USERNAME=your_email@example.com")
        print("ROBINHOOD_PASSWORD=your_password")
        print("ROBINHOOD_MFA_SECRET=your_2fa_secret  # Optional but recommended")
        return None

    return env_vars


def test_basic_connectivity() -> bool:
    """
    Test basic connectivity to Robinhood API endpoints.
    """
    print("Testing basic connectivity to Robinhood...")

    # Test basic API endpoint
    try:
        response = httpx2.get("https://api.robinhood.com/", timeout=10, follow_redirects=True)
        print(f"Basic API connectivity: {response.status_code}")
        return True
    except Exception as e:
        print(f"Failed to connect to Robinhood API: {e}")
        return False


def test_login() -> bool:  # noqa: PLR0911, PLR0912, PLR0915 -- interactive setup script, run by hand
    """
    Test the Robinhood login functionality with environment variables.

    Returns:
        bool: True if login successful, False otherwise
    """
    env_vars = load_test_environment()
    if not env_vars:
        return False

    print("Testing Robinhood authentication...")
    print(f"Username: {env_vars['ROBINHOOD_USERNAME']}")

    # First test basic connectivity
    if not test_basic_connectivity():
        return False

    try:
        # Prepare login parameters
        login_kwargs: dict[str, Any] = {
            "username": env_vars["ROBINHOOD_USERNAME"],
            "password": env_vars["ROBINHOOD_PASSWORD"],
            "store_session": True,
            "force_sms": True,  # Try to switch to SMS when prompt challenge is detected
        }

        # Add MFA code if available
        if "ROBINHOOD_MFA_SECRET" in env_vars:
            totp = pyotp.TOTP(env_vars["ROBINHOOD_MFA_SECRET"])
            login_kwargs["mfa_code"] = totp.now()
            print("Using 2FA authentication...")

        # Add CAPTCHA token if available
        if "ROBINHOOD_CAPTCHA_TOKEN" in env_vars:
            login_kwargs["gr_token"] = env_vars["ROBINHOOD_CAPTCHA_TOKEN"]
            print("Using CAPTCHA token...")

        # Attempt login
        print("Attempting login...")
        result = authentication.login(**login_kwargs)

        # Show login result status
        print(f"\nLogin result type: {type(result)}")
        print("Login result: [REDACTED]")

        if result and isinstance(result, dict) and "access_token" in result:
            print("Login successful!")
            print(f"Token type: {result.get('token_type', 'Unknown')}")
            print(f"Expires in: {result.get('expires_in', 'Unknown')} seconds")

            # Test basic API call to verify authentication
            try:
                profile = profiles.load_account_profile()
                if profile:
                    print("Account profile loaded successfully!")
                    print("Account number: [REDACTED]")
                else:
                    print("Failed to load account profile")
                    return False
            except Exception as e:
                print(f"Error loading account profile: {e}")
                return False

            return True
        print("Login failed")
        if result:
            print("Full response: [REDACTED]")
            # Check for specific error messages
            if isinstance(result, dict):
                if "detail" in result:
                    print(f"Error detail: {result['detail']}")
                if "error" in result:
                    print(f"Error: {result['error']}")
                if "non_field_errors" in result:
                    print(f"Non-field errors: {result['non_field_errors']}")
                if "verification_workflow" in result:
                    print(
                        "Verification workflow required - this might need 2FA or device verification"
                    )
        else:
            print("No response received from login attempt")
        return False

    except Exception as e:
        print(f"Login error: {e}")
        return False
    finally:
        # Always logout to clean up
        with contextlib.suppress(Exception):
            authentication.logout()
            print("Logged out successfully")


def create_sample_env_file() -> None:
    """
    Create a sample .env file with placeholder values.
    """
    sample_content = """# Robinhood Authentication Environment Variables
# Copy this file to .env and fill in your actual values

# Required: Your Robinhood login credentials
ROBINHOOD_USERNAME=your_email@example.com
ROBINHOOD_PASSWORD=your_password

# Optional: 2FA TOTP secret (recommended for automated testing)
# Get this from your authenticator app setup
ROBINHOOD_MFA_SECRET=your_2fa_secret_key

# Optional: Device token (will be auto-generated if not provided)
ROBINHOOD_DEVICE_TOKEN=your_device_token

# Optional: reCAPTCHA token (only needed if CAPTCHA challenges occur)
ROBINHOOD_CAPTCHA_TOKEN=your_captcha_token
"""

    Path(".env.sample").write_text(sample_content)

    print("Created .env.sample file with placeholder values")
    print("Copy this to .env and fill in your actual credentials")


if __name__ == "__main__":
    """
    Command line interface for testing authentication.
    """
    if len(sys.argv) > 1 and sys.argv[1] == "sample":
        create_sample_env_file()
    else:
        success = test_login()
        sys.exit(0 if success else 1)
