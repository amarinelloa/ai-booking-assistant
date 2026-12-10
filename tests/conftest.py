"""Shared fixtures. Tests never touch Google APIs, Gemini or your real database."""

import pytest

from booking_assistant import client_store, config


@pytest.fixture(autouse=True)
def temp_database(tmp_path, monkeypatch):
    """Give every test its own empty SQLite database."""
    monkeypatch.setattr(client_store, "DB_PATH", tmp_path / "test.db")
    client_store.init_db()
    return tmp_path / "test.db"


@pytest.fixture
def fake_calendar(monkeypatch):
    """Replace Google Calendar with an in-memory fake.

    `fake_calendar.busy` maps a date to the set of busy times.
    """
    from booking_assistant import calendar_service

    class FakeCalendar:
        def __init__(self):
            self.busy: dict[str, set[str]] = {}
            self.events: dict[str, tuple[str, str]] = {}
            self.reachable = True

        def get_free_slots(self, date):
            if not self.reachable:
                return None
            taken = self.busy.get(date, set())
            return [s["time"] for s in calendar_service.build_day_slots(date) if s["time"] not in taken]

        def create_event(self, date, time, client_name, user_number=None):
            event_id = f"evt{len(self.events) + 1}"
            self.events[event_id] = (date, time)
            self.busy.setdefault(date, set()).add(time)
            return event_id

        def delete_event(self, event_id):
            date, time = self.events.pop(event_id)
            self.busy[date].discard(time)
            return True

        def move_event(self, event_id, new_date, new_time):
            self.delete_event(event_id)
            self.events[event_id] = (new_date, new_time)
            self.busy.setdefault(new_date, set()).add(new_time)
            return True

    fake = FakeCalendar()
    for name in ("get_free_slots", "create_event", "delete_event", "move_event"):
        monkeypatch.setattr(calendar_service, name, getattr(fake, name))
    return fake


@pytest.fixture
def admin_password(monkeypatch):
    monkeypatch.setattr(config, "ADMIN_PASSWORD", "admin-test-password")
    return "admin-test-password"
