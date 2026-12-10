"""
Authorize Google Tasks once and list your current tasks.

    python scripts/authorize_google_tasks.py

Needs an OAuth "Desktop app" client file (GOOGLE_TASKS_CLIENT_SECRET_FILE,
default credentials_tasks.json). A browser window opens to sign in, and the
resulting token is saved to GOOGLE_TASKS_TOKEN_FILE (default token_tasks.json)
so the web app can create follow-up tasks without asking again.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from booking_assistant.tasks_service import connect_tasks  # noqa: E402


def main() -> None:
    service = connect_tasks(interactive=True)
    tasks = service.tasks().list(tasklist="@default").execute().get("items", [])
    print("Google Tasks is authorized.\n")
    print("Your tasks:" if tasks else "Your default task list is empty.")
    for task in tasks:
        print(f"  - {task.get('title')} ({task.get('status')})")


if __name__ == "__main__":
    main()
