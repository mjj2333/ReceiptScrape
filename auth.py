import os
import sys
from pathlib import Path

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build

from config import SCOPES, get_app_data_dir

TOKEN_FILE = "token.json"
CREDENTIALS_FILE = "credentials.json"


def _get_credentials_path() -> Path:
    """Find credentials.json — check app data dir first, then app bundle."""
    app_data = get_app_data_dir() / CREDENTIALS_FILE
    if app_data.exists():
        return app_data

    # When running from source or PyInstaller bundle
    if getattr(sys, "frozen", False):
        bundle_dir = Path(sys._MEIPASS)
    else:
        bundle_dir = Path(__file__).parent

    bundled = bundle_dir / CREDENTIALS_FILE
    if bundled.exists():
        return bundled

    return app_data  # Will fail with a clear error


def _get_token_path() -> Path:
    return get_app_data_dir() / TOKEN_FILE


def get_credentials() -> Credentials | None:
    """Load existing credentials from disk, refreshing if needed."""
    token_path = _get_token_path()
    if not token_path.exists():
        return None

    creds = Credentials.from_authorized_user_file(str(token_path), SCOPES)
    if creds and creds.expired and creds.refresh_token:
        try:
            creds.refresh(Request())
            _save_token(creds)
        except Exception:
            return None
    if creds and creds.valid:
        return creds
    return None


def authenticate() -> Credentials:
    """Run the full OAuth2 flow. Opens a browser for user consent."""
    creds_path = _get_credentials_path()
    if not creds_path.exists():
        raise FileNotFoundError(
            f"credentials.json not found.\n\n"
            f"Expected location: {creds_path}\n\n"
            f"To set up:\n"
            f"1. Go to https://console.cloud.google.com/\n"
            f"2. Create a project (or select an existing one)\n"
            f"3. Enable the Gmail API\n"
            f"4. Create OAuth 2.0 credentials (Desktop app)\n"
            f"5. Download the JSON and save it as:\n"
            f"   {creds_path}"
        )

    flow = InstalledAppFlow.from_client_secrets_file(str(creds_path), SCOPES)
    creds = flow.run_local_server(port=0)
    _save_token(creds)
    return creds


def _save_token(creds: Credentials):
    with open(_get_token_path(), "w") as f:
        f.write(creds.to_json())


def build_gmail_service(creds: Credentials):
    """Build and return a Gmail API service object."""
    return build("gmail", "v1", credentials=creds)


def sign_out():
    """Remove stored token."""
    token_path = _get_token_path()
    if token_path.exists():
        token_path.unlink()


def is_signed_in() -> bool:
    """Check if we have valid credentials."""
    return get_credentials() is not None
