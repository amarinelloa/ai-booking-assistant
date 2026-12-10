"""
Command-line admin tool.

    python -m booking_assistant.admin_cli list
    python -m booking_assistant.admin_cli show U000001
    python -m booking_assistant.admin_cli create --first-name Alex --last-name Smith
    python -m booking_assistant.admin_cli set-password U000001
    python -m booking_assistant.admin_cli set-questions U000001 0
"""

from __future__ import annotations

import argparse
import getpass
import uuid

from booking_assistant import client_store, config


def _get(user_number: str) -> dict:
    client = client_store.get_client_by_user_number(user_number)
    if not client:
        raise SystemExit(f"No client with user number {user_number}")
    return client


def _name(client: dict) -> str:
    return " ".join(p for p in (client.get("first_name"), client.get("last_name")) if p) or "(no name)"


def cmd_list(_: argparse.Namespace) -> None:
    clients = client_store.list_clients()
    if not clients:
        print("No clients yet.")
        return
    print(f"{'Number':<10} {'Name':<30} {'Type':<11} {'Phone':<16} Password")
    print("-" * 80)
    for c in clients:
        has_password = "yes" if c.get("password_hash") else "no"
        phone = (c.get("phone") or "-")[:16]
        print(f"{c['user_number']:<10} {_name(c)[:30]:<30} {c['client_type']:<11} {phone:<16} {has_password}")


def cmd_show(args: argparse.Namespace) -> None:
    client = _get(args.user_number)
    summary = client_store.get_client_summary(client["sid"], config.QUESTION_WINDOW_SECONDS) or {}
    print(f"User number:  {client['user_number']}")
    print(f"Name:         {_name(client)}")
    print(f"Type:         {client['client_type']}")
    print(f"Phone:        {client.get('phone') or '-'}")
    print(f"Email:        {client.get('email') or '-'}")
    print(f"Profile file: {client.get('profile_file') or '-'}")
    print(f"Questions:    {summary.get('recent_questions')} recent, {summary.get('total_questions')} total")
    print("Bookings:")
    for b in summary.get("bookings") or []:
        print(f"  #{b['id']} {b['date']} {b['time']} [{b['status']}]")
    if not summary.get("bookings"):
        print("  none")


def cmd_create(args: argparse.Namespace) -> None:
    sid = uuid.uuid4().hex
    client = client_store.save_client(
        sid, first_name=args.first_name, last_name=args.last_name, phone=args.phone, email=args.email
    )
    client_store.mark_client_registered(sid)
    print(f"Created client {client['user_number']} ({_name(client)}).")
    print(f"Set a password with: python -m booking_assistant.admin_cli set-password {client['user_number']}")


def cmd_set_password(args: argparse.Namespace) -> None:
    client = _get(args.user_number)
    password = getpass.getpass("New password: ")
    if password != getpass.getpass("Repeat password: "):
        raise SystemExit("Passwords do not match.")
    client_store.set_client_password(client["sid"], password)
    print(f"Password updated for {client['user_number']}.")


def cmd_set_questions(args: argparse.Namespace) -> None:
    client = _get(args.user_number)
    client_store.set_recent_questions(client["sid"], config.QUESTION_WINDOW_SECONDS, args.count)
    print(f"Recent questions for {client['user_number']} set to {args.count}.")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Manage booking-assistant clients.")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("list", help="list all clients").set_defaults(func=cmd_list)

    show = sub.add_parser("show", help="show one client")
    show.add_argument("user_number")
    show.set_defaults(func=cmd_show)

    create = sub.add_parser("create", help="create a registered client")
    create.add_argument("--first-name", default="")
    create.add_argument("--last-name", default="")
    create.add_argument("--phone", default="")
    create.add_argument("--email", default="")
    create.set_defaults(func=cmd_create)

    password = sub.add_parser("set-password", help="set a client's password")
    password.add_argument("user_number")
    password.set_defaults(func=cmd_set_password)

    questions = sub.add_parser("set-questions", help="set the recent question count (rate limit)")
    questions.add_argument("user_number")
    questions.add_argument("count", type=int)
    questions.set_defaults(func=cmd_set_questions)

    return parser


def main() -> None:
    client_store.init_db()
    args = build_parser().parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
