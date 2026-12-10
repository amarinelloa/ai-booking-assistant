"""
The Gemini agent and the tools it can call.

Gemini uses "automatic function calling": we pass plain Python functions as
tools, the SDK reads their names, type hints and docstrings, and when the
model decides to call one, the SDK runs it and sends the result back to the
model. The docstrings below are therefore part of the prompt.

Tools that touch a client's data are built per browser session (see
`build_session_tools`) so each one is bound to the right visitor.
"""

from __future__ import annotations

import datetime as dt
from collections.abc import Callable

from booking_assistant import bookings, calendar_service, client_store, config, email_service, tasks_service
from booking_assistant.instructions import build_system_instructions
from booking_assistant.knowledge_base import find_profile_file, read_profile, search_knowledge_base

_genai_client = None


def _get_genai_client():
    """Create the Gemini client on first use (so tests and imports need no API key)."""
    global _genai_client
    if _genai_client is None:
        from google import genai

        if not config.GOOGLE_API_KEY:
            raise RuntimeError("GOOGLE_API_KEY is not set. Add it to your .env file.")
        _genai_client = genai.Client(api_key=config.GOOGLE_API_KEY)
    return _genai_client


def _full_name(client: dict | None) -> str:
    client = client or {}
    return " ".join(p for p in (client.get("first_name"), client.get("last_name")) if p) or "client"


# --- Tools that do not depend on the visitor -------------------------------------------


def current_date() -> str:
    """Return today's date and weekday. Use it whenever you need to confirm what day it is."""
    today = calendar_service.today()
    return f"Today is {calendar_service.WEEKDAYS[today.weekday()]}, {today.isoformat()}."


def check_availability(date: str) -> list[str]:
    """Return the free appointment times for a date.

    Args:
        date: the day to check, in YYYY-MM-DD format (for example 2026-05-12).
    """
    try:
        day = dt.date.fromisoformat(date)
    except ValueError:
        return ["ERROR: invalid date. Use the YYYY-MM-DD format."]
    if day < calendar_service.today():
        return [f"ERROR: {date} is in the past."]
    if day.weekday() >= 5:
        return [f"We are closed on {calendar_service.WEEKDAYS[day.weekday()]}s."]

    free = calendar_service.get_free_slots(date)
    if free is None:
        return ["ERROR: the calendar is not reachable right now. Please try again later."]
    return free or ["No free times on this day."]


# --- Tools bound to one browser session --------------------------------------------------


def build_session_tools(browser_sid: str) -> list[Callable]:
    """Return the tools that act on behalf of the visitor using this browser."""

    def logged_in_client() -> dict | None:
        client_sid = client_store.get_session_client_sid(browser_sid)
        return client_store.get_client(client_sid) if client_sid else None

    def acting_sid() -> str:
        """The logged-in client's sid, or the browser's own sid for anonymous visitors."""
        return client_store.get_session_client_sid(browser_sid) or browser_sid

    def login_required_message() -> str | None:
        if logged_in_client():
            return None
        pending = client_store.get_pending_user_number(browser_sid)
        if pending:
            return (
                f"LOGIN_REQUIRED: the user number {pending} is already known. "
                "Ask only for the password. [input:password]"
            )
        return (
            "LOGIN_REQUIRED: ask whether the client wants to log in to their private area. "
            "If yes, ask for their user number first, then the password."
        )

    def private_area_status() -> str:
        """Check whether this visitor is logged in to the private area, and what to ask next."""
        client = logged_in_client()
        if client:
            return f"LOGGED_IN: the private area is open for {_full_name(client)}."
        if client_store.get_pending_user_number(browser_sid):
            return login_required_message() or ""
        known = client_store.get_client(browser_sid)
        if known and known.get("password_hash"):
            return "LOGGED_OUT: known browser. Ask only for the password. [input:password]"
        return "LOGGED_OUT: ask for the user number first, then the password."

    def log_in(password: str = "", user_number: str = "") -> str:
        """Log the visitor in to their private area.

        Call it with only `user_number` when the client gives their number (it is
        remembered), and with `password` once they give it.

        Args:
            password: the client's password.
            user_number: the client's user number, for example U000001.
        """
        user_number = user_number.strip().upper()
        password = password.strip()

        if user_number and not password:
            if not client_store.get_client_by_user_number(user_number):
                return f"ERROR: user number {user_number} does not exist. Ask the client to check it."
            client_store.set_pending_user_number(browser_sid, user_number)
            return f"User number {user_number} saved. Now ask for the password. [input:password]"
        if not password:
            return "ERROR: a password is required. [input:password]"

        known = client_store.get_client(browser_sid) or {}
        number = (
            user_number
            or client_store.get_pending_user_number(browser_sid)
            or (known.get("user_number") if known.get("password_hash") else None)
        )
        if not number:
            return "ERROR: ask for the user number first."
        client_store.set_pending_user_number(browser_sid, number)

        # Lock the user number, not the browser: a new browser must not reset the count.
        lock_key = f"client:{number}"
        window = config.LOGIN_LOCK_MINUTES * 60
        wait = client_store.lockout_seconds_left(lock_key, config.LOGIN_MAX_ATTEMPTS, window)
        if wait:
            minutes = -(-wait // 60)
            return (
                f"ERROR: too many wrong passwords. This account is locked for {minutes} more minute(s). "
                "Ask the client to try again later. Do not ask for the password now."
            )
        client = client_store.authenticate(number, password)
        if not client:
            client_store.record_login_failure(lock_key, window)
            return "ERROR: wrong user number or password. Ask for the password again. [input:password]"
        client_store.clear_login_failures(lock_key)

        client_sid = str(client["sid"])
        client_store.set_session_client(browser_sid, client_sid)
        client_store.merge_client_session(browser_sid, client_sid)
        client_store.set_pending_user_number(browser_sid, None)
        active = client_store.get_bookings(client_sid)
        return (
            f"SUCCESS: logged in as {_full_name(client)}. Active bookings: {len(active)}. "
            "You can now answer private questions. [input:text]"
        )

    def log_out() -> str:
        """Close the private area on this browser."""
        client_store.log_out_session(browser_sid)
        return "SUCCESS: logged out of the private area."

    def book_appointment(date: str, time: str, client_name: str) -> str:
        """Book an appointment once the client has chosen a free time.

        Args:
            date: YYYY-MM-DD, for example 2026-05-12.
            time: HH:MM, for example 11:00. Must be one of the free times.
            client_name: the client's full name.
        """
        if not calendar_service.is_valid_date(date):
            return "ERROR: invalid date. Use the YYYY-MM-DD format."
        user_number = (logged_in_client() or {}).get("user_number")
        result, _ = bookings.book(acting_sid(), date, time, client_name, user_number=user_number)
        if result == bookings.BOOKED:
            return f"SUCCESS: appointment booked for {client_name} on {date} at {time}."
        if result == bookings.TAKEN:
            return f"ERROR: {date} at {time} is no longer free. Check availability again."
        if result == bookings.UNREACHABLE:
            return "ERROR: the calendar is not reachable right now."
        if result == bookings.NEEDS_CONTACT:
            return (
                "ERROR: a phone number or email is required before booking. Ask the client for one, "
                "save it with update_client_data, then call book_appointment again."
            )
        return "ERROR: the appointment could not be saved in the calendar."

    def cancel_appointment(date: str, time: str) -> str:
        """Cancel one of the logged-in client's appointments (only after they confirm).

        Args:
            date: date of the appointment, YYYY-MM-DD.
            time: time of the appointment, HH:MM.
        """
        if blocked := login_required_message():
            return blocked
        _, message = bookings.cancel(acting_sid(), date, time)
        return message

    def reschedule_appointment(current_date: str, current_time: str, new_date: str, new_time: str) -> str:
        """Move one of the logged-in client's appointments (only after they confirm).

        Args:
            current_date: date of the existing appointment, YYYY-MM-DD.
            current_time: time of the existing appointment, HH:MM.
            new_date: new date, YYYY-MM-DD.
            new_time: new time, HH:MM. Must be a free time on the new date.
        """
        if blocked := login_required_message():
            return blocked
        _, message = bookings.reschedule(acting_sid(), current_date, current_time, new_date, new_time)
        return message

    def get_my_appointments() -> str:
        """List the logged-in client's upcoming appointments, read from the database."""
        if blocked := login_required_message():
            return blocked
        active = client_store.get_bookings(acting_sid())
        if not active:
            return "The client has no active appointments."
        lines = [f"{i}. {b['date']} at {b['time']}" for i, b in enumerate(active, start=1)]
        return f"The client has {len(active)} active appointment(s):\n" + "\n".join(lines)

    def update_client_data(first_name: str = "", last_name: str = "", phone: str = "", email: str = "") -> str:
        """Save the client's contact details. Call it whenever they give or correct any of them.
        Leave unknown fields empty.

        Args:
            first_name: first name.
            last_name: last name.
            phone: phone number.
            email: email address.
        """
        if not any((first_name, last_name, phone, email)):
            return "ERROR: give at least one field."
        if email and not client_store.is_valid_email(email):
            return "ERROR: that email address does not look valid. Ask the client again."
        if phone and not client_store.is_valid_phone(phone):
            return "ERROR: that phone number does not look valid. Ask the client again."
        client_store.save_client(
            acting_sid(), first_name=first_name, last_name=last_name, phone=phone.strip(), email=email.strip()
        )
        return "SUCCESS: client details saved."

    def get_personal_profile() -> str:
        """Return the logged-in client's private notes, written by the team."""
        if blocked := login_required_message():
            return blocked
        client = logged_in_client() or {}
        file_name = client.get("profile_file") or find_profile_file(client.get("user_number"))
        content = read_profile(file_name) if file_name else None
        if not content:
            return "This client has no notes yet. Suggest contacting the team."
        return f"[Client notes of {_full_name(client)}]\n\n{content}"

    def send_appointment_email(
        email_type: str,
        client_email: str,
        client_name: str,
        date: str,
        time: str,
        new_date: str = "",
        new_time: str = "",
    ) -> str:
        """Email the client a confirmation with a calendar attachment.

        Args:
            email_type: "booking", "cancellation" or "change".
            client_email: the client's email address.
            client_name: the client's full name.
            date: date of the (original) appointment, YYYY-MM-DD.
            time: time of the (original) appointment, HH:MM.
            new_date: only for "change": the new date.
            new_time: only for "change": the new time.
        """
        email_type = email_type.strip().lower()
        client_email = client_email.strip()
        if email_type not in email_service.EMAIL_TYPES:
            return "ERROR: email_type must be 'booking', 'cancellation' or 'change'."
        if not client_store.is_valid_email(client_email):
            return "ERROR: invalid email address. Ask the client again."
        if email_type == "change" and not (new_date and new_time):
            return "ERROR: a change email needs new_date and new_time."

        sid = acting_sid()
        client_store.save_client(sid, email=client_email)
        lookup = (new_date, new_time) if email_type == "change" else (date, time)
        booking = client_store.find_booking(sid, *lookup, active_only=False)
        sent = email_service.send_appointment_email(
            email_type,
            client_email,
            client_name,
            date,
            time,
            new_date,
            new_time,
            event_uid=(booking or {}).get("event_id") or "",
        )
        return "SUCCESS: email sent." if sent else "ERROR: the email could not be sent."

    def create_follow_up_task(
        reason: str, conversation_summary: str = "", client_name: str = "", client_email: str = ""
    ) -> str:
        """Create a task for the team. Only call it after the client explicitly agrees.

        Args:
            reason: a short reason, for example "Question about an invoice".
            conversation_summary: a short, clear summary of the conversation.
            client_name: the client's name, if known.
            client_email: the client's email, if known.
        """
        client = client_store.get_client(acting_sid()) or {}
        ok, detail = tasks_service.create_follow_up_task(
            reason=reason,
            conversation_summary=conversation_summary,
            client_name=client_name or _full_name(client),
            client_email=client_email or client.get("email") or "",
        )
        return (
            f"SUCCESS: task '{detail}' created for the team." if ok else f"ERROR: could not create the task ({detail})."
        )

    return [
        private_area_status,
        log_in,
        log_out,
        book_appointment,
        cancel_appointment,
        reschedule_appointment,
        get_my_appointments,
        update_client_data,
        get_personal_profile,
        send_appointment_email,
        create_follow_up_task,
    ]


def _to_contents(history: list[dict]) -> list:
    """Turn stored messages into Gemini contents. The history must start with a user turn."""
    from google.genai import types

    while history and history[0]["role"] != "user":
        history = history[1:]
    return [types.Content(role=m["role"], parts=[types.Part(text=m["text"])]) for m in history]


def create_chat(browser_sid: str = "terminal", history: list[dict] | None = None):
    """Build a Gemini chat for this browser: a fresh system prompt (today's date,
    logged-in client), all tools, and the earlier messages of the conversation."""
    from google.genai import types

    client_sid = client_store.get_session_client_sid(browser_sid) or browser_sid
    tools = [check_availability, current_date, search_knowledge_base, *build_session_tools(browser_sid)]
    chat_config = types.GenerateContentConfig(
        system_instruction=build_system_instructions(
            client=client_store.get_client(client_sid),
            bookings=client_store.get_bookings(client_sid),
        ),
        tools=tools,
        automatic_function_calling=types.AutomaticFunctionCallingConfig(maximum_remote_calls=10),
    )
    return _get_genai_client().chats.create(
        model=config.GEMINI_MODEL, config=chat_config, history=_to_contents(history or [])
    )


def reply(browser_sid: str, message: str) -> str:
    """Answer one message, with the conversation so far loaded from the database.

    The chat is rebuilt for every message, so the server keeps nothing in memory:
    conversations survive restarts and work with several server processes, and the
    system prompt is always current (the date, and whether the client is logged in).
    """
    max_age = config.CHAT_RETENTION_HOURS * 3600
    history = client_store.get_chat_history(browser_sid, config.CHAT_HISTORY_MESSAGES, max_age)
    chat = create_chat(browser_sid, history)
    answer = calendar_service.fix_weekdays(chat.send_message(message).text or "")
    client_store.add_chat_message(browser_sid, "user", message)
    client_store.add_chat_message(browser_sid, "model", answer)
    return answer


def run_terminal_chat() -> None:
    """Chat with the assistant in the terminal (handy for testing prompts)."""
    client_store.init_db()
    client_store.ensure_session("terminal")
    client_store.clear_chat_history("terminal")
    print("Booking assistant ready. Type 'exit' to quit.\n")
    while True:
        message = input("You: ").strip()
        if message.lower() in {"exit", "quit", "bye"}:
            print("Assistant: Goodbye!")
            break
        if message:
            print(f"Assistant: {reply('terminal', message)}\n")


if __name__ == "__main__":
    run_terminal_chat()
