"""OAuth 2.0 authorization using the public Google Cloud SDK client."""
from __future__ import annotations

import json
import sys
from typing import Optional

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow

from .config import Config, OAUTH_CLIENT_CONFIG, PUBLIC_SCOPES


def get_credentials(config: Config, *, login: bool = False, verbose: bool = False) -> Credentials:
    """Load valid credentials, refreshing or re-authorizing when needed."""
    info = config.load_token_info()
    creds: Optional[Credentials] = None
    if info:
        try:
            creds = Credentials.from_authorized_user_info(info, PUBLIC_SCOPES)
        except Exception:
            creds = None

    if creds and creds.valid:
        return creds

    if creds and creds.expired and creds.refresh_token:
        try:
            creds.refresh(Request())
            config.save_token(creds.to_json())
            if verbose:
                print("[auth] token refreshed", file=sys.stderr)
            return creds
        except Exception as exc:
            if verbose:
                print(f"[auth] refresh failed: {exc}", file=sys.stderr)
            creds = None

    if creds and not login:
        # Silent mode: return invalid creds; caller decides.
        return creds

    if not login and not info:
        raise RuntimeError("Not authorized. Run `colabclient auth` first.")

    flow = InstalledAppFlow.from_client_config(OAUTH_CLIENT_CONFIG, PUBLIC_SCOPES)
    creds = flow.run_local_server(
        port=0,
        prompt="consent",
        access_type="offline",
        open_browser=True,
        authorization_prompt_message="\nOpen this URL in your browser to authorize Colab:\n{url}\n",
        success_message="Authorization complete. You can close this window.",
    )
    config.save_token(creds.to_json())
    if verbose:
        print("[auth] token saved", file=sys.stderr)
    return creds


def logout(config: Config) -> None:
    config.clear_token()
    config.clear_state()
