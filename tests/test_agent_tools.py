"""The agent's tools, called directly (no Gemini involved)."""

import datetime as dt

import pytest

from booking_assistant import agent, client_store, email_service

BROWSER = "browser-1"


def next_weekday(weekday: int) -> str:
    """ISO date of the next given weekday (0 = Monday), always in the future."""
    today = dt.date.today()
    return (today + dt.timedelta(days=(weekday - today.weekday() - 1) % 7 + 1)).isoformat()


@pytest.fixture
def tools():
    return {tool.__name__: tool for tool in agent.build_session_tools(BROWSER)}


@pytest.fixture
def registered_client():
    client_store.save_client("client-sid", first_name="Jordan", last_name="Demo", email="jordan@example.com")
    return client_store.set_client_password("client-sid", "demo1234")


def test_check_availability_validates_input(fake_calendar):
    assert "invalid date" in agent.check_availability("13/05/2026")[0]
    assert "closed" in agent.check_availability(next_weekday(5))[0]
    assert agent.check_availability(next_weekday(2))[0] == "08:00"


def test_check_availability_reports_calendar_outage(fake_calendar):
    fake_calendar.reachable = False
    assert agent.check_availability(next_weekday(2))[0].startswith("ERROR")


def test_anonymous_visitor_can_book(tools, fake_calendar):
    date = next_weekday(2)
    tools["update_client_data"](phone="+1 555 0199")
    result = tools["book_appointment"](date, "10:00", "Sam Rivera")

    assert result.startswith("SUCCESS")
    assert client_store.get_bookings(BROWSER)[0]["time"] == "10:00"
    assert tools["book_appointment"](date, "10:00", "Someone Else").startswith("ERROR")


def test_private_tools_require_login(tools):
    assert tools["get_my_appointments"]().startswith("LOGIN_REQUIRED")
    assert tools["get_personal_profile"]().startswith("LOGIN_REQUIRED")
    assert tools["cancel_appointment"]("2026-05-13", "10:00").startswith("LOGIN_REQUIRED")


def test_login_in_two_steps(tools, registered_client):
    number = registered_client["user_number"]
    assert "Now ask for the password" in tools["log_in"](user_number=number)
    assert tools["log_in"](password="wrong").startswith("ERROR")
    assert tools["log_in"](password="demo1234").startswith("SUCCESS")
    assert tools["private_area_status"]().startswith("LOGGED_IN")

    assert tools["log_out"]().startswith("SUCCESS")
    assert tools["private_area_status"]().startswith("LOGGED_OUT")


def test_login_rejects_unknown_user_number(tools):
    assert "does not exist" in tools["log_in"](user_number="U123456")


def test_logged_in_client_can_reschedule_and_cancel(tools, registered_client, fake_calendar):
    tools["log_in"](password="demo1234", user_number=registered_client["user_number"])
    wednesday, thursday = next_weekday(2), next_weekday(3)

    assert tools["book_appointment"](wednesday, "10:00", "Jordan Demo").startswith("SUCCESS")
    assert wednesday in tools["get_my_appointments"]()

    assert tools["reschedule_appointment"](wednesday, "10:00", thursday, "15:00").startswith("SUCCESS")
    assert client_store.get_bookings("client-sid")[0]["date"] == thursday

    assert tools["cancel_appointment"](thursday, "15:00").startswith("SUCCESS")
    assert "no active appointments" in tools["get_my_appointments"]()


def test_personal_profile_after_login(tools, registered_client):
    tools["log_in"](password="demo1234", user_number=registered_client["user_number"])
    assert "Client notes" in tools["get_personal_profile"]()


def test_update_client_data_validates_email(tools):
    assert tools["update_client_data"]().startswith("ERROR")
    assert tools["update_client_data"](email="not-an-email").startswith("ERROR")
    assert tools["update_client_data"](phone="555").startswith("ERROR")  # too short to be real
    assert tools["update_client_data"](first_name="Sam", phone="+1 555 0199").startswith("SUCCESS")
    assert client_store.get_client(BROWSER)["first_name"] == "Sam"


def test_send_email_validates_and_sends(tools, monkeypatch):
    sent = []
    monkeypatch.setattr(email_service, "send_appointment_email", lambda *a, **k: sent.append(a) or True)

    assert tools["send_appointment_email"]("party", "a@example.com", "Sam", "2026-05-13", "10:00").startswith("ERROR")
    assert tools["send_appointment_email"]("change", "a@example.com", "Sam", "2026-05-13", "10:00").startswith("ERROR")
    assert tools["send_appointment_email"]("booking", "a@example.com", "Sam", "2026-05-13", "10:00").startswith(
        "SUCCESS"
    )
    assert sent[0][:2] == ("booking", "a@example.com")


def test_every_tool_converts_to_a_gemini_function_declaration():
    """Gemini builds tool schemas from signatures and docstrings; make sure they all parse."""
    from google.genai import types

    all_tools = [agent.check_availability, agent.current_date, *agent.build_session_tools(BROWSER)]
    for tool in all_tools:
        declaration = types.FunctionDeclaration.from_callable_with_api_option(callable=tool)
        assert declaration.name == tool.__name__
        assert declaration.description


def test_booking_for_someone_else_keeps_the_clients_own_name(tools, registered_client, fake_calendar):
    tools["log_in"](password="demo1234", user_number=registered_client["user_number"])
    assert tools["book_appointment"](next_weekday(2), "10:00", "Maria Lopez").startswith("SUCCESS")
    assert client_store.get_client("client-sid")["first_name"] == "Jordan"


def test_book_appointment_rejects_invalid_dates(tools, fake_calendar):
    assert "invalid date" in tools["book_appointment"]("next friday", "10:00", "Sam")


def test_chat_login_locks_after_five_wrong_passwords(tools, registered_client, monkeypatch):
    number = registered_client["user_number"]
    for _ in range(5):
        assert "wrong user number or password" in tools["log_in"](password="nope", user_number=number)

    # Even the right password is refused while locked, and nothing is checked.
    locked = tools["log_in"](password="demo1234", user_number=number)
    assert "locked for 15 more minute(s)" in locked
    assert client_store.get_session_client_sid(BROWSER) is None

    # A new browser does not reset the count: the lock is on the user number.
    other = {f.__name__: f for f in agent.build_session_tools("another-browser")}
    assert "locked" in other["log_in"](password="demo1234", user_number=number)

    later = client_store._now() + 15 * 60 + 1
    monkeypatch.setattr(client_store, "_now", lambda: later)
    assert tools["log_in"](password="demo1234", user_number=number).startswith("SUCCESS")


def test_successful_login_resets_the_failure_count(tools, registered_client):
    number = registered_client["user_number"]
    for _ in range(4):
        tools["log_in"](password="nope", user_number=number)
    assert tools["log_in"](password="demo1234", user_number=number).startswith("SUCCESS")
    tools["log_out"]()
    for _ in range(4):
        tools["log_in"](password="nope", user_number=number)
    assert tools["log_in"](password="demo1234", user_number=number).startswith("SUCCESS")


def test_password_without_user_number_asks_for_it(tools):
    assert "user number first" in tools["log_in"](password="demo1234")


def test_booking_needs_a_phone_number_or_email(tools, fake_calendar):
    date = next_weekday(2)
    refused = tools["book_appointment"](date, "10:00", "Sam Rivera")
    assert "phone number or email is required" in refused
    assert fake_calendar.events == {}  # nothing was written to the calendar

    tools["update_client_data"](email="sam@example.com")
    assert tools["book_appointment"](date, "10:00", "Sam Rivera").startswith("SUCCESS")
