import datetime as dt
import re

import pytest

from booking_assistant import agent, client_store, config
from booking_assistant.web import create_app


def csrf_token(client) -> str:
    """Load the login page, as a browser would, and read the token from the form."""
    page = client.get("/admin/login").get_data(as_text=True)
    return re.search(r'name="csrf_token" value="([^"]+)"', page).group(1)


def admin_post(client, url, data=None, **kwargs):
    return client.post(url, data={**(data or {}), "csrf_token": csrf_token(client)}, **kwargs)


def next_wednesday() -> str:
    today = dt.date.today()
    return (today + dt.timedelta(days=(2 - today.weekday() - 1) % 7 + 1)).isoformat()


@pytest.fixture
def client():
    app = create_app()
    app.config.update(TESTING=True)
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
    payload = {"date": next_wednesday(), "time": "09:00", "name": "Sam Rivera", "contact": "sam@example.com"}
    assert client.post("/api/book", json=payload).get_json()["ok"] is True
    assert client.post("/api/book", json=payload).status_code == 409
    assert client.post("/api/book", json={"date": payload["date"]}).status_code == 400


def test_chat_api_uses_the_agent_and_rate_limit(client, monkeypatch):
    class FakeChat:
        def send_message(self, message):
            return type("Reply", (), {"text": f"You said: {message}"})()

    monkeypatch.setattr(agent, "create_chat", lambda sid, history=None: FakeChat())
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
    assert admin_post(client, "/admin/login", data={"password": "wrong"}).status_code == 200
    assert admin_post(client, "/admin/login", data={"password": admin_password}).status_code == 302

    admin_post(client, "/admin/clients", data={"first_name": "Alex", "last_name": "Smith", "password": "pw123456"})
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
    chat = agent.create_chat("browser-1", [{"role": "user", "text": "hi"}, {"role": "model", "text": "Hello!"}])
    assert [(c.role, c.parts[0].text) for c in chat.get_history()] == [("user", "hi"), ("model", "Hello!")]


def test_apis_reject_wrong_json_types(client, fake_calendar):
    assert client.post("/api/book", json={"date": 20260513, "time": "09:00", "name": "Sam"}).status_code == 400
    assert client.post("/api/book", json={"date": next_wednesday(), "time": "09:00", "name": 42}).status_code == 400
    assert client.post("/api/chat", json={"message": ["hi"]}).status_code == 400
    assert client.post("/api/chat", data="not json").status_code == 400


def test_admin_login_with_non_ascii_password(client, admin_password):
    assert admin_post(client, "/admin/login", data={"password": "contraseña"}).status_code == 200


class RecordingChat:
    """Stands in for Gemini: remembers what it was built with and echoes the message."""

    built: list[dict] = []

    def __init__(self, sid, history=None):
        RecordingChat.built.append({"sid": sid, "history": list(history or [])})

    def send_message(self, message):
        return type("Reply", (), {"text": f"Echo: {message}"})()


def test_chat_history_is_stored_and_reloaded_for_every_message(client, monkeypatch):
    RecordingChat.built = []
    monkeypatch.setattr(agent, "create_chat", RecordingChat)
    client.post("/api/chat", json={"message": "first"})
    client.post("/api/chat", json={"message": "second"})

    # Nothing is kept in memory: the second chat is rebuilt from the database.
    assert RecordingChat.built[0]["history"] == []
    assert RecordingChat.built[1]["history"] == [
        {"role": "user", "text": "first"},
        {"role": "model", "text": "Echo: first"},
    ]


def test_chat_history_is_capped_and_cleared_on_logout(monkeypatch):
    monkeypatch.setattr(config, "CHAT_HISTORY_MESSAGES", 3)
    for i in range(4):
        client_store.add_chat_message("b1", "user", f"q{i}")
        client_store.add_chat_message("b1", "model", f"a{i}")
    history = client_store.get_chat_history("b1", config.CHAT_HISTORY_MESSAGES, 3600)
    assert [m["text"] for m in history] == ["a2", "q3", "a3"]

    client_store.log_out_session("b1")
    assert client_store.get_chat_history("b1", 30, 3600) == []


def test_old_chat_messages_are_pruned(monkeypatch):
    client_store.add_chat_message("b1", "user", "old")
    monkeypatch.setattr(client_store, "_now", lambda: 10**10)
    assert client_store.get_chat_history("b1", 30, 3600) == []
    assert client_store.prune_chat_history(3600) == 1


def test_history_sent_to_gemini_starts_with_a_user_turn():
    contents = agent._to_contents([{"role": "model", "text": "a"}, {"role": "user", "text": "q"}])
    assert [c.role for c in contents] == ["user"]


def test_admin_login_locks_after_five_wrong_passwords(client, admin_password):
    for _ in range(5):
        assert admin_post(client, "/admin/login", data={"password": "wrong"}).status_code == 200
    locked = admin_post(client, "/admin/login", data={"password": admin_password})
    assert locked.status_code == 429
    assert "Too many wrong passwords" in locked.get_data(as_text=True)
    other_ip = admin_post(
        client, "/admin/login", data={"password": admin_password}, environ_base={"REMOTE_ADDR": "10.0.0.9"}
    )
    assert other_ip.status_code == 302


def test_book_api_requires_and_saves_contact(client, fake_calendar):
    slot = {"date": next_wednesday(), "time": "11:00", "name": "Sam Rivera"}
    missing = client.post("/api/book", json=slot)
    assert missing.status_code == 400 and "phone number or email" in missing.get_json()["error"]
    assert client.post("/api/book", json={**slot, "contact": "not valid"}).status_code == 400

    assert client.post("/api/book", json={**slot, "contact": "+1 555 0199"}).get_json()["ok"] is True
    with client.session_transaction() as s:
        assert client_store.get_client(s["sid"])["phone"] == "+1 555 0199"

    # Next time the saved number is enough.
    assert client.post("/api/book", json={**slot, "time": "12:00"}).get_json()["ok"] is True


def test_admin_forms_without_a_valid_csrf_token_are_refused(client, admin_password, tmp_path, monkeypatch):
    from booking_assistant import knowledge_base

    monkeypatch.setattr(knowledge_base, "PROFILES_DIR", tmp_path)
    assert admin_post(client, "/admin/login", {"password": admin_password}).status_code == 302

    # A forged form from another site: right session cookie, but no token or a guessed one.
    forged = {"first_name": "Mallory", "password": "hacked123"}
    assert client.post("/admin/clients", data=forged).status_code == 400
    assert client.post("/admin/clients", data={**forged, "csrf_token": "guess"}).status_code == 400
    assert client_store.get_client_by_user_number("U000001") is None

    # The real form, with the token from the page, works.
    page = client.get("/admin/").get_data(as_text=True)
    token = re.search(r'name="csrf_token" value="([^"]+)"', page).group(1)
    assert client.post("/admin/clients", data={**forged, "csrf_token": token}).status_code == 302
    assert client_store.get_client_by_user_number("U000001") is not None


def test_every_admin_post_form_carries_a_token(client, admin_password):
    admin_post(client, "/admin/login", {"password": admin_password})
    client_store.save_client("lead-sid", first_name="Lee", phone="+1 555 0100")
    client_store.save_client("reg-sid", first_name="Reg")
    number = client_store.set_client_password("reg-sid", "pw123456")["user_number"]
    page = client.get(f"/admin/?client={number}").get_data(as_text=True)
    forms = re.findall(r'<form[^>]*method="post"[^>]*>\s*<input type="hidden" name="csrf_token"', page)
    assert len(forms) == page.count('method="post"') >= 6


def test_disabled_admin_is_a_404_even_for_posts(client, monkeypatch):
    monkeypatch.setattr(config, "ADMIN_PASSWORD", "")
    assert client.post("/admin/clients", data={}).status_code == 404


def test_public_apis_ignore_cross_site_form_posts(client, fake_calendar):
    """An HTML form on another site can only send form data, never JSON, so it gets nowhere."""
    form = {"date": next_wednesday(), "time": "09:00", "name": "Sam", "contact": "sam@example.com"}
    assert client.post("/api/book", data=form).status_code == 400
    assert client.post("/api/chat", data={"message": "hi"}).status_code == 400
    assert fake_calendar.events == {}


def test_session_cookie_is_same_site_lax(client):
    client.get("/")
    cookie = client.get_cookie("session")
    assert cookie is not None and cookie.same_site == "Lax" and cookie.http_only
