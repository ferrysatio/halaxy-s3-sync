import os
import requests
from dotenv import load_dotenv
import time

load_dotenv()

AUTH_URL = "https://au-api.halaxy.com/main/oauth/token"
CLIENT_ID = os.getenv("CLIENT_ID")
CLIENT_SECRET = os.getenv("CLIENT_SECRET")

class TokenManager:
    def __init__(self):
        self.token = None
        self.expiry_time = 0

    def get_token(self):
        """Fetch a new token if expired or not set."""
        if not self.token or time.time() >= self.expiry_time:
            self._generate_token()
        return self.token

    def _generate_token(self):
        """Generate a new OAuth token."""
        response = requests.post(
            AUTH_URL,
            headers={"Content-Type": "application/x-www-form-urlencoded"},
            data={
                "client_id": CLIENT_ID,
                "client_secret": CLIENT_SECRET,
                "grant_type": "client_credentials",
            },
        )
        response.raise_for_status()
        token_data = response.json()
        self.token = token_data["access_token"]
        self.expiry_time = time.time() + token_data["expires_in"] - 60
        print("Generated new token.")

# Singleton instance of TokenManager
token_manager = TokenManager()