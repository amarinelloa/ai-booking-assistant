"""
Google Calendar integration and date helpers.

This module has no AI logic. It knows the business's opening hours, reads busy
times from Google Calendar and creates, moves or deletes appointment events.
"""

from __future__ import annotations

import datetime as dt
import logging
import re
import threading
from zoneinfo import ZoneInfo

from booking_assistant import config

log = logging.getLogger(__name__)

SCOPES = ["https://www.googleapis.com/auth/calendar"]
TZ = ZoneInfo(config.TIMEZONE)

WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
MONTHS = [
    "January",
    "February",
    "March",
    "April",
    "May",
    "June",
    "July",
    "August",
    "September",
    "October",
    "November",
    "December",
]


# --- Date helpers ---------------------------------------------------------------


def format_date(value: str | dt.date) -> str:
    """Format an ISO date as readable English, e.g. 'Tuesday, May 12, 2026'."""
    if isinstance(value, str):
        try:
            value = dt.date.fromisoformat(value[:10])
        except ValueError:
            return value
    return f"{WEEKDAYS[value.weekday()]}, {MONTHS[value.month - 1]} {value.day}, {value.year}"


_WEEKDAY_RE = "|".join(WEEKDAYS)
_MONTH_RE = "|".join(MONTHS)
# "Monday, May 5, 2026" / "Monday May 5"
_MONTH_FIRST = re.compile(
    rf"\b({_WEEKDAY_RE}),?\s+({_MONTH_RE})\s+(\d{{1,2}})(?:st|nd|rd|th)?(?:,?\s+(\d{{4}}))?\b",
    re.IGNORECASE,
)
# "Monday 5 May 2026" / "Monday, 5th of May"
_DAY_FIRST = re.compile(
    rf"\b({_WEEKDAY_RE}),?\s+(\d{{1,2}})(?:st|nd|rd|th)?\s+(?:of\s+)?({_MONTH_RE})(?:,?\s+(\d{{4}}))?\b",
    re.IGNORECASE,
)


def fix_weekdays(text: str, today: dt.date | None = None) -> str:
    """Correct weekday names that do not match the date next to them.

    Language models sometimes write things like "Monday, May 6, 2026" when
    May 6 is a Wednesday. This rewrites only the weekday and keeps the rest.
    Dates without a year are assumed to be in the current year.
    """
    year_now = (today or dt.date.today()).year

    def correct(weekday: str, day: str, month: str, year: str | None) -> str | None:
        try:
            date = dt.date(int(year) if year else year_now, MONTHS.index(month.capitalize()) + 1, int(day))
        except ValueError:
            return None
        right = WEEKDAYS[date.weekday()]
        return None if right.lower() == weekday.lower() else right

    def month_first(m: re.Match[str]) -> str:
        right = correct(m.group(1), m.group(3), m.group(2), m.group(4))
        return m.group(0) if right is None else right + m.group(0)[len(m.group(1)) :]

    def day_first(m: re.Match[str]) -> str:
        right = correct(m.group(1), m.group(2), m.group(3), m.group(4))
        return m.group(0) if right is None else right + m.group(0)[len(m.group(1)) :]

    return _DAY_FIRST.sub(day_first, _MONTH_FIRST.sub(month_first, text))


def build_day_slots(date_str: str) -> list[dict]:
    """Return the theoretical appointment slots for a date (YYYY-MM-DD).

    Each slot is a dict with `time` ("HH:MM"), `start` and `end` (timezone-aware
    datetimes). Weekends have no slots.
    """
    day = dt.date.fromisoformat(date_str)
    if day.weekday() >= 5:
        return []

    slots = []
    start = dt.datetime.combine(day, dt.time(config.OPENING_HOUR), tzinfo=TZ)
    closing = dt.datetime.combine(day, dt.time(config.CLOSING_HOUR), tzinfo=TZ)
    step = dt.timedelta(minutes=config.SLOT_MINUTES)
    while start + step <= closing:
        slots.append({"time": start.strftime("%H:%M"), "start": start, "end": start + step})
        start += step
    return slots


def _event_range(event: dict) -> tuple[dt.datetime, dt.datetime]:
    """Return an event's start/end as aware datetimes (all-day events cover the day)."""

    def parse(edge: dict) -> dt.datetime:
        if "dateTime" in edge:
            value = dt.datetime.fromisoformat(edge["dateTime"].replace("Z", "+00:00"))
            return value if value.tzinfo else value.replace(tzinfo=TZ)
        return dt.datetime.combine(dt.date.fromisoformat(edge["date"]), dt.time(), tzinfo=TZ)

    return parse(event["start"]), parse(event["end"])


def today() -> dt.date:
    """Today's date in the business timezone (not the server's)."""
    return dt.datetime.now(TZ).date()


def is_valid_date(value: object) -> bool:
    """True for a real calendar date in YYYY-MM-DD format."""
    try:
        dt.date.fromisoformat(value)  # type: ignore[arg-type]
        return isinstance(value, str) and len(value) == 10
    except (TypeError, ValueError):
        return False


def free_slots(date_str: str, events: list[dict], now: dt.datetime | None = None) -> list[str]:
    """Return the slot times on `date_str` that are still in the future and do not
    overlap any of `events`."""
    now = now or dt.datetime.now(TZ)
    busy = [_event_range(e) for e in events]
    return [
        slot["time"]
        for slot in build_day_slots(date_str)
        if slot["start"] > now and not any(slot["start"] < end and slot["end"] > start for start, end in busy)
    ]


def _appointment_times(date_str: str, time_str: str) -> tuple[str, str]:
    start = dt.datetime.strptime(f"{date_str} {time_str}", "%Y-%m-%d %H:%M").replace(tzinfo=TZ)
    end = start + dt.timedelta(minutes=config.SESSION_MINUTES)
    return start.isoformat(), end.isoformat()


# --- Google Calendar API --------------------------------------------------------


# The connection is reused instead of rebuilt on every call:
# - The credentials are loaded once and shared. They hold the access token, which
#   Google lets us reuse for an hour (it refreshes itself). Loading them again on
#   every call meant an extra round trip to Google's token server per request.
# - The API client is kept per thread, because it is not thread-safe (it uses
#   httplib2) and Flask serves requests on several threads.
# A failed connection is not cached, so the next call tries again.
_credentials = None
_credentials_lock = threading.Lock()
_generation = 0  # bumped by reset_connection(), so every thread rebuilds its client
_local = threading.local()


def _get_credentials():
    global _credentials
    with _credentials_lock:
        if _credentials is None:
            from google.oauth2 import service_account

            _credentials = service_account.Credentials.from_service_account_file(
                str(config.GOOGLE_SERVICE_ACCOUNT_FILE), scopes=SCOPES
            )
        return _credentials


def connect_calendar():
    """Return this thread's Google Calendar API client, or None if it cannot connect."""
    service = getattr(_local, "service", None)
    if service is not None and getattr(_local, "generation", None) == _generation:
        return service
    try:
        from googleapiclient.discovery import build

        service = build("calendar", "v3", credentials=_get_credentials(), cache_discovery=False)
    except Exception:
        log.exception("Could not connect to Google Calendar")
        return None
    _local.service, _local.generation = service, _generation
    return service


def reset_connection() -> None:
    """Forget the cached credentials and clients (after changing the key file, and in tests)."""
    global _credentials, _generation
    with _credentials_lock:
        _credentials = None
        _generation += 1


def get_day_events(service, date_str: str) -> list[dict]:
    """Read every calendar event on a date."""
    day = dt.date.fromisoformat(date_str)
    start = dt.datetime.combine(day, dt.time(), tzinfo=TZ)
    response = (
        service.events()
        .list(
            calendarId=config.CALENDAR_ID,
            timeMin=start.isoformat(),
            timeMax=(start + dt.timedelta(days=1)).isoformat(),
            singleEvents=True,
            orderBy="startTime",
        )
        .execute()
    )
    return response.get("items", [])


def get_free_slots(date_str: str) -> list[str] | None:
    """Return free slot times for a date, or None if the calendar is unreachable.

    Invalid dates, weekends and past days simply have no free slots.
    """
    if not is_valid_date(date_str) or not build_day_slots(date_str):
        return []
    service = connect_calendar()
    if service is None:
        return None
    try:
        return free_slots(date_str, get_day_events(service, date_str))
    except Exception:
        log.exception("Could not read calendar events for %s", date_str)
        return None


def create_event(date_str: str, time_str: str, client_name: str, user_number: str | None = None) -> str | None:
    """Create an appointment event and return its id (None on failure)."""
    service = connect_calendar()
    if service is None:
        return None

    start, end = _appointment_times(date_str, time_str)
    title = f"Appointment: {client_name}" + (f" ({user_number})" if user_number else "")
    body = {
        "summary": title,
        "description": "Booked automatically by the AI booking assistant.",
        "start": {"dateTime": start, "timeZone": config.TIMEZONE},
        "end": {"dateTime": end, "timeZone": config.TIMEZONE},
    }
    try:
        event = service.events().insert(calendarId=config.CALENDAR_ID, body=body).execute()
        log.info("Booked %s on %s at %s", client_name, date_str, time_str)
        return event.get("id")
    except Exception:
        log.exception("Could not create calendar event")
        return None


def _http_status(error: Exception) -> str | None:
    status = getattr(getattr(error, "resp", None), "status", None) or getattr(error, "status_code", None)
    return str(status) if status is not None else None


def delete_event(event_id: str) -> bool:
    """Delete an event. An event that is already gone counts as success."""
    service = connect_calendar()
    if service is None:
        return False
    try:
        service.events().delete(calendarId=config.CALENDAR_ID, eventId=event_id).execute()
        return True
    except Exception as error:
        if _http_status(error) in {"404", "410"}:
            log.info("Event %s was already deleted", event_id)
            return True
        log.exception("Could not delete event %s", event_id)
        return False


def move_event(event_id: str, new_date: str, new_time: str) -> bool:
    """Move an event to a new date and time, keeping its length."""
    service = connect_calendar()
    if service is None:
        return False

    start, end = _appointment_times(new_date, new_time)
    body = {
        "start": {"dateTime": start, "timeZone": config.TIMEZONE},
        "end": {"dateTime": end, "timeZone": config.TIMEZONE},
    }
    try:
        service.events().patch(calendarId=config.CALENDAR_ID, eventId=event_id, body=body).execute()
        return True
    except Exception:
        log.exception("Could not move event %s", event_id)
        return False
