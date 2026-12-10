"""
Application settings.

Every value is read from environment variables (usually through a local `.env`
file, see `.env.example`). Nothing in here should be changed by the bot or by
end users.
"""

from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

PROJECT_ROOT = Path(__file__).resolve().parent.parent


def _int_env(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, default))
    except (TypeError, ValueError):
        return default


def _path_env(name: str, default: str) -> Path:
    path = Path(os.getenv(name, default)).expanduser()
    return path if path.is_absolute() else PROJECT_ROOT / path


# --- Gemini -----------------------------------------------------------------
GOOGLE_API_KEY = os.getenv("GOOGLE_API_KEY", "")
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")

# --- Business ---------------------------------------------------------------
BUSINESS_NAME = os.getenv("BUSINESS_NAME", "Example Consulting")
BUSINESS_ADDRESS = os.getenv("BUSINESS_ADDRESS", "123 Example Street, Springfield")
TIMEZONE = os.getenv("TIMEZONE", "Europe/Madrid")

# --- Opening hours and appointment length -----------------------------------
OPENING_HOUR = _int_env("OPENING_HOUR", 8)  # first slot starts at 08:00
CLOSING_HOUR = _int_env("CLOSING_HOUR", 17)  # last slot ends at 17:00
SLOT_MINUTES = _int_env("SLOT_MINUTES", 60)  # 45 min session + 15 min buffer
SESSION_MINUTES = _int_env("SESSION_MINUTES", 45)  # length of the calendar event

# --- Google Calendar (service account) --------------------------------------
CALENDAR_ID = os.getenv("CALENDAR_ID", "")
GOOGLE_SERVICE_ACCOUNT_FILE = _path_env("GOOGLE_SERVICE_ACCOUNT_FILE", "service-account.json")

# --- Google Tasks (OAuth user credentials) ----------------------------------
GOOGLE_TASKS_CLIENT_SECRET_FILE = _path_env("GOOGLE_TASKS_CLIENT_SECRET_FILE", "credentials_tasks.json")
GOOGLE_TASKS_TOKEN_FILE = _path_env("GOOGLE_TASKS_TOKEN_FILE", "token_tasks.json")

# --- Email (Gmail SMTP with an app password) ---------------------------------
EMAIL_SENDER = os.getenv("EMAIL_SENDER", "").strip()
EMAIL_APP_PASSWORD = os.getenv("EMAIL_APP_PASSWORD", "").replace(" ", "").strip()

# --- Storage ----------------------------------------------------------------
DATABASE_FILE = _path_env("DATABASE_FILE", "clients.db")
KNOWLEDGE_BASE_DIR = _path_env("KNOWLEDGE_BASE_DIR", "knowledge_base")
PROFILES_DIR = KNOWLEDGE_BASE_DIR / "profiles"

# --- Web app and admin panel -------------------------------------------------
# Use long random values in any shared environment.
FLASK_SECRET_KEY = os.getenv("FLASK_SECRET_KEY", "dev-only-change-me")
ADMIN_PASSWORD = os.getenv("ADMIN_PASSWORD", "")  # empty = admin panel disabled

# --- Chat rate limit ----------------------------------------------------------
MAX_QUESTIONS = _int_env("MAX_QUESTIONS", 30)
QUESTION_WINDOW_SECONDS = _int_env("QUESTION_WINDOW_SECONDS", 60 * 60)
# Chat memory: how many past messages are sent to the model, and how long they are kept.
# Password lockout: after this many wrong passwords, wait this many minutes.
LOGIN_MAX_ATTEMPTS = _int_env("LOGIN_MAX_ATTEMPTS", 5)
LOGIN_LOCK_MINUTES = _int_env("LOGIN_LOCK_MINUTES", 15)
# Set to 1 when the app runs behind one reverse proxy (Render, Cloud Run, nginx),
# so the admin lockout sees the visitor's IP address instead of the proxy's.
BEHIND_PROXY = _int_env("BEHIND_PROXY", 0) == 1
CHAT_HISTORY_MESSAGES = _int_env("CHAT_HISTORY_MESSAGES", 30)
CHAT_RETENTION_HOURS = _int_env("CHAT_RETENTION_HOURS", 24)
LIMIT_MESSAGE = f"You have reached the limit of {MAX_QUESTIONS} questions per hour. Please wait a while and try again."
