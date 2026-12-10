"""
Booking workflows shared by the web calendar and the AI agent.

Each function keeps Google Calendar (the source of truth for availability) and
the local database (who booked what) in step.
"""

from __future__ import annotations

import logging
from collections.abc import Iterator
from contextlib import contextmanager

from booking_assistant import calendar_service, client_store

log = logging.getLogger(__name__)


# Results of `book`.
BOOKED = "booked"
TAKEN = "taken"  # someone else has (or is just taking) this time
UNREACHABLE = "unreachable"  # Google Calendar did not answer
FAILED = "failed"  # the calendar refused to create the event
NEEDS_CONTACT = "needs_contact"  # the client has no phone number or email yet


@contextmanager
def hold_slot(date: str, time: str) -> Iterator[bool]:
    """Hold a short lock on one slot while we check it and write to the calendar.

    Without it, two people could both see 10:00 as free and both book it. The lock
    lives in the database, so it works across several server processes. Yields
    False if another request holds the slot right now.
    """
    held = client_store.claim_slot(date, time)
    try:
        yield held
    finally:
        if held:
            client_store.release_slot(date, time)


def book(
    client_sid: str,
    date: str,
    time: str,
    client_name: str,
    user_number: str | None = None,
) -> tuple[str, str | None]:
    """Book a slot if it is still free. Returns (result, calendar event id).

    The client must have a phone number or email first, so the team can reach
    them. This is checked here, in code, not only asked for in the prompt.

    The name is saved on the client only if they have none yet, so a client who
    books for someone else keeps their own name.
    """
    if not client_store.has_contact(client_store.get_client(client_sid)):
        return NEEDS_CONTACT, None
    with hold_slot(date, time) as held:
        if not held:
            return TAKEN, None
        free = calendar_service.get_free_slots(date)
        if free is None:
            return UNREACHABLE, None
        if time not in free:
            return TAKEN, None

        known = client_store.get_client(client_sid) or {}
        if not known.get("first_name"):
            first_name, _, last_name = client_name.strip().partition(" ")
            client_store.save_client(client_sid, first_name=first_name, last_name=last_name)

        event_id = calendar_service.create_event(date, time, client_name, user_number)
        if not event_id:
            return FAILED, None
        client_store.save_booking(client_sid, date, time, client_name, event_id=event_id)
        return BOOKED, event_id


def cancel(client_sid: str, date: str, time: str) -> tuple[bool, str]:
    """Cancel the client's booking at this date and time."""
    booking = client_store.find_booking(client_sid, date, time)
    if not booking:
        return False, "ERROR: no active booking found for that date and time."

    event_id = booking.get("event_id")
    if event_id and not calendar_service.delete_event(event_id):
        return False, "ERROR: could not cancel the booking in the calendar."

    client_store.mark_booking_cancelled(int(booking["id"]))
    return True, "SUCCESS: booking cancelled."


def reschedule(client_sid: str, date: str, time: str, new_date: str, new_time: str) -> tuple[bool, str]:
    """Move the client's booking to a new date and time."""
    booking = client_store.find_booking(client_sid, date, time)
    if not booking:
        return False, "ERROR: no active booking found for that date and time."

    event_id = booking.get("event_id")
    if not event_id:
        return False, "ERROR: this booking has no calendar event. Cancel it and book again."

    with hold_slot(new_date, new_time) as held:
        free = calendar_service.get_free_slots(new_date) if held else []
        if free is None:
            return False, "ERROR: the calendar is not reachable right now."
        if new_time not in free:
            return False, f"ERROR: {new_date} at {new_time} is not available."

        if not calendar_service.move_event(event_id, new_date, new_time):
            return False, "ERROR: could not move the booking in the calendar."

        client_store.move_booking(int(booking["id"]), new_date, new_time)
        return True, f"SUCCESS: booking moved to {new_date} at {new_time}."
