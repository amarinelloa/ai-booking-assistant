from booking_assistant import client_store


def test_new_client_gets_a_user_number():
    client = client_store.save_client("sid-1", first_name="Alex")
    assert client["user_number"] == "U000001"
    assert client["client_type"] == "lead"


def test_empty_values_do_not_overwrite_saved_ones():
    client_store.save_client("sid-1", first_name="Alex", phone="555")
    client = client_store.save_client("sid-1", last_name="Smith", phone="")
    assert (client["first_name"], client["last_name"], client["phone"]) == ("Alex", "Smith", "555")


def test_passwords_are_hashed_and_checked():
    client_store.save_client("sid-1", first_name="Alex")
    client = client_store.set_client_password("sid-1", "s3cret")

    assert "s3cret" not in client["password_hash"]
    assert client["client_type"] == "registered"
    assert client_store.authenticate("u000001", "s3cret")["sid"] == "sid-1"
    assert client_store.authenticate("U000001", "wrong") is None


def test_bookings_lifecycle():
    booking_id = client_store.save_booking("sid-1", "2026-05-13", "10:00", "Alex", event_id="evt1")
    assert client_store.find_booking("sid-1", "2026-05-13", "10:00")["id"] == booking_id

    client_store.move_booking(booking_id, "2026-05-14", "11:00")
    assert client_store.get_bookings("sid-1")[0]["date"] == "2026-05-14"

    client_store.mark_booking_cancelled(booking_id)
    assert client_store.get_bookings("sid-1") == []
    assert client_store.find_booking("sid-1", "2026-05-14", "11:00", active_only=False)["status"] == "cancelled"


def test_merge_moves_anonymous_details_into_the_real_client():
    client_store.save_client("real", first_name="Alex")
    client_store.save_client("browser", phone="555", email="alex@example.com")
    client_store.save_booking("browser", "2026-05-13", "10:00", "Alex")

    client_store.merge_client_session("browser", "real")

    real = client_store.get_client("real")
    assert real["phone"] == "555" and real["email"] == "alex@example.com"
    assert len(client_store.get_bookings("real")) == 1
    assert client_store.get_client("browser") is None


def test_sessions_remember_login_and_pending_number():
    client_store.set_pending_user_number("browser", "U000007")
    assert client_store.get_pending_user_number("browser") == "U000007"

    client_store.set_session_client("browser", "real")
    assert client_store.get_session_client_sid("browser") == "real"

    client_store.log_out_session("browser")
    assert client_store.get_session_client_sid("browser") is None
    assert client_store.get_pending_user_number("browser") is None


def test_rate_limit_counters():
    for _ in range(3):
        client_store.log_question("sid-1")
    assert client_store.count_recent_questions("sid-1", 3600) == 3

    client_store.set_recent_questions("sid-1", 3600, 1)
    assert client_store.count_recent_questions("sid-1", 3600) == 1

    client_store.clear_questions("sid-1")
    assert client_store.count_total_questions("sid-1") == 0


def test_only_leads_can_be_deleted():
    client_store.save_client("lead", first_name="Lee")
    client_store.save_client("client", first_name="Cleo")
    client_store.mark_client_registered("client")

    assert [c["sid"] for c in client_store.list_leads()] == ["lead"]
    assert client_store.delete_lead("client") is False
    assert client_store.delete_lead("lead") is True
    assert client_store.get_client("lead") is None


def test_lockout_after_too_many_failures(monkeypatch):
    clock = [1_000_000]
    monkeypatch.setattr(client_store, "_now", lambda: clock[0])
    for _ in range(4):
        client_store.record_login_failure("client:U000001", 900)
    assert client_store.lockout_seconds_left("client:U000001", 5, 900) == 0

    client_store.record_login_failure("client:U000001", 900)
    assert client_store.lockout_seconds_left("client:U000001", 5, 900) == 900
    assert client_store.lockout_seconds_left("client:U000002", 5, 900) == 0  # other keys are not affected

    clock[0] += 901  # the lock ends by itself
    assert client_store.lockout_seconds_left("client:U000001", 5, 900) == 0

    client_store.record_login_failure("client:U000001", 900)
    client_store.clear_login_failures("client:U000001")
    assert client_store.lockout_seconds_left("client:U000001", 1, 900) == 0
