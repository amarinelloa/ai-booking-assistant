"""
Flask web app: the business's home page with the chat widget, a calendar page and a
small JSON API.

Routes:
    GET  /                  landing page with the chat widget
    GET  /calendar          visual availability calendar
    GET  /api/availability  free/busy slots for a date (?date=YYYY-MM-DD)
    POST /api/book          book a slot from the calendar page
    POST /api/chat          send a chat message to the AI agent
    /admin/...              admin panel (see admin.py)
"""

from __future__ import annotations

import datetime as dt
import logging
import uuid

from flask import Flask, jsonify, make_response, render_template, request, session

from booking_assistant import agent, bookings, calendar_service, client_store, config, csrf
from booking_assistant.admin import admin_bp

log = logging.getLogger(__name__)

NAME_COOKIE = "client_name"
MAX_MESSAGE_LENGTH = 2000


def _browser_sid() -> str:
    """Return this browser's id, creating it on the first visit."""
    sid = session.get("sid")
    if not sid:
        sid = uuid.uuid4().hex
        session["sid"] = sid
    client_store.ensure_session(sid)
    return sid


def _client_sid(browser_sid: str) -> str:
    return client_store.get_session_client_sid(browser_sid) or browser_sid


def _known_first_name(browser_sid: str) -> str:
    client = client_store.get_client(_client_sid(browser_sid)) or {}
    return (client.get("first_name") or request.cookies.get(NAME_COOKIE) or "").strip()


def _render_page(template: str):
    sid = _browser_sid()
    name = _known_first_name(sid)
    response = make_response(
        render_template(
            template, client_name=name, business_name=config.BUSINESS_NAME, business_address=config.BUSINESS_ADDRESS
        )
    )
    if name:
        response.set_cookie(NAME_COOKIE, name, max_age=60 * 60 * 24 * 180, samesite="Lax")
    return response


def create_app() -> Flask:
    app = Flask(__name__)
    app.secret_key = config.FLASK_SECRET_KEY
    # The browser doesn't send the session cookie on cross-site POSTs (a second layer next to CSRF tokens).
    app.config.update(SESSION_COOKIE_SAMESITE="Lax", SESSION_COOKIE_HTTPONLY=True)
    app.jinja_env.globals["csrf_token"] = csrf.get_token
    if config.BEHIND_PROXY:
        from werkzeug.middleware.proxy_fix import ProxyFix

        app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1)  # type: ignore[method-assign]
    app.register_blueprint(admin_bp)
    client_store.init_db()
    client_store.prune_chat_history(config.CHAT_RETENTION_HOURS * 3600)

    if config.FLASK_SECRET_KEY == "dev-only-change-me":
        log.warning("FLASK_SECRET_KEY is not set. Fine for local testing only.")

    @app.get("/")
    def index():
        return _render_page("index.html")

    @app.get("/calendar")
    def calendar_page():
        return _render_page("calendar.html")

    @app.get("/api/availability")
    def api_availability():
        date = request.args.get("date")
        if not calendar_service.is_valid_date(date):
            return jsonify(error="Use ?date=YYYY-MM-DD"), 400

        free = calendar_service.get_free_slots(date)
        if free is None:
            return jsonify(error="The calendar is not reachable right now."), 503
        now = dt.datetime.now(calendar_service.TZ)
        day_slots = calendar_service.build_day_slots(date)
        slots = [
            {"time": s["time"], "status": "free" if s["time"] in free else "busy"}
            for s in day_slots
            if s["start"] > now  # times that have already passed are not shown
        ]
        return jsonify(date=date, closed=not day_slots, slots=slots)

    @app.post("/api/book")
    def api_book():
        payload = request.get_json(silent=True) or {}
        date = payload.get("date")
        time = payload.get("time")
        name = payload.get("name") or ""

        if not (
            calendar_service.is_valid_date(date) and isinstance(time, str) and isinstance(name, str) and name.strip()
        ):
            return jsonify(ok=False, error="Missing fields: date, time and name are required."), 400
        name = name.strip()
        if len(name) > 80:
            return jsonify(ok=False, error="Name is too long."), 400

        sid = _browser_sid()
        client_sid = _client_sid(sid)
        contact = payload.get("contact")
        if isinstance(contact, str) and contact.strip():
            details = client_store.parse_contact(contact)
            if not details:
                return jsonify(ok=False, error="That phone number or email doesn't look right."), 400
            client_store.save_client(client_sid, **details)

        result, _ = bookings.book(client_sid, date, time, name)
        if result == bookings.NEEDS_CONTACT:
            return jsonify(ok=False, error="Please add a phone number or email so we can reach you."), 400
        if result == bookings.TAKEN:
            return jsonify(ok=False, error="This time is no longer available."), 409
        if result == bookings.UNREACHABLE:
            return jsonify(ok=False, error="The calendar is not reachable right now."), 503
        if result != bookings.BOOKED:
            return jsonify(ok=False, error="The booking could not be created."), 500

        response = jsonify(ok=True, message=f"Booked for {name} on {date} at {time}.")
        response.set_cookie(NAME_COOKIE, name.split(" ")[0], max_age=60 * 60 * 24 * 180, samesite="Lax")
        return response

    @app.post("/api/chat")
    def api_chat():
        payload = request.get_json(silent=True) or {}
        message = payload.get("message")
        message = message.strip() if isinstance(message, str) else ""
        if not message:
            return jsonify(error="Empty message."), 400
        if len(message) > MAX_MESSAGE_LENGTH:
            return jsonify(reply="That message is too long. Please keep it shorter."), 400

        sid = _browser_sid()
        limit_sid = _client_sid(sid)
        if client_store.count_recent_questions(limit_sid, config.QUESTION_WINDOW_SECONDS) >= config.MAX_QUESTIONS:
            return jsonify(reply=config.LIMIT_MESSAGE), 429

        try:
            reply = agent.reply(sid, message)
        except Exception:
            log.exception("Chat error")
            return jsonify(reply="Sorry, something went wrong. Please try again in a moment."), 500

        client_store.log_question(limit_sid)
        return jsonify(reply=reply)

    return app
