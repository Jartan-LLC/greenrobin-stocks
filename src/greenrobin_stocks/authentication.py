"""Log in to Robinhood, keep the session between runs, and log out."""

import contextlib
import getpass
import json
import logging
import os
import secrets
import time
import uuid
from http import HTTPStatus
from pathlib import Path
from typing import Any

import httpx2

from greenrobin_stocks.globals import login_required
from greenrobin_stocks.request import (
    JSONObject,
    _raise_for_status,  # pyright: ignore[reportPrivateUsage] -- the interim status rule has one home until the request path is ported
    positions_url,
    redact_url,
    request_get,
    request_post,
)
from greenrobin_stocks.sessions import set_login_state, update_session

logger = logging.getLogger(__name__)

# How long, in seconds, each verification wait lasts.
_CHALLENGE_POLL_SECONDS = 60
_APP_APPROVAL_SECONDS = 120
_WORKFLOW_APPROVAL_SECONDS = 120


def generate_device_token() -> str:
    """Generates a cryptographically secure device token.

    Returns:
        A random token in the 8-4-4-4-12 hexadecimal UUID layout.
    """
    rands = [secrets.randbelow(256) for _ in range(16)]
    hexa = [str(hex(i + 256)).lstrip("0x")[1:] for i in range(256)]
    token = ""
    for i, r in enumerate(rands):
        token += hexa[r]
        if i in [3, 5, 7, 9]:
            token += "-"
    return token


def _get_sherrif_id(data: JSONObject) -> str:
    """Extracts the sheriff verification ID from the response.

    Args:
        data: The data of the user-machine response.

    Returns:
        The verification ID.

    Raises:
        Exception: If the response holds no ID.
    """
    if "id" in data:
        return data["id"]
    raise Exception("Error: No verification ID returned in user-machine response")


def _validate_sherrif_id(device_token: str, workflow_id: str) -> None:  # noqa: PLR0912, PLR0915 -- one verification flow; split in the later refactor
    """Handles Robinhood's verification workflow, including email, SMS, and app-based approvals.

    Args:
        device_token: The device token of the login.
        workflow_id: The ID of the verification workflow the login response named.

    Raises:
        Exception: If Robinhood returns no verification machine data.
        TimeoutError: If the verification is not approved in time.
    """
    pathfinder_url = "https://api.robinhood.com/pathfinder/user_machine/"

    # Try a simpler payload first
    machine_payload = {
        "device_id": device_token,
        "flow": "suv",
        "input": {"workflow_id": workflow_id},
    }

    # Use direct request for verification
    try:
        response = httpx2.post(
            pathfinder_url, json=machine_payload, timeout=16, follow_redirects=True
        )

        machine_data = response.json() if response.status_code == HTTPStatus.OK else None
    except Exception as e:
        logger.info(
            "Error during verification request: POST %s failed (%s)",
            redact_url(pathfinder_url),
            type(e).__name__,
        )
        machine_data = None

    if not machine_data:
        raise Exception("Failed to get verification machine data from Robinhood")

    machine_id = _get_sherrif_id(machine_data)
    inquiries_url = f"https://api.robinhood.com/pathfinder/inquiries/{machine_id}/user_view/"

    start_time = time.time()

    while time.time() - start_time < _CHALLENGE_POLL_SECONDS:
        time.sleep(5)

        # Use direct request for better error handling
        try:
            poll_response = httpx2.get(inquiries_url, timeout=10, follow_redirects=True)

            if poll_response.status_code == HTTPStatus.OK:
                inquiries_response = poll_response.json()
            else:
                continue

        except Exception as e:
            logger.info(
                "Error polling verification status: GET %s failed (%s)",
                redact_url(inquiries_url),
                type(e).__name__,
            )
            continue

        if not inquiries_response:  # Handle case where response is None
            logger.error("Error: No response from Robinhood API. Retrying...")
            continue

        if "context" in inquiries_response and "sheriff_challenge" in inquiries_response["context"]:
            challenge = inquiries_response["context"]["sheriff_challenge"]
            challenge_type = challenge["type"]
            challenge_status = challenge["status"]
            challenge_id = challenge["id"]
            if challenge_type == "prompt":
                logger.warning("Please check your Robinhood app to approve this login...")
                logger.info("Waiting for app approval (will fall back to SMS after timeout)")

                prompt_url = f"https://api.robinhood.com/push/{challenge_id}/get_prompts_status/"
                prompt_start_time = time.time()

                while time.time() - prompt_start_time < _APP_APPROVAL_SECONDS:
                    time.sleep(15)
                    try:
                        prompt_challenge_status = request_get(url=prompt_url)
                        if (
                            prompt_challenge_status
                            and prompt_challenge_status.get("challenge_status") == "validated"
                        ):
                            logger.info("App approval successful!")
                            break
                    except Exception as e:
                        # Handle rate limiting specifically
                        if "429" in str(e) or "Too Many Requests" in str(e):
                            logger.info("Rate limited by Robinhood, waiting longer...")
                            time.sleep(20)  # Wait longer for rate limit to reset
                        else:
                            time.sleep(5)  # Regular retry delay
                else:
                    # After timeout, automatically fall back to SMS
                    logger.info("App approval timed out. Switching to SMS verification...")
                    fallback_payload = {"sequence": 0, "user_input": {"status": "fallback"}}
                    try:
                        fallback_response = httpx2.post(
                            inquiries_url, json=fallback_payload, timeout=10, follow_redirects=True
                        )

                        if fallback_response.status_code == HTTPStatus.OK:
                            fallback_data = fallback_response.json()
                            if (
                                "context" in fallback_data
                                and "sheriff_challenge" in fallback_data["context"]
                            ):
                                new_challenge = fallback_data["context"]["sheriff_challenge"]
                                if new_challenge["type"] == "sms":
                                    logger.info("Successfully switched to SMS verification")
                                    challenge = new_challenge
                                    challenge_type = challenge["type"]
                                    challenge_status = challenge["status"]
                                    challenge_id = challenge["id"]
                                else:
                                    logger.warning(
                                        "Warning: Fallback didn't switch to SMS, continuing..."
                                    )
                            else:
                                logger.warning(
                                    "Warning: Unexpected fallback response, continuing..."
                                )
                        else:
                            logger.warning("Warning: SMS fallback failed, continuing...")
                    except Exception as e:
                        logger.warning(
                            "Warning: Error triggering SMS fallback: POST %s failed (%s), continuing...",
                            redact_url(inquiries_url),
                            type(e).__name__,
                        )

                # If still on prompt after fallback attempt, continue polling
                if challenge_type == "prompt":
                    logger.info("Continuing to wait for app approval...")

            if challenge_status == "validated":
                logger.info("Verification successful!")
                break  # Stop polling once verification is complete

            if challenge_type in ["sms", "email"] and challenge_status == "issued":
                user_code = input(
                    f"Enter the {challenge_type} verification code sent to your device: "
                )
                challenge_url = f"https://api.robinhood.com/challenge/{challenge_id}/respond/"
                challenge_payload = {"response": user_code}

                # Use direct request to submit SMS code
                try:
                    challenge_response = httpx2.post(
                        challenge_url, json=challenge_payload, timeout=10, follow_redirects=True
                    )

                    if challenge_response.status_code == HTTPStatus.OK:
                        sms_result = challenge_response.json()
                        if sms_result.get("status") == "validated":
                            logger.info("SMS verification successful!")

                            # Finalize the workflow by posting a continue signal
                            try:
                                finalize_payload = {
                                    "sequence": 1,
                                    "user_input": {"status": "continue"},
                                }
                                finalize_response = httpx2.post(
                                    inquiries_url,
                                    json=finalize_payload,
                                    timeout=10,
                                    follow_redirects=True,
                                )
                                if finalize_response.status_code == HTTPStatus.OK:
                                    finalize_data = finalize_response.json()
                                    if (
                                        finalize_data.get("type_context", {}).get("result")
                                        == "workflow_status_approved"
                                    ):
                                        logger.info("Verification workflow approved!")
                                else:
                                    logger.warning(
                                        "Warning: Workflow finalization failed with status %s",
                                        finalize_response.status_code,
                                    )
                            except Exception as e:
                                logger.warning(
                                    "Warning: Error finalizing workflow: POST %s failed (%s)",
                                    redact_url(inquiries_url),
                                    type(e).__name__,
                                )

                            return  # Exit verification function immediately after success
                        logger.warning(
                            "Warning: SMS verification failed: POST %s returned status %s",
                            redact_url(challenge_url),
                            challenge_response.status_code,
                        )
                    elif challenge_response.status_code == HTTPStatus.BAD_REQUEST:
                        try:
                            error_data = challenge_response.json()
                            error_msg = error_data.get(
                                "detail", error_data.get("error", "Unknown error")
                            )
                            logger.error("Error: SMS submission failed (400 Bad Request)")
                            if "already been used" in str(error_msg).lower():
                                logger.warning(
                                    "This code may have already been used. Please wait for a new code."
                                )
                            elif "invalid" in str(error_msg).lower():
                                logger.warning(
                                    "The verification code appears to be invalid. Please double-check and try again."
                                )
                        except (json.JSONDecodeError, UnicodeDecodeError, AttributeError):
                            logger.error(
                                "Error: SMS submission failed with status 400 - Invalid request format"
                            )
                    else:
                        logger.error(
                            "Error: SMS submission failed with status %s",
                            challenge_response.status_code,
                        )

                except Exception as e:
                    logger.info(
                        "Error submitting SMS code: POST %s failed (%s)",
                        redact_url(challenge_url),
                        type(e).__name__,
                    )

                # Fall back to original method if direct request fails
                challenge_response = request_post(url=challenge_url, payload=challenge_payload)
                if challenge_response and challenge_response.get("status") == "validated":
                    return  # Exit verification function immediately after success

    # **Now poll the workflow status to confirm final approval**
    inquiries_url = f"https://api.robinhood.com/pathfinder/inquiries/{machine_id}/user_view/"

    retry_attempts = 5  # Allow up to 5 retries in case of 500 errors
    while time.time() - start_time < _WORKFLOW_APPROVAL_SECONDS:
        try:
            inquiries_payload = {"sequence": 0, "user_input": {"status": "continue"}}
            inquiries_response = request_post(
                url=inquiries_url, payload=inquiries_payload, json=True
            )
            if inquiries_response is None:
                # The TypeError that `in` on None raised; #6 changes how a failed request reports.
                raise TypeError("the workflow status request returned no data")
            if (
                "type_context" in inquiries_response
                and inquiries_response["type_context"]["result"] == "workflow_status_approved"
            ):
                logger.info("Verification successful!")
                return
            time.sleep(5)  # **Increase delay between requests to prevent rate limits**
        except (httpx2.HTTPError, httpx2.InvalidURL) as e:
            time.sleep(5)
            logger.info(
                "API request failed: POST %s failed (%s)",
                redact_url(inquiries_url),
                type(e).__name__,
            )
            retry_attempts -= 1
            if retry_attempts == 0:
                raise TimeoutError("Max retries reached. Authentication status uncertain.") from e
            logger.info("Retrying workflow status check...")
            continue

        if not inquiries_response:  # Handle None response
            time.sleep(5)
            logger.error("Error: No response from Robinhood API. Retrying...")
            retry_attempts -= 1
            if retry_attempts == 0:
                raise TimeoutError("Max retries reached. Authentication status uncertain.")
            continue

        workflow_status = inquiries_response.get("verification_workflow", {}).get("workflow_status")

        if workflow_status == "workflow_status_approved":
            logger.info("Workflow status approved! Proceeding with login...")
            return
        if workflow_status == "workflow_status_internal_pending":
            logger.info("Still waiting for Robinhood to finalize login approval...")
        else:
            retry_attempts -= 1
            if retry_attempts == 0:
                raise TimeoutError("Max retries reached. Authentication status uncertain.")

    raise TimeoutError(
        "Authentication timeout reached. Please try again or check your verification method."
    )


def login(  # noqa: PLR0912, PLR0913, PLR0915 -- public signature and one login flow; reshaped in the later refactor
    username: str | None = None,
    password: str | None = None,
    *,
    expires_in: int = 86400,
    scope: str = "internal",
    store_session: bool = True,
    mfa_code: str | None = None,
    session_path: str | os.PathLike[str] = "",
    session_name: str = "",
    force_sms: bool = False,
    gr_token: str | None = None,
) -> JSONObject | None:
    """Logs in to Robinhood, handling multi-factor verification and the stored session.

    With ``store_session``, a valid session in the session file
    ``<session_path>/robinhood<session_name>.session.json`` is reused without a new login,
    and a new login's tokens are saved there with mode 0600. A file in another format is
    removed, and the login proceeds.

    Args:
        username: The Robinhood username. Asked for on standard input if not given.
        password: The Robinhood password. Asked for without echo if not given.
        expires_in: The number of seconds the access token lasts.
        scope: The scope of the access token.
        store_session: If True, reuse and save the session in the session file. If False,
            an existing session file is deleted.
        mfa_code: A multi-factor authentication code to send with the login request.
        session_path: The directory of the session file. A relative path is taken from
            the current directory. Defaults to ``~/.tokens``.
        session_name: The text between 'robinhood' and '.session.json' in the session
            file's name, to keep several sessions apart.
        force_sms: If True, ask for the verification challenge by SMS.
        gr_token: A CAPTCHA token to send with the login request. Without one, a warning
            is logged, and the login may fail if Robinhood asks for a CAPTCHA.

    Returns:
        The login response's data, holding ``access_token``, ``token_type`` and
        ``refresh_token``, or None if the login failed. A reused session returns a
        dictionary of the stored tokens with the ``expires_in`` and ``scope`` arguments.
    """
    logger.info("Starting login process...")
    data_dir = Path.home() / ".tokens"

    if session_path:
        data_dir = Path(session_path)
        if not data_dir.is_absolute():
            data_dir = Path(os.path.normpath(Path.cwd() / data_dir))

    if not data_dir.exists():
        data_dir.mkdir(parents=True)

    creds_file = f"robinhood{session_name}.session.json"
    session_file = data_dir / creds_file

    # Try to load existing device token, or generate new one
    device_token: str | None = None
    if session_file.is_file() and store_session:
        try:
            # Any JSON value: the isinstance check below narrows it to an object.
            stored: JSONObject | list[Any] | str | float | None = json.loads(
                session_file.read_text(encoding="utf-8")
            )
            # Validate session file format - should have required fields
            expected_fields = ["device_token", "access_token", "token_type", "refresh_token"]
            if not isinstance(stored, dict) or not any(
                field in stored for field in expected_fields
            ):
                logger.info(
                    "Unrecognized session file format detected, removing and regenerating..."
                )
                session_file.unlink()
            elif "device_token" in stored:
                device_token = stored["device_token"]
                logger.info("Using existing device token...")
        except (json.JSONDecodeError, UnicodeDecodeError) as e:
            logger.info("Corrupted session file detected, removing and regenerating: %s", e)
            with contextlib.suppress(OSError):
                session_file.unlink()

    if not device_token:
        device_token = generate_device_token()
        logger.info("Generated new device token...")

    url = login_url()

    # Generate request ID for this login attempt
    request_id = str(uuid.uuid4())

    # 2025 API structure - matches web client exactly
    login_payload: JSONObject = {
        "device_token": device_token,
        "client_id": "c82SH0WZOsabOXGP2sxqcj34FxkvfnWRZBKlBjFS",
        "create_read_only_secondary_token": True,
        "expires_in": expires_in,
        "grant_type": "password",
        "scope": scope,
        "token_request_path": "/login/",
        "username": username,
        "password": password,
        "try_passkeys": False,
        "request_id": request_id,
        "gr_key": "6Leq-w4qAAAAAEAT7gwYSJ21_sYIejmG73oR3fAO",
    }

    # Add CAPTCHA token if provided
    if gr_token:
        login_payload["gr_token"] = gr_token
    else:
        logger.warning("Warning: No CAPTCHA token provided. Login may fail if CAPTCHA is required.")

    if force_sms:
        login_payload["challenge_type"] = "sms"

    if mfa_code:
        login_payload["mfa_code"] = mfa_code
    # If authentication has been stored in the session file then load it. Stops login server from being pinged so much.
    if session_file.is_file():
        # **Load cached authentication session if available**
        if store_session:
            try:
                stored = json.loads(session_file.read_text(encoding="utf-8"))
                # Validate session file format and required fields
                required_fields = [
                    "access_token",
                    "token_type",
                    "refresh_token",
                    "device_token",
                ]
                if not isinstance(stored, dict) or not all(
                    field in stored for field in required_fields
                ):
                    logger.info(
                        "Invalid session file format detected, removing and logging in normally..."
                    )
                    session_file.unlink()
                    set_login_state(False)
                    update_session("Authorization", None)
                else:
                    access_token: str = stored["access_token"]
                    token_type: str = stored["token_type"]
                    refresh_token: str = stored["refresh_token"]
                    login_payload["device_token"] = stored["device_token"]
                    set_login_state(True)
                    update_session("Authorization", f"{token_type} {access_token}")
                    # Try to load account profile to check that authorization token is still valid.
                    res = request_get(
                        positions_url(), "pagination", {"nonzero": "true"}, jsonify_data=False
                    )
                    # Raises exception if response code is not 200.
                    _raise_for_status(res)
                    return {
                        "access_token": access_token,
                        "token_type": token_type,
                        "expires_in": expires_in,
                        "scope": scope,
                        "detail": f"logged in using authentication in {creds_file}",
                        "backup_code": None,
                        "refresh_token": refresh_token,
                    }
            except (json.JSONDecodeError, UnicodeDecodeError) as session_error:
                logger.error("ERROR: Corrupted session file detected, removing: %s", session_error)
                with contextlib.suppress(OSError):
                    session_file.unlink()
                set_login_state(False)
                update_session("Authorization", None)
            except Exception:
                logger.error(
                    "ERROR: There was an issue loading session file. Authentication may be expired - logging in normally."
                )
                set_login_state(False)
                update_session("Authorization", None)
        else:
            session_file.unlink()

    # **Attempt to login normally**
    if not username:
        username = input("Robinhood username: ")
        login_payload["username"] = username
    if not password:
        password = getpass.getpass("Robinhood password: ")
        login_payload["password"] = password

    # Use direct request for reliable response handling
    status_code = None
    try:
        direct_response = httpx2.post(url, json=login_payload, timeout=16, follow_redirects=True)
        status_code = direct_response.status_code
        logger.info("Login request - Status: %s", status_code)

        if direct_response.status_code == HTTPStatus.FORBIDDEN:
            try:
                data = direct_response.json()
                if "verification_workflow" in data:
                    logger.info("Verification required")
                else:
                    logger.info("403 Forbidden - POST %s", redact_url(url))
            except (json.JSONDecodeError, UnicodeDecodeError, TypeError):
                logger.info(
                    "403 Forbidden - Could not parse response from POST %s", redact_url(url)
                )
                data = None
        else:
            try:
                data = direct_response.json()
            except Exception as json_error:
                logger.info("Failed to parse response as JSON: %s", json_error)
                data = None

    except Exception as direct_error:
        logger.info(
            "Login request failed: POST %s failed (%s)",
            redact_url(url),
            type(direct_error).__name__,
        )
        data = None

    if data:
        try:
            if "verification_workflow" in data:
                logger.info("Verification required, handling challenge...")
                workflow_id = data["verification_workflow"]["id"]
                _validate_sherrif_id(device_token, workflow_id)

                # Reattempt login after verification
                logger.info("Retrying login after successful verification...")
                logger.info("Waiting a moment for Robinhood to process verification...")
                time.sleep(3)  # Give Robinhood time to process the verification

                # Try login retry up to 3 times with increasing delays
                max_retries = 3
                for attempt in range(max_retries):
                    try:
                        retry_response = httpx2.post(
                            url, json=login_payload, timeout=16, follow_redirects=True
                        )
                        logger.info(
                            "Re-login attempt %s - Status: %s",
                            attempt + 1,
                            retry_response.status_code,
                        )

                        if retry_response.status_code == HTTPStatus.OK:
                            data = retry_response.json()
                            status_code = retry_response.status_code
                            logger.info("Re-login success")
                            break
                        if retry_response.status_code == HTTPStatus.FORBIDDEN:
                            retry_data = retry_response.json()
                            if "verification_workflow" in retry_data:
                                workflow_status = retry_data["verification_workflow"].get(
                                    "workflow_status"
                                )
                                logger.info("Workflow status: %s", workflow_status)

                                if workflow_status == "workflow_status_internal_pending":
                                    if attempt < max_retries - 1:
                                        wait_time = (attempt + 1) * 2  # 2, 4, 6 seconds
                                        logger.info(
                                            "Verification still processing, waiting %s seconds...",
                                            wait_time,
                                        )
                                        time.sleep(wait_time)
                                        continue
                                    logger.info(
                                        "Verification processing timeout, but proceeding anyway..."
                                    )
                                    data = None
                                    break
                                logger.info("Unexpected workflow status: %s", workflow_status)
                                data = None
                                break
                            logger.info(
                                "Re-login failed with status %s", retry_response.status_code
                            )
                            data = None
                            break
                        logger.info("Re-login failed with status %s", retry_response.status_code)
                        data = None
                        break

                    except Exception as e:
                        logger.info(
                            "Re-login request failed: POST %s failed (%s)",
                            redact_url(url),
                            type(e).__name__,
                        )
                        data = None
                        break

            # Check if login was successful and contains required fields
            if data and "access_token" in data and "token_type" in data:
                token = "{} {}".format(data["token_type"], data["access_token"])
                update_session("Authorization", token)
                set_login_state(True)

                if store_session and "refresh_token" in data:
                    fd = os.open(session_file, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
                    with os.fdopen(fd, "w", encoding="utf-8") as f:
                        json.dump(
                            {
                                "token_type": data["token_type"],
                                "access_token": data["access_token"],
                                "refresh_token": data["refresh_token"],
                                "device_token": login_payload["device_token"],
                            },
                            f,
                        )

                return data
            # Handle specific error responses
            if data:
                logger.info(
                    "Login failed: POST %s returned status %s", redact_url(url), status_code
                )
            else:
                logger.info("Login failed: No response from server")
            return None
        except TimeoutError as timeout_e:
            logger.info("Authentication timeout: %s", timeout_e)
            logger.warning("Verification did not complete in time. Please try logging in again.")
            return None
        except Exception as e:
            logger.info("Error during login verification: %s", e)
            return None

    logger.warning("Login failed. Check credentials and try again.")
    return None


def refresh_token(refresh_token: str) -> JSONObject | None:
    """Gets a new access token with a refresh token, and uses it for later requests.

    Args:
        refresh_token: The refresh token from a login.

    Returns:
        The response's data, holding the new ``access_token``, or None if the refresh
        failed.
    """
    url = login_url()

    refresh_payload = {
        "grant_type": "refresh_token",
        "refresh_token": refresh_token,
        "client_id": "c82SH0WZOsabOXGP2sxqcj34FxkvfnWRZBKlBjFS",
    }

    try:
        data = request_post(url, refresh_payload, json=True)
        if data and "access_token" in data:
            token = "{} {}".format(data["token_type"], data["access_token"])
            update_session("Authorization", token)
            set_login_state(True)
            return data
        logger.warning("Failed to refresh token. Please login again.")
        return None
    except Exception as e:
        logger.info("Error refreshing token: %s", e)
        return None


@login_required
def logout() -> None:
    """Logs out of Robinhood by clearing the session's authorization."""
    set_login_state(False)
    update_session("Authorization", None)


def login_url() -> str:
    """Returns the URL of the OAuth token endpoint, for logging in."""
    return "https://api.robinhood.com/oauth2/token/"


def challenge_url(challenge_id: str) -> str:
    """Returns the URL to answer a verification challenge.

    Args:
        challenge_id: The challenge's ID.

    Returns:
        The URL.
    """
    return f"https://api.robinhood.com/challenge/{challenge_id}/respond/"
