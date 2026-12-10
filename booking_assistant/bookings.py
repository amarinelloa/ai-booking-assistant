"""
Booking workflows shared by the web calendar and the AI agent.

Each function keeps Google Calendar (the source of truth for availability) and
the local database (who booked what) in step.
"""

from __future__ import annotations

import logging

from booking_assistant import calendar_service, client_store

log = logging.getLogger(__name__)


def book(
    client_sid: str,
    date: str,
    time: str,
    client_name: str,
    user_number: str | None = None,
) -> str | None:
    """Create a booking. Returns the calendar event id, or None on failure.

    The name is saved on the client only if they have none yet, so a client who
    books for someone else keeps their own name.
    """
    known = client_store.get_client(client_sid) or {}
    if not known.get("first_name"):
        first_name, _, last_name = client_name.strip().partition(" ")
        client_store.save_client(client_sid, first_name=first_name, last_name=last_name)

    event_id = calendar_service.create_event(date, time, client_name, user_number)
    if not event_id:
        return None
    client_store.save_booking(client_sid, date, time, client_name, event_id=event_id)
    return event_id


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

    free = calendar_service.get_free_slots(new_date)
    if free is None:
        return False, "ERROR: the calendar is not reachable right now."
    if new_time not in free:
        return False, f"ERROR: {new_date} at {new_time} is not available."

    if not calendar_service.move_event(event_id, new_date, new_time):
        return False, "ERROR: could not move the booking in the calendar."

    client_store.move_booking(int(booking["id"]), new_date, new_time)
    return True, f"SUCCESS: booking moved to {new_date} at {new_time}."
