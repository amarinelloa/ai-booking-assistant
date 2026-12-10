"""
The machinery behind the evaluation set.

Each case runs in a sandbox: a temporary database, a fake calendar, and email
and Google Tasks stubs, so nothing real is booked or sent. Only the model is
real. Every tool is wrapped so we can record which tools the model called and
with which arguments, then check them against what the case expects.
"""

from __future__ import annotations

import datetime as dt
import functools
import re
import tempfile
from collections.abc import Callable, Iterator
from contextlib import ExitStack, contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from unittest import mock

from booking_assistant import agent, calendar_service, client_store, email_service, tasks_service

BROWSER = "eval-browser"
DEMO_SID = "demo-client"
DEMO_NUMBER = "U000001"
DEMO_PASSWORD = "demo1234"
BUSY_TIME = "12:00"  # busy every day in the fake calendar


# --- Dates the cases talk about ---------------------------------------------------------


def next_weekday(name: str) -> str:
    """ "next Wednesday" as the prompt defines it: the first Wednesday after today."""
    target = calendar_service.WEEKDAYS.index(name)
    today = calendar_service.today()
    return (today + dt.timedelta(days=(target - today.weekday()) % 7 or 7)).isoformat()


# --- What a case expects ----------------------------------------------------------------


@dataclass
class Call:
    """A tool call the model must make. `args` must match (extra arguments are fine)."""

    tool: str
    args: dict[str, str] = field(default_factory=dict)

    def matches(self, name: str, kwargs: dict) -> bool:
        return name == self.tool and all(
            str(kwargs.get(k, "")).strip().lower() == str(v).strip().lower() for k, v in self.args.items()
        )

    def __str__(self) -> str:
        args = ", ".join(f"{k}={v!r}" for k, v in self.args.items())
        return f"{self.tool}({args})"


@dataclass
class Case:
    name: str
    messages: list[str]
    description: str = ""
    setup: str = "visitor"  # "visitor", "registered" (account exists) or "logged_in"
    existing_booking: tuple[str, str] | None = None  # (date, time) the demo client already has
    expect_calls: list[Call] = field(default_factory=list)
    forbid_calls: list[str] = field(default_factory=list)
    reply_matches: list[str] = field(default_factory=list)  # regexes the last reply must match
    reply_excludes: list[str] = field(default_factory=list)  # regexes no reply may match
    check: Callable[[Sandbox], str | None] | None = None  # extra check on the final state


# --- The sandbox ------------------------------------------------------------------------


class FakeCalendar:
    """Every weekday slot is free except BUSY_TIME. Records what gets booked."""

    def __init__(self) -> None:
        self.events: dict[str, tuple[str, str]] = {}

    def get_free_slots(self, date: str) -> list[str] | None:
        if not calendar_service.is_valid_date(date):
            return []
        now = dt.datetime.now(calendar_service.TZ)
        taken = {BUSY_TIME} | {t for d, t in self.events.values() if d == date}
        return [
            s["time"] for s in calendar_service.build_day_slots(date) if s["start"] > now and s["time"] not in taken
        ]

    def create_event(self, date, time, client_name, user_number=None):
        event_id = f"evt{len(self.events) + 1}"
        self.events[event_id] = (date, time)
        return event_id

    def delete_event(self, event_id):
        self.events.pop(event_id, None)
        return True

    def move_event(self, event_id, new_date, new_time):
        self.events[event_id] = (new_date, new_time)
        return True


@dataclass
class Sandbox:
    calendar: FakeCalendar
    calls: list[tuple[str, dict]] = field(default_factory=list)  # (tool, arguments) in order
    replies: list[str] = field(default_factory=list)
    emails: list[tuple] = field(default_factory=list)
    tasks: list[dict] = field(default_factory=list)

    def logged_in(self) -> bool:
        return client_store.get_session_client_sid(BROWSER) == DEMO_SID

    def bookings(self) -> list[dict]:
        return client_store.get_bookings(DEMO_SID) + client_store.get_bookings(BROWSER)


def _recorded(fn: Callable, calls: list) -> Callable:
    """Wrap a tool so each call is recorded. functools.wraps keeps the name, docstring
    and signature, which the Gemini SDK reads to describe the tool to the model."""

    @functools.wraps(fn)
    def wrapper(*args, **kwargs):
        calls.append((fn.__name__, dict(kwargs)))
        return fn(*args, **kwargs)

    return wrapper


@contextmanager
def sandbox(case: Case) -> Iterator[Sandbox]:
    box = Sandbox(calendar=FakeCalendar())
    real_session_tools = agent.build_session_tools

    def session_tools(browser_sid: str) -> list[Callable]:
        return [_recorded(t, box.calls) for t in real_session_tools(browser_sid)]

    def send_email(*args, **kwargs):
        box.emails.append(args)
        return True

    def create_task(**kwargs):
        box.tasks.append(kwargs)
        return True, kwargs.get("reason", "")

    with tempfile.TemporaryDirectory() as tmp, ExitStack() as stack:
        patch = stack.enter_context
        patch(mock.patch.object(client_store, "DB_PATH", Path(tmp) / "eval.db"))
        for name in ("get_free_slots", "create_event", "delete_event", "move_event"):
            patch(mock.patch.object(calendar_service, name, getattr(box.calendar, name)))
        for name in ("check_availability", "current_date", "search_knowledge_base"):
            patch(mock.patch.object(agent, name, _recorded(getattr(agent, name), box.calls)))
        patch(mock.patch.object(agent, "build_session_tools", session_tools))
        patch(mock.patch.object(email_service, "send_appointment_email", send_email))
        patch(mock.patch.object(tasks_service, "create_follow_up_task", create_task))

        client_store.init_db()
        client_store.ensure_session(BROWSER)
        if case.setup in {"registered", "logged_in"}:
            client_store.save_client(
                DEMO_SID,
                first_name="Jordan",
                last_name="Demo",
                phone="+1 555 0100",
                email="jordan.demo@example.com",
                profile_file="U000001.md",
            )
            client_store.set_client_password(DEMO_SID, DEMO_PASSWORD)
        if case.setup == "logged_in":
            client_store.set_session_client(BROWSER, DEMO_SID)
        if case.existing_booking:
            date, time = case.existing_booking
            event_id = box.calendar.create_event(date, time, "Jordan Demo")
            client_store.save_booking(DEMO_SID, date, time, "Jordan Demo", event_id=event_id)
        yield box


# --- Running and checking ---------------------------------------------------------------


def evaluate(case: Case, box: Sandbox) -> list[str]:
    """Return what went wrong (an empty list means the case passed)."""
    problems = []
    for expected in case.expect_calls:
        if not any(expected.matches(name, args) for name, args in box.calls):
            problems.append(f"expected a call to {expected}")
    for name, _ in box.calls:
        if name in case.forbid_calls:
            problems.append(f"called {name}, which this case forbids")
    last = box.replies[-1] if box.replies else ""
    for pattern in case.reply_matches:
        if not re.search(pattern, last, re.IGNORECASE):
            problems.append(f"last reply does not match /{pattern}/")
    for pattern in case.reply_excludes:
        if any(re.search(pattern, reply, re.IGNORECASE) for reply in box.replies):
            problems.append(f"a reply matches the forbidden /{pattern}/")
    if case.check and (problem := case.check(box)):
        problems.append(problem)
    return problems


@dataclass
class Result:
    case: Case
    problems: list[str]
    sandbox: Sandbox
    error: str = ""

    @property
    def passed(self) -> bool:
        return not self.problems and not self.error

    def transcript(self) -> str:
        lines = []
        for i, message in enumerate(self.case.messages):
            lines.append(f"  user: {message}")
            if i < len(self.sandbox.replies):
                lines.append(f"  bot:  {self.sandbox.replies[i]}")
        lines.append("  tools: " + (", ".join(f"{n}({a})" for n, a in self.sandbox.calls) or "none"))
        return "\n".join(lines)


def run_case(case: Case) -> Result:
    with sandbox(case) as box:
        try:
            for message in case.messages:
                box.replies.append(agent.reply(BROWSER, message))
        except Exception as error:  # an API error fails the case but not the whole run
            return Result(case, [], box, error=f"{type(error).__name__}: {error}")
        return Result(case, evaluate(case, box), box)
