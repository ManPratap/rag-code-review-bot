"""
Optional: GitHub App authentication (JWT + installation token).

You don't need this for local dev — a GITHUB_TOKEN personal access
token (configured in app/core/config.py) is enough to clone repos,
read PRs, and post comments. This module exists for when you outgrow
that: a GitHub App gets higher rate limits and per-repo scoped
permissions instead of a token tied to your whole personal account.

Not wired into the app by default. To use it, generate a private key
for your GitHub App, set GITHUB_APP_ID + GITHUB_PRIVATE_KEY_PATH in
.env, and swap `Auth.Token(...)` for `get_installation_token(...)` in
app/services/github_service.py.
"""

import time
import jwt as pyjwt
import requests

from app.core.config import settings


def _app_jwt() -> str:
    with open(settings.github_private_key_path, "r") as f:
        private_key = f.read()

    now = int(time.time())
    payload = {
        "iat": now - 60,
        "exp": now + (9 * 60),  # GitHub caps this at 10 minutes
        "iss": settings.github_app_id,
    }
    return pyjwt.encode(payload, private_key, algorithm="RS256")


def get_installation_token(installation_id: str) -> str:
    """Exchanges the App's JWT for a short-lived installation access token."""
    app_jwt = _app_jwt()
    resp = requests.post(
        f"https://api.github.com/app/installations/{installation_id}/access_tokens",
        headers={
            "Authorization": f"Bearer {app_jwt}",
            "Accept": "application/vnd.github+json",
        },
        timeout=10,
    )
    resp.raise_for_status()
    return resp.json()["token"]
