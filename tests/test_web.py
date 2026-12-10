import datetime as dt

import pytest

from booking_assistant import agent, client_store, config
from booking_assistant.web import _chats, create_app


def next_wednesday() -> str:
    today = dt.date.today()
    return (today + dt.timedelta(days=(2 - today.weekday() - 1) % 7 + 1)).isoformat()


@pytest.fixture
def client():
    app = create_app()
    app.config.update(TESTING=True)
    _chats.clear()
    return app.test_client()


def test_pages_render_in_english(client):
    home = client.get("/").get_data(as_text=True)
    assert 'lang="en"' in home and config.BUSINESS_NAME in home
    assert client.get("/calendar").status_code == 200


def test_availability_api(client, fake_calendar):
    date = next_wednesday()
    fake_calendar.busy[date] = {"10:00"}

    data = client.get(f"/api/availability?date={date}").get_json()
    statuses = {s["time"]: s["status"] for s in data["slots"]}
    assert statuses["10:00"] == "busy" and statuses["11:00"] == "free"
    assert client.get("/api/availability?date=tomorrow").status_code == 400


def test_availability_hides_past_times_and_flags_closed_days(client, fake_calendar):
    past = client.get("/api/availability?date=2020-01-06").get_json()  # a Monday long ago
    assert past["slots"] == [] and past["closed"] is False
    assert client.get("/api/availability?date=2030-01-05").get_json()["closed"] is True  # a Saturday


def test_book_api_prevents_double_booking(client, fake_calendar):
    payload = {"date": next_wednesday(), "time": "09:00", "name": "Sam Rivera"}
    assert client.post("/api/book", json=payload).get_json()["ok"] is True
    assert client.post("/api/book", json=payload).status_code == 409
    assert client.post("/api/book", json={"date": payload["date"]}).status_code == 400


def test_chat_api_uses_the_agent_and_rate_limit(client, monkeypatch):
    class FakeChat:
        def send_message(self, message):
            return type("Reply", (), {"text": f"You said: {message}"})()

    monkeypatch.setattr(agent, "create_chat", lambda sid: FakeChat())
    monkeypatch.setattr(config, "MAX_QUESTIONS", 2)

    assert client.post("/api/chat", json={"message": "hello"}).get_json()["reply"] == "You said: hello"
    assert client.post("/api/chat", json={"message": "again"}).status_code == 200
    assert client.post("/api/chat", json={"message": "one more"}).status_code == 429
    assert client.post("/api/chat", json={"message": ""}).status_code == 400


def test_admin_panel_is_hidden_without_password(client, monkeypatch):
    monkeypatch.setattr(config, "ADMIN_PASSWORD", "")
    assert client.get("/admin/login").status_code == 404


def test_admin_can_create_a_client(client, admin_password, tmp_path, monkeypatch):
    from booking_assistant import knowledge_base

    monkeypatch.setattr(knowledge_base, "PROFILES_DIR", tmp_path)
    assert client.post("/admin/login", data={"password": "wrong"}).status_code == 200
    assert client.post("/admin/login", data={"password": admin_password}).status_code == 302

    client.post("/admin/clients", data={"first_name": "Alex", "last_name": "Smith", "password": "pw123456"})
    created = client_store.get_client_by_user_number("U000001")
    assert created["client_type"] == "registered"
    assert client_store.authenticate("U000001", "pw123456")
    assert (tmp_path / "U000001.md").read_text().startswith("# Client notes - Alex Smith")
    assert "Alex" in client.get("/admin/?client=U000001").get_data(as_text=True)


def test_create_chat_builds_a_gemini_session(monkeypatch):
    """create_chat wires the prompt and tools into a chat, without calling the API."""
    from google import genai

    monkeypatch.setattr(config, "GOOGLE_API_KEY", "test-key")
    monkeypatch.setattr(agent, "_genai_client", genai.Client(api_key="test-key"))
    chat = agent.create_chat("browser-1")
    assert chat is not None


def test_apis_reject_wrong_json_types(client, fake_calendar):
    assert client.post("/api/book", json={"date": 20260513, "time": "09:00", "name": "Sam"}).status_code == 400
    assert client.post("/api/book", json={"date": next_wednesday(), "time": "09:00", "name": 42}).status_code == 400
    assert client.post("/api/chat", json={"message": ["hi"]}).status_code == 400
    assert client.post("/api/chat", data="not json").status_code == 400


def test_admin_login_with_non_ascii_password(client, admin_password):
    assert client.post("/admin/login", data={"password": "contraseña"}).status_code == 200
