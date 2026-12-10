"""
SQLite storage for clients, bookings, browser sessions and the chat rate limit.

Tables:
    clients   (sid, first_name, last_name, phone, email, profile_file,
               user_number, password_hash, client_type, created_at, updated_at)
    bookings  (id, sid, date, time, name, event_id, status, created_at)
    questions (id, sid, ts)  -- one row per chat message, for rate limiting
    sessions  (browser_sid, client_sid, pending_user_number, created_at, updated_at)

A "sid" is a random id. Every browser gets one (stored in the Flask session).
When a client logs in to the private area, the browser sid is linked to the
client's own sid in the `sessions` table.

Client types:
    lead        someone who chatted and left some details, but has no account
    registered  a client with a user number and password
"""

from __future__ import annotations

import hashlib
import hmac
import re
import secrets
import sqlite3
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from booking_assistant import config

DB_PATH: Path = config.DATABASE_FILE

_CLIENT_COLUMNS = (
    "sid, first_name, last_name, phone, email, profile_file, user_number, "
    "password_hash, client_type, created_at, updated_at"
)
_BOOKING_COLUMNS = "id, date, time, name, event_id, status, created_at"
_PBKDF2_ITERATIONS = 200_000
_EMAIL_RE = re.compile(r"^[\w.+-]+@[\w-]+(\.[\w-]+)+$")
_PHONE_RE = re.compile(r"^\+?[\d\s().-]{6,25}$")


def is_valid_email(value: str) -> bool:
    return bool(_EMAIL_RE.match(value.strip()))


def is_valid_phone(value: str) -> bool:
    """Loose check: digits with optional +, spaces, dots, dashes or brackets, at least 6 digits."""
    value = value.strip()
    return bool(_PHONE_RE.match(value)) and sum(c.isdigit() for c in value) >= 6


def parse_contact(value: str) -> dict | None:
    """Read "a phone number or an email" typed in one field.

    Returns {"email": ...} or {"phone": ...}, or None if it is neither.
    """
    value = value.strip()
    if "@" in value:
        return {"email": value} if is_valid_email(value) else None
    return {"phone": value} if is_valid_phone(value) else None


def has_contact(client: dict | None) -> bool:
    """True if the client can be reached: they have a phone number or an email."""
    return bool(client and (client.get("phone") or client.get("email")))


@contextmanager
def _connect() -> Iterator[sqlite3.Connection]:
    con = sqlite3.connect(DB_PATH)
    con.row_factory = sqlite3.Row
    try:
        yield con
        con.commit()
    finally:
        con.close()


def _now() -> int:
    return int(time.time())


def init_db() -> None:
    """Create the tables if they do not exist yet."""
    with _connect() as con:
        con.executescript(
            """
            CREATE TABLE IF NOT EXISTS clients (
                sid           TEXT PRIMARY KEY,
                first_name    TEXT,
                last_name     TEXT,
                phone         TEXT,
                email         TEXT,
                profile_file  TEXT,
                user_number   TEXT UNIQUE,
                password_hash TEXT,
                client_type   TEXT NOT NULL DEFAULT 'lead',
                created_at    INTEGER NOT NULL,
                updated_at    INTEGER NOT NULL
            );

            CREATE TABLE IF NOT EXISTS bookings (
                id         INTEGER PRIMARY KEY AUTOINCREMENT,
                sid        TEXT NOT NULL,
                date       TEXT NOT NULL,
                time       TEXT NOT NULL,
                name       TEXT,
                event_id   TEXT,
                status     TEXT NOT NULL DEFAULT 'active',
                created_at INTEGER NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_bookings_sid ON bookings(sid);

            CREATE TABLE IF NOT EXISTS questions (
                id  INTEGER PRIMARY KEY AUTOINCREMENT,
                sid TEXT NOT NULL,
                ts  INTEGER NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_questions_sid_ts ON questions(sid, ts);

            CREATE TABLE IF NOT EXISTS sessions (
                browser_sid         TEXT PRIMARY KEY,
                client_sid          TEXT,
                pending_user_number TEXT,
                created_at          INTEGER NOT NULL,
                updated_at          INTEGER NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_sessions_client_sid ON sessions(client_sid);

            CREATE TABLE IF NOT EXISTS chat_messages (
                id          INTEGER PRIMARY KEY AUTOINCREMENT,
                browser_sid TEXT NOT NULL,
                role        TEXT NOT NULL CHECK (role IN ('user', 'model')),
                text        TEXT NOT NULL,
                ts          INTEGER NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_chat_messages_sid ON chat_messages(browser_sid, id);
            CREATE INDEX IF NOT EXISTS idx_chat_messages_ts ON chat_messages(ts);

            CREATE TABLE IF NOT EXISTS slot_claims (
                date TEXT NOT NULL,
                time TEXT NOT NULL,
                ts   INTEGER NOT NULL,
                PRIMARY KEY (date, time)
            );

            CREATE TABLE IF NOT EXISTS login_failures (
                id  INTEGER PRIMARY KEY AUTOINCREMENT,
                key TEXT NOT NULL,
                ts  INTEGER NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_login_failures_key_ts ON login_failures(key, ts);
            """
        )


# --- Passwords ----------------------------------------------------------------


def hash_password(password: str, salt_hex: str | None = None) -> str:
    """Return a PBKDF2-SHA256 hash in the format `salt_hex$hash_hex`."""
    salt = bytes.fromhex(salt_hex) if salt_hex else secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, _PBKDF2_ITERATIONS)
    return f"{salt.hex()}${digest.hex()}"


def _password_matches(stored_hash: str | None, password: str) -> bool:
    if not stored_hash or "$" not in stored_hash:
        return False
    salt_hex, _ = stored_hash.split("$", 1)
    return hmac.compare_digest(hash_password(password, salt_hex=salt_hex), stored_hash)


# --- Clients ------------------------------------------------------------------


def _assign_user_number(con: sqlite3.Connection, sid: str) -> str:
    """Give the client a stable user number such as U000123 (if missing)."""
    row = con.execute("SELECT rowid, user_number FROM clients WHERE sid = ?", (sid,)).fetchone()
    if row is None:
        raise ValueError(f"No client with sid {sid}")
    if row["user_number"]:
        return str(row["user_number"])
    number = f"U{int(row['rowid']):06d}"
    con.execute("UPDATE clients SET user_number = ? WHERE sid = ?", (number, sid))
    return number


def get_client(sid: str) -> dict | None:
    with _connect() as con:
        row = con.execute(f"SELECT {_CLIENT_COLUMNS} FROM clients WHERE sid = ?", (sid,)).fetchone()
        return dict(row) if row else None


def get_client_by_user_number(user_number: str) -> dict | None:
    """Find a client by user number (case-insensitive, e.g. `u000001`)."""
    with _connect() as con:
        row = con.execute(
            f"SELECT {_CLIENT_COLUMNS} FROM clients WHERE UPPER(user_number) = UPPER(?)",
            (user_number.strip(),),
        ).fetchone()
        return dict(row) if row else None


def save_client(
    sid: str,
    first_name: str | None = None,
    last_name: str | None = None,
    phone: str | None = None,
    email: str | None = None,
    profile_file: str | None = None,
    password_hash: str | None = None,
) -> dict:
    """Create or update a client.

    Empty values never overwrite stored ones, so details can be filled in
    gradually during a conversation.
    """
    now = _now()
    fields = {
        "first_name": first_name,
        "last_name": last_name,
        "phone": phone,
        "email": email,
        "profile_file": profile_file,
        "password_hash": password_hash,
    }
    with _connect() as con:
        exists = con.execute("SELECT 1 FROM clients WHERE sid = ?", (sid,)).fetchone()
        if exists is None:
            con.execute(
                "INSERT INTO clients (sid, first_name, last_name, phone, email, profile_file, "
                "password_hash, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (sid, *(v or None for v in fields.values()), now, now),
            )
        else:
            assignments = ", ".join(f"{name} = COALESCE(NULLIF(?, ''), {name})" for name in fields)
            con.execute(
                f"UPDATE clients SET {assignments}, updated_at = ? WHERE sid = ?",
                (*(v or "" for v in fields.values()), now, sid),
            )
        _assign_user_number(con, sid)
    return get_client(sid) or {}


def set_client_password(sid: str, password: str) -> dict:
    """Store a new password for the client (hashed) and mark them as registered."""
    if not password:
        raise ValueError("Password cannot be empty")
    client = save_client(sid, password_hash=hash_password(password))
    mark_client_registered(sid)
    return get_client(sid) or client


def authenticate(user_number: str, password: str) -> dict | None:
    """Return the client if the user number and password match."""
    client = get_client_by_user_number(user_number)
    if not client or not _password_matches(client.get("password_hash"), password):
        return None
    return client


def list_clients() -> list[dict]:
    with _connect() as con:
        rows = con.execute(f"SELECT {_CLIENT_COLUMNS} FROM clients ORDER BY rowid").fetchall()
        return [dict(r) for r in rows]


def list_registered_clients() -> list[dict]:
    with _connect() as con:
        rows = con.execute(
            f"SELECT {_CLIENT_COLUMNS} FROM clients WHERE client_type = 'registered' ORDER BY rowid"
        ).fetchall()
        return [dict(r) for r in rows]


def list_leads() -> list[dict]:
    """Return leads that left at least a name or phone number."""
    with _connect() as con:
        rows = con.execute(
            f"SELECT {_CLIENT_COLUMNS} FROM clients WHERE client_type = 'lead' "
            "AND (COALESCE(first_name, '') != '' OR COALESCE(last_name, '') != '' "
            "OR COALESCE(phone, '') != '') ORDER BY updated_at DESC"
        ).fetchall()
        return [dict(r) for r in rows]


def mark_client_registered(sid: str) -> None:
    with _connect() as con:
        con.execute(
            "UPDATE clients SET client_type = 'registered', updated_at = ? WHERE sid = ?",
            (_now(), sid),
        )


def delete_lead(sid: str) -> bool:
    """Delete a lead and everything linked to it. Registered clients are never deleted."""
    with _connect() as con:
        row = con.execute("SELECT 1 FROM clients WHERE sid = ? AND client_type = 'lead'", (sid,)).fetchone()
        if not row:
            return False
        con.execute("DELETE FROM bookings WHERE sid = ?", (sid,))
        con.execute("DELETE FROM questions WHERE sid = ?", (sid,))
        con.execute("DELETE FROM sessions WHERE client_sid = ? OR browser_sid = ?", (sid, sid))
        con.execute("DELETE FROM clients WHERE sid = ?", (sid,))
        return True


def get_client_summary(sid: str, window_seconds: int) -> dict | None:
    """Client record plus all bookings and question counters (for the admin panel)."""
    client = get_client(sid)
    if not client:
        return None
    return {
        "client": client,
        "bookings": get_bookings(sid, active_only=False),
        "recent_questions": count_recent_questions(sid, window_seconds),
        "total_questions": count_total_questions(sid),
    }


# --- Bookings -----------------------------------------------------------------


def save_booking(sid: str, date: str, time_: str, name: str | None, event_id: str | None = None) -> int:
    """Store an active booking and return its id."""
    with _connect() as con:
        cur = con.execute(
            "INSERT INTO bookings (sid, date, time, name, event_id, status, created_at) "
            "VALUES (?, ?, ?, ?, ?, 'active', ?)",
            (sid, date, time_, name, event_id, _now()),
        )
        return int(cur.lastrowid or 0)


def get_bookings(sid: str, active_only: bool = True) -> list[dict]:
    sql = f"SELECT {_BOOKING_COLUMNS} FROM bookings WHERE sid = ?"
    if active_only:
        sql += " AND status = 'active'"
    sql += " ORDER BY date, time"
    with _connect() as con:
        return [dict(r) for r in con.execute(sql, (sid,)).fetchall()]


def find_booking(sid: str, date: str, time_: str, active_only: bool = True) -> dict | None:
    """Find the client's most recent booking at this date and time."""
    sql = f"SELECT {_BOOKING_COLUMNS} FROM bookings WHERE sid = ? AND date = ? AND time = ?"
    if active_only:
        sql += " AND status = 'active'"
    sql += " ORDER BY id DESC LIMIT 1"
    with _connect() as con:
        row = con.execute(sql, (sid, date, time_)).fetchone()
        return dict(row) if row else None


def mark_booking_cancelled(booking_id: int) -> None:
    with _connect() as con:
        con.execute("UPDATE bookings SET status = 'cancelled' WHERE id = ?", (booking_id,))


def move_booking(booking_id: int, new_date: str, new_time: str) -> None:
    with _connect() as con:
        con.execute(
            "UPDATE bookings SET date = ?, time = ? WHERE id = ?",
            (new_date, new_time, booking_id),
        )


def merge_client_session(source_sid: str, target_sid: str) -> None:
    """Move details and bookings from a temporary browser client into a real client.

    Used after login: anything the visitor shared before logging in is kept.
    """
    if not source_sid or not target_sid or source_sid == target_sid:
        return

    with _connect() as con:
        source = con.execute("SELECT * FROM clients WHERE sid = ?", (source_sid,)).fetchone()
        target = con.execute("SELECT 1 FROM clients WHERE sid = ?", (target_sid,)).fetchone()
        if target is None:
            return

        if source is not None:
            fields = ("first_name", "last_name", "phone", "email", "profile_file")
            assignments = ", ".join(f"{name} = COALESCE(NULLIF({name}, ''), ?)" for name in fields)
            con.execute(
                f"UPDATE clients SET {assignments}, updated_at = ? WHERE sid = ?",
                (*(source[name] or "" for name in fields), _now(), target_sid),
            )
        con.execute("UPDATE bookings SET sid = ? WHERE sid = ?", (target_sid, source_sid))
        if source is not None:
            con.execute("DELETE FROM clients WHERE sid = ?", (source_sid,))


# --- Browser sessions -----------------------------------------------------------


def ensure_session(browser_sid: str) -> dict:
    """Make sure a session row exists for this browser and return it."""
    now = _now()
    with _connect() as con:
        con.execute(
            "INSERT OR IGNORE INTO sessions (browser_sid, created_at, updated_at) VALUES (?, ?, ?)",
            (browser_sid, now, now),
        )
        con.execute("UPDATE sessions SET updated_at = ? WHERE browser_sid = ?", (now, browser_sid))
    return get_session(browser_sid) or {}


def get_session(browser_sid: str) -> dict | None:
    with _connect() as con:
        row = con.execute(
            "SELECT browser_sid, client_sid, pending_user_number, created_at, updated_at "
            "FROM sessions WHERE browser_sid = ?",
            (browser_sid,),
        ).fetchone()
        return dict(row) if row else None


def _update_session(browser_sid: str, **values: str | None) -> None:
    ensure_session(browser_sid)
    assignments = ", ".join(f"{name} = ?" for name in values)
    with _connect() as con:
        con.execute(
            f"UPDATE sessions SET {assignments}, updated_at = ? WHERE browser_sid = ?",
            (*values.values(), _now(), browser_sid),
        )


def set_session_client(browser_sid: str, client_sid: str | None) -> None:
    """Link this browser to a logged-in client (or unlink with None)."""
    _update_session(browser_sid, client_sid=client_sid)


def get_session_client_sid(browser_sid: str) -> str | None:
    """Return the sid of the client logged in on this browser, if any."""
    value = (get_session(browser_sid) or {}).get("client_sid")
    return str(value) if value else None


def set_pending_user_number(browser_sid: str, user_number: str | None) -> None:
    """Remember a user number typed before the password, between two messages."""
    _update_session(browser_sid, pending_user_number=user_number)


def get_pending_user_number(browser_sid: str) -> str | None:
    value = (get_session(browser_sid) or {}).get("pending_user_number")
    return str(value) if value else None


def log_out_session(browser_sid: str) -> None:
    """Close the private area on this browser and forget the conversation,
    so the next person on this browser can't ask the model what was said."""
    _update_session(browser_sid, client_sid=None, pending_user_number=None)
    clear_chat_history(browser_sid)


# --- Chat history -----------------------------------------------------------------


def add_chat_message(browser_sid: str, role: str, text: str) -> None:
    with _connect() as con:
        con.execute(
            "INSERT INTO chat_messages (browser_sid, role, text, ts) VALUES (?, ?, ?, ?)",
            (browser_sid, role, text, _now()),
        )


def get_chat_history(browser_sid: str, limit: int, max_age_seconds: int) -> list[dict]:
    """The last `limit` messages of this browser's chat, oldest first."""
    with _connect() as con:
        rows = con.execute(
            "SELECT role, text FROM chat_messages WHERE browser_sid = ? AND ts >= ? ORDER BY id DESC LIMIT ?",
            (browser_sid, _now() - max_age_seconds, limit),
        ).fetchall()
    return [dict(r) for r in reversed(rows)]


def clear_chat_history(browser_sid: str) -> None:
    with _connect() as con:
        con.execute("DELETE FROM chat_messages WHERE browser_sid = ?", (browser_sid,))


def prune_chat_history(max_age_seconds: int) -> int:
    """Delete messages older than `max_age_seconds`. Returns how many were deleted."""
    with _connect() as con:
        return con.execute("DELETE FROM chat_messages WHERE ts < ?", (_now() - max_age_seconds,)).rowcount


# --- Slot claims ------------------------------------------------------------------
# A claim is a short lock on one date and time, shared by every server process.


def claim_slot(date: str, time_: str, stale_seconds: int = 120) -> bool:
    """Try to claim a slot. Returns False if someone else holds it right now.

    Claims older than `stale_seconds` are ignored, so a crashed request can't
    block a slot forever.
    """
    with _connect() as con:
        con.execute("DELETE FROM slot_claims WHERE ts < ?", (_now() - stale_seconds,))
        try:
            con.execute("INSERT INTO slot_claims (date, time, ts) VALUES (?, ?, ?)", (date, time_, _now()))
        except sqlite3.IntegrityError:
            return False
    return True


def release_slot(date: str, time_: str) -> None:
    with _connect() as con:
        con.execute("DELETE FROM slot_claims WHERE date = ? AND time = ?", (date, time_))


# --- Password lockout -------------------------------------------------------------
# `key` says what is being protected, e.g. "client:U000001" or "admin:203.0.113.7".


def lockout_seconds_left(key: str, max_attempts: int, window_seconds: int) -> int:
    """Seconds until `key` may try again, or 0 if it is not locked.

    Locked means `max_attempts` failures within the last `window_seconds`; it
    unlocks when the oldest of those failures is older than the window.
    """
    with _connect() as con:
        rows = con.execute(
            "SELECT ts FROM login_failures WHERE key = ? AND ts >= ? ORDER BY ts DESC LIMIT ?",
            (key, _now() - window_seconds, max_attempts),
        ).fetchall()
    if len(rows) < max_attempts:
        return 0
    return max(1, rows[-1]["ts"] + window_seconds - _now())


def record_login_failure(key: str, window_seconds: int) -> None:
    with _connect() as con:
        con.execute("DELETE FROM login_failures WHERE ts < ?", (_now() - window_seconds,))
        con.execute("INSERT INTO login_failures (key, ts) VALUES (?, ?)", (key, _now()))


def clear_login_failures(key: str) -> None:
    with _connect() as con:
        con.execute("DELETE FROM login_failures WHERE key = ?", (key,))


# --- Rate limit -----------------------------------------------------------------


def log_question(sid: str) -> None:
    with _connect() as con:
        con.execute("INSERT INTO questions (sid, ts) VALUES (?, ?)", (sid, _now()))


def count_recent_questions(sid: str, window_seconds: int) -> int:
    since = _now() - window_seconds
    with _connect() as con:
        (count,) = con.execute("SELECT COUNT(*) FROM questions WHERE sid = ? AND ts >= ?", (sid, since)).fetchone()
        return int(count)


def count_total_questions(sid: str) -> int:
    with _connect() as con:
        (count,) = con.execute("SELECT COUNT(*) FROM questions WHERE sid = ?", (sid,)).fetchone()
        return int(count)


def set_recent_questions(sid: str, window_seconds: int, new_total: int) -> None:
    """Admin helper: force the number of questions counted in the current window."""
    if new_total < 0:
        raise ValueError("Question count cannot be negative")
    now = _now()
    with _connect() as con:
        con.execute("DELETE FROM questions WHERE sid = ? AND ts >= ?", (sid, now - window_seconds))
        con.executemany("INSERT INTO questions (sid, ts) VALUES (?, ?)", [(sid, now)] * new_total)


def clear_questions(sid: str) -> None:
    with _connect() as con:
        con.execute("DELETE FROM questions WHERE sid = ?", (sid,))
