import datetime as dt

import pytest

from booking_assistant import email_service
from booking_assistant.instructions import build_system_instructions


@pytest.mark.parametrize("email_type", email_service.EMAIL_TYPES)
def test_email_content(email_type):
    subject, text, html = email_service.build_email(
        email_type, "Sam <b>Rivera</b>", "2026-05-13", "10:00", "2026-05-15", "15:00"
    )
    assert "Sam" in text
    assert "<b>Rivera</b>" not in html  # names are HTML-escaped
    assert "May 1" in subject


def test_ics_uses_event_id_and_method():
    ics = email_service.build_ics("cancellation", "Sam", "sam@example.com", "2026-05-13", "10:00", event_uid="evt42")
    assert "UID:evt42@ai-booking-assistant" in ics
    assert "METHOD:CANCEL" in ics and "STATUS:CANCELLED" in ics
    assert "DTSTART:20260513T080000Z" in ics  # 10:00 in Madrid (summer time) is 08:00 UTC
    assert "LOCATION:123 Example Street\\, Springfield" in ics
    assert 'CN="Sam"' in ics


def test_sending_without_credentials_fails_safely(monkeypatch):
    monkeypatch.setattr(email_service.config, "EMAIL_SENDER", "")
    assert email_service.send_appointment_email("booking", "sam@example.com", "Sam", "2026-05-13", "10:00") is False


def test_system_instructions():
    prompt = build_system_instructions(
        client={"first_name": "Jordan", "phone": "555", "user_number": "U000001"},
        bookings=[{"date": "2026-05-13"}],
        today=dt.date(2026, 5, 11),
    )
    assert "2026-05-11 = Monday (TODAY)" in prompt
    assert "2026-05-13 = Wednesday" in prompt
    assert "First name: Jordan" in prompt
    assert "555" not in prompt  # the phone number itself is never put in the prompt
    assert "Always answer in English" in prompt
