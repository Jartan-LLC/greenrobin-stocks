#!/usr/bin/env python3
"""
Modern Robinhood Login Example (2025)

This example demonstrates the updated login flow with:
- Persistent device tokens (reduces 2FA prompts)  
- Force SMS 2FA option
- CAPTCHA support
- Proper 2025 API compliance

Requirements:
- Valid Robinhood credentials
- CAPTCHA solving service (optional but recommended for reliability)
"""

import os
import robin_stocks.robinhood as r
from dotenv import load_dotenv

# Load environment variables
load_dotenv()

def get_captcha_solution():
    """
    Integrate your CAPTCHA solving service here.
    
    For automation, you can use services like:
    - 2captcha.com
    - anticaptcha.com  
    - capmonster.cloud
    
    For manual testing, you can skip this and handle CAPTCHA manually.
    """
    # Example integration (replace with your service):
    # import requests
    # response = requests.post('https://2captcha.com/in.php', {
    #     'key': 'YOUR_API_KEY',
    #     'method': 'userrecaptcha',
    #     'googlekey': '6Leq-w4qAAAAAEAT7gwYSJ21_sYIejmG73oR3fAO',
    #     'pageurl': 'https://robinhood.com'
    # })
    # return response.text.split('|')[1] if response.text.startswith('OK|') else None
    
    print("CAPTCHA solving not implemented. You may need to solve manually if prompted.")
    return None

def main():
    username = os.environ.get('ROBINHOOD_USERNAME')
    password = os.environ.get('ROBINHOOD_PASSWORD')
    
    if not username or not password:
        print("Please set ROBINHOOD_USERNAME and ROBINHOOD_PASSWORD environment variables")
        return
    
    # Option 1: Normal login (will reuse device token, reducing 2FA prompts)
    print("=== Normal Login ===")
    login_result = r.login(
        username=username,
        password=password,
        store_session=True  # This enables device token persistence
    )
    
    if login_result:
        print("✅ Login successful!")
        print(f"Access token expires in: {login_result.get('expires_in', 'Unknown')} seconds")
        r.logout()
    else:
        print("❌ Login failed")
        return
    
    # Option 2: Force SMS 2FA (useful if you prefer SMS over app notifications)
    print("\n=== Force SMS 2FA Login ===")
    login_result = r.login(
        username=username,
        password=password,
        force_sms=True,  # This forces SMS-based 2FA
        store_session=True
    )
    
    if login_result:
        print("✅ SMS 2FA login successful!")
        r.logout()
    else:
        print("❌ SMS 2FA login failed")
    
    # Option 3: Login with CAPTCHA support (most reliable for automation)
    print("\n=== Login with CAPTCHA Support ===")
    captcha_token = get_captcha_solution()
    
    login_result = r.login(
        username=username,
        password=password,
        gr_token=captcha_token,  # Provide CAPTCHA solution
        store_session=True
    )
    
    if login_result:
        print("✅ CAPTCHA-supported login successful!")
        
        # Example: Get account info to verify login works
        try:
            profile = r.profiles.load_account_profile()
            if profile:
                print(f"Account verified: {profile.get('account_number', 'Unknown')}")
        except Exception as e:
            print(f"Account verification failed: {e}")
        
        r.logout()
    else:
        print("❌ CAPTCHA-supported login failed")

if __name__ == "__main__":
    main()