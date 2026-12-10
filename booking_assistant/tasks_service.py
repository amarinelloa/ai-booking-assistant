"""
Google Tasks integration: the agent can leave a follow-up task for the staff
when a client needs something the bot cannot solve.

Google Tasks needs user (OAuth) credentials. Authorize once with:

    python scripts/authorize_google_tasks.py
"""

from __future__ import annotations

import datetime as dt

from booking_assistant import config

SCOPES = ["https://www.googleapis.com/auth/tasks"]


def connect_tasks(interactive: bool = False):
    """Return a Google Tasks API client.

    With `interactive=True` a browser window opens to authorize the app the
    first time. The web app always uses `interactive=False`.
    """
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials
    from google_auth_oauthlib.flow import InstalledAppFlow
    from googleapiclient.discovery import build

    token_file = config.GOOGLE_TASKS_TOKEN_FILE
    creds = None
    if token_file.exists():
        creds = Credentials.from_authorized_user_file(str(token_file), SCOPES)

    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        elif interactive:
            flow = InstalledAppFlow.from_client_secrets_file(str(config.GOOGLE_TASKS_CLIENT_SECRET_FILE), SCOPES)
            creds = flow.run_local_server(port=0)
        else:
            raise RuntimeError("Google Tasks is not authorized. Run: python scripts/authorize_google_tasks.py")
        token_file.write_text(creds.to_json(), encoding="utf-8")

    return build("tasks", "v1", credentials=creds, cache_discovery=False)


def create_follow_up_task(
    reason: str,
    conversation_summary: str = "",
    client_name: str = "",
    client_email: str = "",
) -> tuple[bool, str]:
    """Create a staff task. Returns (ok, task title or error message)."""
    reason = (reason or "").strip()
    if not reason:
        return False, "A reason is required to create the task."

    title = f"Client follow-up: {reason}"
    notes = (
        f"Created by the booking assistant: {dt.datetime.now():%Y-%m-%d %H:%M}\n"
        f"Client: {client_name.strip() or 'Not provided'}\n"
        f"Email: {client_email.strip() or 'Not provided'}\n"
        f"Reason: {reason}\n\n"
        f"Conversation summary:\n{conversation_summary.strip() or 'Not provided'}"
    )
    try:
        service = connect_tasks(interactive=False)
        created = service.tasks().insert(tasklist="@default", body={"title": title, "notes": notes}).execute()
    except Exception as error:
        return False, str(error)
    return True, created.get("title") or title
