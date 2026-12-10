import datetime as dt
import threading
import time

from booking_assistant import bookings, client_store


def reachable(*sids: str) -> None:
    """Give these clients a phone number, which booking requires."""
    for sid in sids:
        client_store.save_client(sid, phone="+1 555 0100")


def next_weekday(offset_days: int) -> str:
    day = dt.date.today() + dt.timedelta(days=offset_days)
    while day.weekday() >= 5:
        day += dt.timedelta(days=1)
    return day.isoformat()


def test_only_one_of_many_simultaneous_bookings_wins(fake_calendar, monkeypatch):
    """Eight people press "book" for the same time at once: exactly one gets it."""
    slow_check = fake_calendar.get_free_slots

    def get_free_slots(date):
        free = slow_check(date)
        time.sleep(0.05)  # a slow calendar API widens the gap between "check" and "create"
        return free

    monkeypatch.setattr(bookings.calendar_service, "get_free_slots", get_free_slots)
    date = next_weekday(3)
    reachable(*(f"visitor-{n}" for n in range(8)))
    start = threading.Barrier(8)
    results: list[str] = []

    def attempt(n: int) -> None:
        start.wait()
        result, _ = bookings.book(f"visitor-{n}", date, "10:00", f"Person {n}")
        results.append(result)

    threads = [threading.Thread(target=attempt, args=(n,)) for n in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert results.count(bookings.BOOKED) == 1
    assert results.count(bookings.TAKEN) == 7
    assert len(fake_calendar.events) == 1


def test_the_slot_is_released_after_booking_and_after_errors(fake_calendar):
    date = next_weekday(3)
    reachable("a", "b")
    fake_calendar.reachable = False
    assert bookings.book("a", date, "10:00", "Sam")[0] == bookings.UNREACHABLE
    fake_calendar.reachable = True
    assert bookings.book("a", date, "10:00", "Sam")[0] == bookings.BOOKED
    assert bookings.book("b", date, "10:00", "Alex")[0] == bookings.TAKEN  # busy in the calendar now
    assert client_store.claim_slot(date, "10:00")  # but no claim was left behind


def test_a_stale_claim_from_a_crashed_request_expires(monkeypatch):
    assert client_store.claim_slot("2030-01-07", "10:00")
    assert not client_store.claim_slot("2030-01-07", "10:00")
    later = client_store._now() + 121
    monkeypatch.setattr(client_store, "_now", lambda: later)
    assert client_store.claim_slot("2030-01-07", "10:00")


def test_reschedule_respects_a_held_slot(fake_calendar):
    date = next_weekday(3)
    reachable("a")
    bookings.book("a", date, "10:00", "Sam")
    client_store.claim_slot(date, "11:00")  # someone else is booking 11:00 right now
    ok, message = bookings.reschedule("a", date, "10:00", date, "11:00")
    assert not ok and "not available" in message


def test_contact_details_are_required_and_parsed():
    assert bookings.book("nobody", next_weekday(3), "10:00", "Sam") == (bookings.NEEDS_CONTACT, None)
    assert client_store.parse_contact("sam@example.com") == {"email": "sam@example.com"}
    assert client_store.parse_contact(" +34 (93) 555-01-99 ") == {"phone": "+34 (93) 555-01-99"}
    assert client_store.parse_contact("sam@") is None
    assert client_store.parse_contact("555") is None
    assert client_store.parse_contact("call me maybe") is None
