"""
Admin panel (`/admin`): manage clients, passwords, profiles and rate limits.

The panel is disabled until ADMIN_PASSWORD is set in `.env`.
"""

from __future__ import annotations

import hmac
import uuid
from functools import wraps
from pathlib import Path

from flask import Blueprint, abort, flash, redirect, render_template, request, session, url_for

from booking_assistant import client_store, config, csrf, knowledge_base

admin_bp = Blueprint("admin", __name__, url_prefix="/admin")


@admin_bp.before_request
def _admin_enabled():
    """With no ADMIN_PASSWORD the panel doesn't exist: every URL is a 404."""
    if not config.ADMIN_PASSWORD:
        abort(404)


csrf.protect(admin_bp)  # runs after the check above

PROFILE_TEMPLATE = "_template.md"


def _login_required(view):
    @wraps(view)
    def wrapper(*args, **kwargs):
        if not config.ADMIN_PASSWORD:
            abort(404)
        if not session.get("admin"):
            return redirect(url_for("admin.login"))
        return view(*args, **kwargs)

    return wrapper


def _form(name: str) -> str:
    return (request.form.get(name) or "").strip()


def _back(user_number: str = ""):
    """Redirect to the dashboard, keeping the selected client and search."""
    return redirect(url_for("admin.dashboard", client=user_number or None, q=_form("q") or None))


def _matches(client: dict, query: str) -> bool:
    haystack = " ".join(
        str(client.get(k) or "") for k in ("first_name", "last_name", "user_number", "phone", "email")
    ).lower()
    return query.lower() in haystack


def _full_name(client: dict) -> str:
    return " ".join(p for p in (client.get("first_name"), client.get("last_name")) if p) or "(no name)"


def _profile_path(client: dict) -> Path:
    """Path of the client's profile file, always inside the profiles folder."""
    name = Path(client.get("profile_file") or f"{client['user_number']}.md").name
    if Path(name).suffix.lower() not in {".md", ".txt"}:
        name = f"{Path(name).stem}.md"
    return knowledge_base.PROFILES_DIR / name


def _load_or_create_profile(client: dict) -> tuple[str, str]:
    """Return (file name, content), creating the file from the template if needed."""
    path = _profile_path(client)
    if not path.exists():
        knowledge_base.PROFILES_DIR.mkdir(parents=True, exist_ok=True)
        template = knowledge_base.PROFILES_DIR / PROFILE_TEMPLATE
        text = template.read_text(encoding="utf-8") if template.exists() else "# Client notes - [FULL NAME]\n"
        path.write_text(text.replace("[FULL NAME]", _full_name(client)), encoding="utf-8")
    if client.get("profile_file") != path.name:
        client_store.save_client(client["sid"], profile_file=path.name)
    return path.name, path.read_text(encoding="utf-8")


def _selected_client(key: str) -> dict | None:
    """Find a client by user number, or by sid (leads are linked by sid)."""
    if not key:
        return None
    return client_store.get_client_by_user_number(key) or client_store.get_client(key)


@admin_bp.route("/login", methods=["GET", "POST"])
def login():
    if not config.ADMIN_PASSWORD:
        abort(404)
    if request.method == "POST":
        lock_key = f"admin:{request.remote_addr}"
        window = config.LOGIN_LOCK_MINUTES * 60
        wait = client_store.lockout_seconds_left(lock_key, config.LOGIN_MAX_ATTEMPTS, window)
        if wait:
            flash(f"Too many wrong passwords. Try again in {-(-wait // 60)} minute(s).", "error")
            return render_template("admin/login.html", business_name=config.BUSINESS_NAME), 429
        if hmac.compare_digest(_form("password").encode(), config.ADMIN_PASSWORD.encode()):
            client_store.clear_login_failures(lock_key)
            session.clear()  # a fresh session on login
            session["admin"] = True
            return redirect(url_for("admin.dashboard"))
        client_store.record_login_failure(lock_key, window)
        flash("Wrong password.", "error")
    return render_template("admin/login.html", business_name=config.BUSINESS_NAME)


@admin_bp.post("/logout")
def logout():
    session.pop("admin", None)
    return redirect(url_for("admin.login"))


@admin_bp.get("/")
@_login_required
def dashboard():
    query = (request.args.get("q") or "").strip()
    key = (request.args.get("client") or "").strip()

    registered = client_store.list_registered_clients()
    leads = client_store.list_leads()
    if query:
        registered = [c for c in registered if _matches(c, query)]
        leads = [c for c in leads if _matches(c, query)]

    summary, profile_name, profile_text = None, "", ""
    selected = _selected_client(key)
    if key and not selected:
        flash("No client found with that user number.", "error")
    if selected:
        summary = client_store.get_client_summary(selected["sid"], config.QUESTION_WINDOW_SECONDS)
        if selected["client_type"] == "registered":
            profile_name, profile_text = _load_or_create_profile(selected)

    return render_template(
        "admin/dashboard.html",
        business_name=config.BUSINESS_NAME,
        registered=registered,
        leads=leads,
        q=query,
        selected=selected,
        summary=summary,
        profile_name=profile_name,
        profile_text=profile_text,
    )


@admin_bp.post("/clients")
@_login_required
def create_client():
    first_name, last_name, phone = _form("first_name"), _form("last_name"), _form("phone")
    if not any((first_name, last_name, phone)):
        flash("Give at least a first name, last name or phone number.", "error")
        return _back()

    sid = uuid.uuid4().hex
    client = client_store.save_client(
        sid, first_name=first_name, last_name=last_name, phone=phone, email=_form("email")
    )
    client_store.mark_client_registered(sid)
    if request.form.get("password"):
        client_store.set_client_password(sid, request.form["password"])
    _load_or_create_profile(client_store.get_client(sid) or client)
    flash(f"Client {client['user_number']} created.", "success")
    return _back(client["user_number"])


@admin_bp.post("/clients/<user_number>/details")
@_login_required
def update_client(user_number: str):
    client = client_store.get_client_by_user_number(user_number) or abort(404)
    client_store.save_client(
        client["sid"],
        first_name=_form("first_name"),
        last_name=_form("last_name"),
        phone=_form("phone"),
        email=_form("email"),
    )
    flash("Client details saved.", "success")
    return _back(user_number)


@admin_bp.post("/clients/<user_number>/password")
@_login_required
def set_password(user_number: str):
    client = client_store.get_client_by_user_number(user_number) or abort(404)
    password = request.form.get("password") or ""
    if not password.strip():
        flash("The password cannot be empty.", "error")
    else:
        client_store.set_client_password(client["sid"], password)
        flash(f"Password updated for {user_number}.", "success")
    return _back(user_number)


@admin_bp.post("/clients/<user_number>/questions")
@_login_required
def set_questions(user_number: str):
    client = client_store.get_client_by_user_number(user_number) or abort(404)
    if request.form.get("action") == "clear":
        client_store.clear_questions(client["sid"])
        flash("Question history cleared.", "success")
        return _back(user_number)
    try:
        count = int(_form("count"))
        client_store.set_recent_questions(client["sid"], config.QUESTION_WINDOW_SECONDS, count)
        flash(f"Recent questions set to {count}.", "success")
    except ValueError:
        flash("The question count must be a whole number of 0 or more.", "error")
    return _back(user_number)


@admin_bp.post("/clients/<user_number>/profile")
@_login_required
def save_profile(user_number: str):
    client = client_store.get_client_by_user_number(user_number) or abort(404)
    path = _profile_path(client)
    knowledge_base.PROFILES_DIR.mkdir(parents=True, exist_ok=True)
    path.write_text(request.form.get("profile_text") or "", encoding="utf-8")
    client_store.save_client(client["sid"], profile_file=path.name)
    flash(f"Profile saved ({path.name}).", "success")
    return _back(user_number)


@admin_bp.post("/leads/<sid>/register")
@_login_required
def register_lead(sid: str):
    client = client_store.get_client(sid) or abort(404)
    client_store.mark_client_registered(sid)
    flash(f"{_full_name(client)} is now a registered client.", "success")
    return _back(client["user_number"])


@admin_bp.post("/leads/<sid>/delete")
@_login_required
def delete_lead(sid: str):
    if client_store.delete_lead(sid):
        flash("Lead deleted.", "success")
    else:
        flash("Could not delete: not found or already registered.", "error")
    return _back()
