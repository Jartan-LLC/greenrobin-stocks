import getpass
import os
import pickle
import secrets
import time
import uuid
from robin_stocks.robinhood.helper import *
from robin_stocks.robinhood.urls import *

def generate_device_token():
    """Generates a cryptographically secure device token."""
    rands = [secrets.randbelow(256) for _ in range(16)]
    hexa = [str(hex(i + 256)).lstrip("0x")[1:] for i in range(256)]
    token = ""
    for i, r in enumerate(rands):
        token += hexa[r]
        if i in [3, 5, 7, 9]:
            token += "-"
    return token


def _get_sherrif_id(data):
    """Extracts the sheriff verification ID from the response."""
    if "id" in data:
        return data["id"]
    raise Exception("Error: No verification ID returned in user-machine response")


def _validate_sherrif_id(device_token: str, workflow_id: str, force_sms: bool = False):
    """Handles Robinhood's verification workflow, including email, SMS, and app-based approvals."""
    print("Starting verification process...")
    pathfinder_url = "https://api.robinhood.com/pathfinder/user_machine/"
    machine_payload = {'device_id': device_token, 'flow': 'suv', 'input': {'workflow_id': workflow_id}}
    if force_sms:
        machine_payload['input']['challenge_type'] = 'sms'
    machine_data = request_post(url=pathfinder_url, payload=machine_payload, json=True)

    machine_id = _get_sherrif_id(machine_data)
    inquiries_url = f"https://api.robinhood.com/pathfinder/inquiries/{machine_id}/user_view/"

    start_time = time.time()
    
    while time.time() - start_time < 120:  # 2-minute timeout
        time.sleep(5)
        inquiries_response = request_get(inquiries_url)

        if not inquiries_response:  # Handle case where response is None
            print("Error: No response from Robinhood API. Retrying...")
            continue

        if "context" in inquiries_response and "sheriff_challenge" in inquiries_response["context"]:
            challenge = inquiries_response["context"]["sheriff_challenge"]
            challenge_type = challenge["type"]
            challenge_status = challenge["status"]
            challenge_id = challenge["id"]
            if challenge_type == "prompt":
                print("Check robinhood app for device approvals method...")
                prompt_url = f"https://api.robinhood.com/push/{challenge_id}/get_prompts_status/"
                while True:
                    time.sleep(5)
                    prompt_challenge_status = request_get(url=prompt_url)
                    if prompt_challenge_status["challenge_status"] == "validated":
                        break
                break

            if challenge_status == "validated":
                print("Verification successful!")
                break  # Stop polling once verification is complete

            if challenge_type in ["sms", "email"] and challenge_status == "issued":
                user_code = input(f"Enter the {challenge_type} verification code sent to your device: ")
                challenge_url = f"https://api.robinhood.com/challenge/{challenge_id}/respond/"
                challenge_payload = {"response": user_code}
                challenge_response = request_post(url=challenge_url, payload=challenge_payload)

                if challenge_response.get("status") == "validated":
                    break

    # **Now poll the workflow status to confirm final approval**
    inquiries_url = f"https://api.robinhood.com/pathfinder/inquiries/{machine_id}/user_view/"
    
    retry_attempts = 5  # Allow up to 5 retries in case of 500 errors
    while time.time() - start_time < 120:  # 2-minute timeout 
        try:
            inquiries_payload = {"sequence": 0, "user_input": {"status": "continue"}}
            inquiries_response = request_post(url=inquiries_url, payload=inquiries_payload,json=True)
            if "type_context" in inquiries_response and inquiries_response["type_context"]["result"] == "workflow_status_approved":
                print("Verification successful!")
                return
            else:
                time.sleep(5)  # **Increase delay between requests to prevent rate limits**
        except requests.exceptions.RequestException as e:
            time.sleep(5)
            print(f"API request failed: {e}")
            retry_attempts -= 1
            if retry_attempts == 0:
                raise TimeoutError("Max retries reached. Assuming login approved and proceeding.")
            print("Retrying workflow status check...")
            continue

        if not inquiries_response:  # Handle None response
            time.sleep(5)
            print("Error: No response from Robinhood API. Retrying...")
            retry_attempts -= 1
            if retry_attempts == 0:
                raise TimeoutError("Max retries reached. Assuming login approved and proceeding.")
            continue

        workflow_status = inquiries_response.get("verification_workflow", {}).get("workflow_status")

        if workflow_status == "workflow_status_approved":
            print("Workflow status approved! Proceeding with login...")
            return
        elif workflow_status == "workflow_status_internal_pending":
            print("Still waiting for Robinhood to finalize login approval...")
        else:
            retry_attempts -= 1
            if retry_attempts == 0:
                raise TimeoutError("Max retries reached. Assuming login approved and proceeding.")

    raise TimeoutError("Timeout reached. Assuming login is approved and proceeding.")



def login(username=None, password=None, expiresIn=86400, scope='internal', store_session=True, mfa_code=None, pickle_path="", pickle_name="", force_sms=False, gr_token=None):
    """Handles the login process to Robinhood, including multi-factor authentication, session persistence, and verification handling."""
    print("Starting login process...")
    home_dir = os.path.expanduser("~")
    data_dir = os.path.join(home_dir, ".tokens")

    if pickle_path:
        if not os.path.isabs(pickle_path):
            pickle_path = os.path.normpath(os.path.join(os.getcwd(), pickle_path))
        data_dir = pickle_path

    if not os.path.exists(data_dir):
        os.makedirs(data_dir)

    creds_file = "robinhood" + pickle_name + ".pickle"
    pickle_path = os.path.join(data_dir, creds_file)
    
    # Try to load existing device token, or generate new one
    device_token = None
    if os.path.isfile(pickle_path) and store_session:
        try:
            with open(pickle_path, 'rb') as f:
                pickle_data = pickle.load(f)
                if 'device_token' in pickle_data:
                    device_token = pickle_data['device_token']
                    print("Using existing device token...")
        except:
            pass
    
    if not device_token:
        device_token = generate_device_token()
        print("Generated new device token...")

    url = login_url()
    
    # Generate request ID for this login attempt
    request_id = str(uuid.uuid4())
    
    # 2025 API structure - matches web client exactly
    login_payload = {
        "device_token": device_token,
        "client_id": "c82SH0WZOsabOXGP2sxqcj34FxkvfnWRZBKlBjFS",
        "create_read_only_secondary_token": True,
        "expires_in": expiresIn,
        "grant_type": "password",
        "scope": scope,
        "token_request_path": "/login/",
        "username": username,
        "password": password,
        "try_passkeys": False,
        "request_id": request_id,
        "gr_key": "6Leq-w4qAAAAAEAT7gwYSJ21_sYIejmG73oR3fAO"
    }
    
    # Add CAPTCHA token if provided
    if gr_token:
        login_payload["gr_token"] = gr_token
    else:
        print("Warning: No CAPTCHA token provided. Login may fail if CAPTCHA is required.")
    
    if force_sms:
        login_payload['challenge_type'] = 'sms'

    if mfa_code:
        login_payload['mfa_code'] = mfa_code
    # If authentication has been stored in pickle file then load it. Stops login server from being pinged so much.
    if os.path.isfile(pickle_path):
        # **Load cached authentication session if available**
        if store_session:
            try:
                with open(pickle_path, 'rb') as f:
                    pickle_data = pickle.load(f)
                    access_token = pickle_data['access_token']
                    token_type = pickle_data['token_type']
                    refresh_token = pickle_data['refresh_token']
                    pickle_device_token = pickle_data['device_token']
                    login_payload['device_token'] = pickle_device_token
                    set_login_state(True)
                    update_session(
                            'Authorization', '{0} {1}'.format(token_type, access_token))
                    # Try to load account profile to check that authorization token is still valid.
                    res = request_get(
                        positions_url(), 'pagination', {'nonzero': 'true'}, jsonify_data=False)
                    # Raises exception if response code is not 200.
                    res.raise_for_status()
                    return({'access_token': access_token, 'token_type': token_type,
                            'expires_in': expiresIn, 'scope': scope, 
                            'detail': 'logged in using authentication in {0}'.format(creds_file),
                            'backup_code': None, 'refresh_token': refresh_token})
            except Exception:
                    print(
                        "ERROR: There was an issue loading pickle file. Authentication may be expired - logging in normally.", file=get_output())
                    set_login_state(False)
                    update_session('Authorization', None)
        else:
            os.remove(pickle_path)

    # **Attempt to login normally**
    if not username:
        username = input("Robinhood username: ")
        login_payload['username'] = username
    if not password:
        password = getpass.getpass("Robinhood password: ")
        login_payload['password'] = password

    # Make direct request for debugging
    import requests
    try:
        print(f"DEBUG: Making direct request to {url}")
        print(f"DEBUG: Payload keys: {list(login_payload.keys())}")
        
        # Use requests directly to see what happens
        direct_response = requests.post(url, json=login_payload, timeout=16)
        print(f"DEBUG: Direct response status code: {direct_response.status_code}")
        print(f"DEBUG: Direct response headers: {dict(direct_response.headers)}")
        print(f"DEBUG: Direct response text: {direct_response.text}")
        
        try:
            data = direct_response.json()
            print(f"DEBUG: Direct parsed JSON response: {data}")
        except Exception as json_error:
            print(f"DEBUG: Failed to parse direct response as JSON: {json_error}")
            data = None
            
    except Exception as direct_error:
        print(f"DEBUG: Direct request failed: {direct_error}")
        data = None
        
    # Also try with the original helper function
    print("DEBUG: Now trying with original helper function...")
    try:
        raw_response = request_post(url, login_payload, json=True, jsonify_data=False)
        
        # Debug: Log the raw response for troubleshooting  
        if raw_response:
            print(f"DEBUG: Helper response status code: {raw_response.status_code}")
            print(f"DEBUG: Helper response headers: {dict(raw_response.headers)}")
            print(f"DEBUG: Helper response text: {raw_response.text}")
        else:
            print("DEBUG: Helper returned None")
    except Exception as helper_error:
        print(f"DEBUG: Helper function failed: {helper_error}")

    if data:
        try:
            if 'verification_workflow' in data:
                print("Verification required, handling challenge...")
                workflow_id = data['verification_workflow']['id']
                _validate_sherrif_id(device_token, workflow_id, force_sms)

                # Reattempt login after verification
                raw_response = request_post(url, login_payload, json=True, jsonify_data=False)
                if raw_response:
                    print(f"DEBUG: Re-login status code: {raw_response.status_code}")
                    try:
                        data = raw_response.json()
                        print(f"DEBUG: Re-login response: {data}")
                    except:
                        print("DEBUG: Failed to parse re-login response as JSON")
                        data = None
                else:
                    data = None

            # Check if login was successful and contains required fields
            if data and 'access_token' in data and 'token_type' in data:
                token = '{0} {1}'.format(data['token_type'], data['access_token'])
                update_session('Authorization', token)
                set_login_state(True)

                if store_session and 'refresh_token' in data:
                    with open(pickle_path, 'wb') as f:
                        pickle.dump({'token_type': data['token_type'],
                                     'access_token': data['access_token'],
                                     'refresh_token': data['refresh_token'],
                                     'device_token': login_payload['device_token']}, f)
                
                print("Login successful!")
                return data
            else:
                # Handle specific error responses
                if data:
                    if 'detail' in data:
                        print(f"Login failed: {data['detail']}")
                    elif 'error' in data:
                        print(f"Login failed: {data['error']}")
                    elif 'non_field_errors' in data:
                        print(f"Login failed: {data['non_field_errors']}")
                    else:
                        print(f"Login failed: Unexpected response format - {data}")
                else:
                    print("Login failed: No response from server")
                return None
        except Exception as e:
            print(f"Error during login verification: {e}")
            return None

    print("Login failed. Check credentials and try again.")
    return None


def refresh_token(refresh_token):
    """Refreshes an expired access token using the refresh token."""
    url = login_url()
    
    refresh_payload = {
        "grant_type": "refresh_token",
        "refresh_token": refresh_token,
        "client_id": "c82SH0WZOsabOXGP2sxqcj34FxkvfnWRZBKlBjFS"
    }
    
    try:
        data = request_post(url, refresh_payload, json=True)
        if data and 'access_token' in data:
            token = '{0} {1}'.format(data['token_type'], data['access_token'])
            update_session('Authorization', token)
            set_login_state(True)
            print("Token refreshed successfully.")
            return data
        else:
            print("Failed to refresh token. Please login again.")
            return None
    except Exception as e:
        print(f"Error refreshing token: {e}")
        return None


@login_required
def logout():
    """Logs out from Robinhood by clearing session data."""
    set_login_state(False)
    update_session('Authorization', None)
    print("Logged out successfully.")
