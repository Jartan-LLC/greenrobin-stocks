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


def _validate_sherrif_id(device_token: str, workflow_id: str, prefer_sms: bool = False):
    """Handles Robinhood's verification workflow, including email, SMS, and app-based approvals."""
    pathfinder_url = "https://api.robinhood.com/pathfinder/user_machine/"
    
    # Try a simpler payload first
    machine_payload = {'device_id': device_token, 'flow': 'suv', 'input': {'workflow_id': workflow_id}}
    
    # Use direct request for verification
    import requests
    try:
        response = requests.post(pathfinder_url, json=machine_payload, timeout=16)
        
        if response.status_code == 200:
            machine_data = response.json()
        elif response.status_code == 500 and prefer_sms:
            # If SMS forcing fails, try without it
            machine_payload = {'device_id': device_token, 'flow': 'suv', 'input': {'workflow_id': workflow_id}}
            response = requests.post(pathfinder_url, json=machine_payload, timeout=16)
            if response.status_code == 200:
                machine_data = response.json()
            else:
                machine_data = None
        else:
            machine_data = None
    except Exception as e:
        print(f"Error during verification request: {e}")
        machine_data = None

    if not machine_data:
        raise Exception("Failed to get verification machine data from Robinhood")
    
    machine_id = _get_sherrif_id(machine_data)
    inquiries_url = f"https://api.robinhood.com/pathfinder/inquiries/{machine_id}/user_view/"

    start_time = time.time()
    
    polling_delay = 5  # Start with 5 seconds
    while time.time() - start_time < 60:  # 1-minute timeout
        time.sleep(polling_delay)
        
        # Use direct request for better error handling
        try:
            import requests
            poll_response = requests.get(inquiries_url, timeout=10)
            
            if poll_response.status_code == 200:
                inquiries_response = poll_response.json()
                polling_delay = 5  # Reset delay on success
            elif poll_response.status_code == 429:
                print("Rate limited during verification polling, backing off...")
                polling_delay = min(polling_delay * 2, 30)  # Exponential backoff up to 30s
                time.sleep(polling_delay)
                continue
            else:
                continue
                
        except Exception as e:
            if "429" in str(e) or "Too Many Requests" in str(e):
                print("Rate limited during verification polling, backing off...")
                polling_delay = min(polling_delay * 2, 30)  # Exponential backoff up to 30s
                time.sleep(polling_delay)
            else:
                print(f"Error polling verification status: {e}")
                time.sleep(5)
            continue

        if not inquiries_response:  # Handle case where response is None
            print("Error: No response from Robinhood API. Retrying...")
            continue

        if "context" in inquiries_response and "sheriff_challenge" in inquiries_response["context"]:
            challenge = inquiries_response["context"]["sheriff_challenge"]
            challenge_type = challenge["type"]
            challenge_status = challenge["status"]
            challenge_id = challenge["id"]
            if challenge_type == "prompt":
                print("Please check your Robinhood app to approve this login...")
                print("Waiting 1 minute for app approval (will offer SMS option after that)")
                
                prompt_url = f"https://api.robinhood.com/push/{challenge_id}/get_prompts_status/"
                prompt_start_time = time.time()
                sms_offered = False
                
                while time.time() - prompt_start_time < 60:  # Wait 1 minute for app approval
                    time.sleep(10)  # Increased delay to reduce rate limiting
                    try:
                        prompt_challenge_status = request_get(url=prompt_url)
                        if prompt_challenge_status and prompt_challenge_status.get("challenge_status") == "validated":
                            print("App approval successful!")
                            break
                    except Exception as e:
                        # Handle rate limiting specifically
                        if "429" in str(e) or "Too Many Requests" in str(e):
                            print("Rate limited by Robinhood, waiting longer...")
                            time.sleep(20)  # Wait longer for rate limit to reset
                        else:
                            time.sleep(5)  # Regular retry delay
                else:
                    # After 1 minute, offer SMS option
                    if not sms_offered:
                        print("\n1 minute elapsed without app approval.")
                        user_choice = input("Would you like to switch to SMS verification? (y/N): ").strip().lower()
                        
                        if user_choice in ['y', 'yes']:
                            print("Switching to SMS verification...")
                            # Try to trigger SMS fallback
                            fallback_payload = {
                                "sequence": 0,
                                "user_input": {"status": "fallback"}
                            }
                            try:
                                import requests
                                fallback_response = requests.post(inquiries_url, json=fallback_payload, timeout=10)
                                
                                if fallback_response.status_code == 200:
                                    fallback_data = fallback_response.json()
                                    if "context" in fallback_data and "sheriff_challenge" in fallback_data["context"]:
                                        new_challenge = fallback_data["context"]["sheriff_challenge"]
                                        if new_challenge["type"] == "sms":
                                            print("Successfully switched to SMS verification")
                                            challenge = new_challenge
                                            challenge_type = challenge["type"]
                                            challenge_status = challenge["status"]
                                            challenge_id = challenge["id"]
                                            sms_offered = True
                                            # Continue to SMS handling below
                                        else:
                                            print("Warning: Fallback didn't switch to SMS, continuing to wait for app approval...")
                                    else:
                                        print("Warning: Unexpected fallback response, continuing to wait for app approval...")
                                else:
                                    print("Warning: SMS fallback failed, continuing to wait for app approval...")
                            except Exception as e:
                                print(f"Warning: Error triggering SMS fallback: {e}, continuing to wait for app approval...")
                        else:
                            print("Continuing to wait for app approval...")
                
                # Continue waiting for prompt if SMS wasn't chosen or failed
                if challenge_type == "prompt":
                    print("Waiting for app approval...")
                    retry_count = 0
                    while True:
                        # Exponential backoff: 10, 15, 20, 25, 30 seconds max
                        wait_time = min(10 + (retry_count * 5), 30)
                        time.sleep(wait_time)
                        try:
                            prompt_challenge_status = request_get(url=prompt_url)
                            if prompt_challenge_status and prompt_challenge_status.get("challenge_status") == "validated":
                                print("App approval successful!")
                                break
                            retry_count += 1
                        except Exception as e:
                            retry_count += 1
                            if "429" in str(e) or "Too Many Requests" in str(e):
                                print("Rate limited by Robinhood, backing off...")
                                time.sleep(30)  # Extended wait for rate limit reset
                            else:
                                time.sleep(10)
                    break

            if challenge_status == "validated":
                print("Verification successful!")
                break  # Stop polling once verification is complete

            if challenge_type in ["sms", "email"] and challenge_status == "issued":
                user_code = input(f"Enter the {challenge_type} verification code sent to your device: ")
                challenge_url = f"https://api.robinhood.com/challenge/{challenge_id}/respond/"
                challenge_payload = {"response": user_code}
                
                # Use direct request to submit SMS code
                try:
                    import requests
                    challenge_response = requests.post(challenge_url, json=challenge_payload, timeout=10)
                    
                    if challenge_response.status_code == 200:
                        sms_result = challenge_response.json()
                        if sms_result.get("status") == "validated":
                            print("SMS verification successful!")
                            
                            # Finalize the workflow by posting a continue signal
                            try:
                                import requests
                                finalize_payload = {
                                    "sequence": 1,
                                    "user_input": {"status": "continue"}
                                }
                                finalize_response = requests.post(inquiries_url, json=finalize_payload, timeout=10)
                                if finalize_response.status_code == 200:
                                    finalize_data = finalize_response.json()
                                    if finalize_data.get("type_context", {}).get("result") == "workflow_status_approved":
                                        print("Verification workflow approved!")
                                else:
                                    print(f"Warning: Workflow finalization failed with status {finalize_response.status_code}")
                            except Exception as e:
                                print(f"Warning: Error finalizing workflow: {e}")
                            
                            return  # Exit verification function immediately after success
                        else:
                            print(f"Warning: SMS verification failed: {sms_result}")
                    elif challenge_response.status_code == 400:
                        try:
                            error_data = challenge_response.json()
                            error_msg = error_data.get("detail", error_data.get("error", "Unknown error"))
                            print(f"Error: SMS submission failed (400 Bad Request): {error_msg}")
                            if "already been used" in str(error_msg).lower():
                                print("This code may have already been used. Please wait for a new code.")
                            elif "invalid" in str(error_msg).lower():
                                print("The verification code appears to be invalid. Please double-check and try again.")
                        except:
                            print(f"Error: SMS submission failed with status 400 - Invalid request format")
                    else:
                        print(f"Error: SMS submission failed with status {challenge_response.status_code}")
                        try:
                            error_data = challenge_response.json()
                            print(f"Response details: {error_data}")
                        except:
                            print(f"Response text: {challenge_response.text}")
                        
                except Exception as e:
                    print(f"Error submitting SMS code: {e}")
                    
                # Fall back to original method if direct request fails
                challenge_response = request_post(url=challenge_url, payload=challenge_payload)
                if challenge_response and challenge_response.get("status") == "validated":
                    return  # Exit verification function immediately after success

    # **Now poll the workflow status to confirm final approval**
    inquiries_url = f"https://api.robinhood.com/pathfinder/inquiries/{machine_id}/user_view/"
    
    retry_attempts = 5  # Allow up to 5 retries in case of 500 errors
    while time.time() - start_time < 60:  # 1-minute timeout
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
                raise TimeoutError("Max retries reached. Authentication status uncertain.")
            print("Retrying workflow status check...")
            continue

        if not inquiries_response:  # Handle None response
            time.sleep(5)
            print("Error: No response from Robinhood API. Retrying...")
            retry_attempts -= 1
            if retry_attempts == 0:
                raise TimeoutError("Max retries reached. Authentication status uncertain.")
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
                raise TimeoutError("Max retries reached. Authentication status uncertain.")

    raise TimeoutError("Authentication timeout reached. Please try again or check your verification method.")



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
                # Validate pickle file format - should have required fields
                expected_fields = ['device_token', 'access_token', 'token_type', 'refresh_token']
                if not isinstance(pickle_data, dict) or not any(field in pickle_data for field in expected_fields):
                    print("Legacy pickle file format detected, removing and regenerating...")
                    os.remove(pickle_path)
                elif 'device_token' in pickle_data:
                    device_token = pickle_data['device_token']
                    print("Using existing device token...")
        except (pickle.UnpicklingError, EOFError, ValueError) as e:
            print(f"Corrupted pickle file detected, removing and regenerating: {e}")
            try:
                os.remove(pickle_path)
            except OSError:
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

    # Check if user wants SMS upfront (maintaining current behavior)
    if force_sms:
        print("Warning: force_sms parameter is deprecated. SMS will be offered as fallback during verification.")

    user_choice = input("Would you like to use SMS verification instead of app approval? (y/N): ").strip().lower()
    prefer_sms = user_choice in ['y', 'yes']

    if prefer_sms:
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
                    # Validate pickle file format and required fields
                    required_fields = ['access_token', 'token_type', 'refresh_token', 'device_token']
                    if not isinstance(pickle_data, dict) or not all(field in pickle_data for field in required_fields):
                        print("Invalid pickle file format detected, removing and logging in normally...")
                        os.remove(pickle_path)
                        set_login_state(False)
                        update_session('Authorization', None)
                    else:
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
            except (pickle.UnpicklingError, EOFError, ValueError) as pickle_error:
                    print(f"ERROR: Corrupted pickle file detected, removing: {pickle_error}", file=get_output())
                    try:
                        os.remove(pickle_path)
                    except OSError:
                        pass
                    set_login_state(False)
                    update_session('Authorization', None)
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

    # Use direct request for reliable response handling
    import requests
    try:
        direct_response = requests.post(url, json=login_payload, timeout=16)
        print(f"Login request - Status: {direct_response.status_code}")
        
        if direct_response.status_code == 403:
            try:
                data = direct_response.json()
                if 'verification_workflow' in data:
                    print(f"Verification required - Workflow ID: {data['verification_workflow']['id']}")
                else:
                    print(f"403 Forbidden - Response: {direct_response.text}")
            except:
                print(f"403 Forbidden - Could not parse response: {direct_response.text}")
        else:
            try:
                data = direct_response.json()
            except Exception as json_error:
                print(f"Failed to parse response as JSON: {json_error}")
                data = None
            
    except Exception as direct_error:
        print(f"Login request failed: {direct_error}")
        data = None

    if data:
        try:
            if 'verification_workflow' in data:
                print("Verification required, handling challenge...")
                workflow_id = data['verification_workflow']['id']
                _validate_sherrif_id(device_token, workflow_id, prefer_sms)

                # Reattempt login after verification
                print("Retrying login after successful verification...")
                print("Waiting a moment for Robinhood to process verification...")
                time.sleep(3)  # Give Robinhood time to process the verification
                
                # Try login retry up to 3 times with increasing delays
                max_retries = 3
                for attempt in range(max_retries):
                    try:
                        import requests
                        retry_response = requests.post(url, json=login_payload, timeout=16)
                        print(f"Re-login attempt {attempt + 1} - Status: {retry_response.status_code}")
                        
                        if retry_response.status_code == 200:
                            data = retry_response.json()
                            print("Re-login success")
                            break
                        elif retry_response.status_code == 403:
                            retry_data = retry_response.json()
                            if 'verification_workflow' in retry_data:
                                workflow_status = retry_data['verification_workflow'].get('workflow_status')
                                print(f"Workflow status: {workflow_status}")
                                
                                if workflow_status == "workflow_status_internal_pending":
                                    if attempt < max_retries - 1:
                                        wait_time = (attempt + 1) * 2  # 2, 4, 6 seconds
                                        print(f"Verification still processing, waiting {wait_time} seconds...")
                                        time.sleep(wait_time)
                                        continue
                                    else:
                                        print("Verification processing timeout, but proceeding anyway...")
                                        data = None
                                        break
                                else:
                                    print(f"Unexpected workflow status: {workflow_status}")
                                    data = None
                                    break
                            else:
                                print(f"Re-login failed with status {retry_response.status_code}")
                                data = None
                                break
                        else:
                            print(f"Re-login failed with status {retry_response.status_code}")
                            data = None
                            break
                            
                    except Exception as e:
                        print(f"Re-login request failed: {e}")
                        data = None
                        break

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
        except TimeoutError as timeout_e:
            print(f"Authentication timeout: {timeout_e}")
            print("Verification did not complete in time. Please try logging in again.")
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
