"""
Create a demo client so you can try the private area right away.

    python scripts/seed_demo_data.py

Demo login:  user number U000001  /  password demo1234
Its private notes are in knowledge_base/profiles/U000001.md (fictional).
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from booking_assistant import client_store  # noqa: E402

DEMO_SID = "demo-client"
DEMO_PASSWORD = "demo1234"


def main() -> None:
    client_store.init_db()
    client = client_store.get_client(DEMO_SID)
    if client is None:
        client = client_store.save_client(
            DEMO_SID,
            first_name="Jordan",
            last_name="Demo",
            phone="+1 555 0100",
            email="jordan.demo@example.com",
            profile_file="U000001.md",
        )
    client_store.set_client_password(DEMO_SID, DEMO_PASSWORD)
    print(f"Demo client ready: user number {client['user_number']}, password {DEMO_PASSWORD}")
    if client["user_number"] != "U000001":
        print("Note: the database already had clients, so the demo got a different number.")


if __name__ == "__main__":
    main()
