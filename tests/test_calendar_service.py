import datetime as dt

import pytest

from booking_assistant import calendar_service as cal

WEDNESDAY = "2026-05-13"
SATURDAY = "2026-05-16"
BEFORE = dt.datetime(2026, 5, 1, tzinfo=cal.TZ)  # a fixed "now" before the test dates


def test_weekday_slots_follow_opening_hours():
    slots = cal.build_day_slots(WEDNESDAY)
    assert [s["time"] for s in slots] == [f"{h:02d}:00" for h in range(8, 17)]
    assert slots[0]["start"].tzinfo is not None


def test_no_slots_at_weekends():
    assert cal.build_day_slots(SATURDAY) == []


def test_free_slots_skip_overlapping_events():
    events = [
        {"start": {"dateTime": f"{WEDNESDAY}T10:00:00+02:00"}, "end": {"dateTime": f"{WEDNESDAY}T10:45:00+02:00"}},
        {"start": {"dateTime": f"{WEDNESDAY}T12:30:00+02:00"}, "end": {"dateTime": f"{WEDNESDAY}T13:30:00+02:00"}},
    ]
    free = cal.free_slots(WEDNESDAY, events, now=BEFORE)
    assert "10:00" not in free
    assert "12:00" not in free and "13:00" not in free
    assert "09:00" in free and "11:00" in free


def test_all_day_event_blocks_the_whole_day():
    events = [{"start": {"date": WEDNESDAY}, "end": {"date": "2026-05-14"}}]
    assert cal.free_slots(WEDNESDAY, events, now=BEFORE) == []


def test_format_date():
    assert cal.format_date("2026-05-13") == "Wednesday, May 13, 2026"
    assert cal.format_date("not a date") == "not a date"


def test_fix_weekdays_corrects_wrong_weekday():
    today = dt.date(2026, 5, 11)
    assert cal.fix_weekdays("See you Monday, May 13, 2026 at 10:00.", today) == (
        "See you Wednesday, May 13, 2026 at 10:00."
    )
    assert cal.fix_weekdays("Friday 13 May works", today) == "Wednesday 13 May works"


def test_fix_weekdays_leaves_correct_text_alone():
    text = "Booked for Wednesday, May 13 at 10:00."
    assert cal.fix_weekdays(text, dt.date(2026, 5, 11)) == text


def test_past_slots_are_not_free():
    now = dt.datetime(2026, 5, 13, 11, 30, tzinfo=cal.TZ)
    free = cal.free_slots(WEDNESDAY, [], now=now)
    assert free[0] == "12:00"
    assert cal.free_slots("2026-05-12", [], now=now) == []


def test_invalid_dates_have_no_free_slots():
    assert cal.is_valid_date("2026-05-13")
    assert not cal.is_valid_date("13/05/2026")
    assert not cal.is_valid_date(20260513)
    assert cal.get_free_slots("not-a-date") == []
    assert cal.get_free_slots(SATURDAY) == []


@pytest.fixture
def counted_connection(monkeypatch):
    """Count how often credentials are loaded and API clients are built."""
    from google.oauth2 import service_account
    from googleapiclient import discovery

    counts = {"credentials": 0, "build": 0, "fail": False}

    def load(path, scopes):
        if counts["fail"]:
            raise FileNotFoundError(path)
        counts["credentials"] += 1
        return object()

    def build(*args, **kwargs):
        counts["build"] += 1
        return object()

    monkeypatch.setattr(service_account.Credentials, "from_service_account_file", load)
    monkeypatch.setattr(discovery, "build", build)
    cal.reset_connection()
    yield counts
    cal.reset_connection()


def test_connection_is_reused(counted_connection):
    first = cal.connect_calendar()
    assert cal.connect_calendar() is first
    assert counted_connection == {"credentials": 1, "build": 1, "fail": False}


def test_each_thread_gets_its_own_client_but_shares_credentials(counted_connection):
    import threading

    here = cal.connect_calendar()
    there = []
    thread = threading.Thread(target=lambda: there.append(cal.connect_calendar()))
    thread.start()
    thread.join()

    assert there[0] is not here  # API clients are not thread-safe
    assert counted_connection["credentials"] == 1
    assert counted_connection["build"] == 2


def test_failed_connection_is_retried_and_reset_rebuilds(counted_connection):
    counted_connection["fail"] = True
    assert cal.connect_calendar() is None
    counted_connection["fail"] = False
    first = cal.connect_calendar()
    assert first is not None

    cal.reset_connection()
    assert cal.connect_calendar() is not first
    assert counted_connection["credentials"] == 2
