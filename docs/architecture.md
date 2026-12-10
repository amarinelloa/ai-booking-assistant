# Architecture

## Request flow

```mermaid
sequenceDiagram
    participant B as Browser
    participant F as Flask (web.py)
    participant G as Gemini (agent.py)
    participant T as Tools
    participant C as Google Calendar

    B->>F: POST /api/chat {"message": "Anything free on Wednesday?"}
    F->>F: rate limit check (client_store)
    F->>F: load earlier messages (client_store)
    F->>G: new chat with a fresh prompt + history, send_message(...)
    G->>T: check_availability("2026-05-13")
    T->>C: list events for that day
    C-->>T: busy events
    T-->>G: ["09:00", "10:00", "14:00"]
    G-->>F: "Free times: [btn:09:00] [btn:10:00] [btn:14:00]"
    F->>F: fix_weekdays(reply), save both messages
    F-->>B: {"reply": "..."}
    B->>B: render [btn:HH:MM] as buttons
```

The **Google Gen AI SDK** runs the tool loop for us ("automatic function
calling"): when Gemini asks for a tool, the SDK calls the Python function and
sends the result back, up to 10 times per message.

The server keeps **no chat in memory**. For every message, `agent.reply()`
loads the last `CHAT_HISTORY_MESSAGES` messages of this browser from SQLite,
builds a new Gemini chat with a freshly written system prompt (today's date,
the logged-in client and their bookings), sends the message and saves the
question and answer. So conversations survive restarts, any server process can
answer any message, and the prompt never goes stale. Only the text of each
turn is stored, not tool calls: the model calls tools again when it needs
current data. Logging out deletes the conversation, and messages older than
`CHAT_RETENTION_HOURS` are dropped.

## Modules

| Module | Responsibility | Talks to |
|---|---|---|
| `web.py` | HTTP routes, browser sessions, rate limit | agent, bookings, calendar_service |
| `agent.py` | Builds the Gemini chat and the tools | everything below |
| `instructions.py` | The system prompt | config |
| `bookings.py` | Book / cancel / reschedule (calendar + database together), slot locking | calendar_service, client_store |
| `calendar_service.py` | Opening hours, free slots, Google Calendar API, date helpers | Google Calendar |
| `client_store.py` | All SQL | SQLite |
| `knowledge_base.py` | Document search and private profile reader | the file system |
| `email_service.py` | Email bodies, `.ics` invites, SMTP | Gmail |
| `tasks_service.py` | Staff follow-up tasks | Google Tasks |
| `admin.py`, `admin_cli.py` | Administration | client_store |
| `csrf.py` | CSRF tokens for the admin forms | Flask session |

Dependencies point one way: `web` → `agent` → services → `client_store`/APIs.
The services know nothing about Flask or Gemini, which is what makes them
easy to test.

## Identity and the private area

Every browser gets a random **browser sid** in its signed Flask session
cookie. Anonymous visitors are stored as clients under that sid, so details
they give ("I'm Sam, 555 0199") are remembered.

Logging in links the browser sid to the client's own sid in the `sessions`
table, and merges anything the visitor shared before logging in into the real
client record. From then on, tools act on the real client.

```
sessions:  browser_sid ──► client_sid ──► clients / bookings
                        └─► pending_user_number (between "U000001" and the password)
```

Wrong passwords are counted in the `login_failures` table. After
`LOGIN_MAX_ATTEMPTS` failures within `LOGIN_LOCK_MINUTES`, the **user number**
is locked (not the browser, so opening a new browser doesn't help), and while
it is locked the password isn't even checked. A successful login resets the
count. The admin login uses the same table, keyed by IP address.

## No double bookings

Checking that a time is free and creating the calendar event are two separate
calls to Google, so two people could both see 10:00 as free and both book it.
`bookings.hold_slot()` prevents that: before checking, it inserts a row for
that date and time into the `slot_claims` table, whose primary key is
`(date, time)`. Only one request can insert it; the others get "no longer
available" at once. The claim is deleted when the booking finishes (or fails),
and a claim older than two minutes is ignored, so a crashed request can't block
a slot. Because the lock is in the database, it works across several server
processes. The web calendar and the chat both book through this one function.

It only covers bookings made through this app: an event someone adds directly
in Google Calendar in the same second can still overlap.

Every booking also needs a way to reach the client: `bookings.book()` refuses
(`NEEDS_CONTACT`) until the client has a phone number or email saved. The
prompt asks for one too, but the rule lives in code, so the model can't skip it.

## Google Calendar connection

`calendar_service.connect_calendar()` reuses its connection. The service-account
credentials are loaded once and shared, so their access token (valid for an
hour, refreshed automatically) is reused instead of fetched before every
request. The API client itself is kept **per thread**, because it is not
thread-safe. A failed connection is not cached, so the next call tries again.


Login takes two chat messages (user number, then password). The pending
number is stored server-side, so the model doesn't have to remember it.

## Why some rules live in code

The prompt tells the model what to do, but every rule that matters is also
checked inside a tool:

| Rule | Enforced in |
|---|---|
| Bookings and profile only after login | `login_required_message()` in every private tool |
| Only free times can be booked or chosen for a reschedule | `book_appointment`, `bookings.reschedule` |
| No weekends, no past dates, valid date format | `check_availability` |
| Valid email addresses | `update_client_data`, `send_appointment_email` |
| A client only sees their own profile | the profile tool takes no arguments |

## Handling dates

Language models often pair a date with the wrong weekday. Two defences:

1. The system prompt includes a **reference calendar** (the next 30 dates and
   their weekdays) and tells the model to use it instead of calculating.
2. `fix_weekdays()` runs on every reply and corrects things like
   "Monday, May 13" to "Wednesday, May 13".

All times are timezone-aware (`zoneinfo`, set by `TIMEZONE`), so free slots
stay correct across daylight-saving changes.

## Data

- **SQLite** (`clients.db`): clients, bookings, sessions, chat history and the rate-limit log.
  It is created automatically on first start.
- **Google Calendar** is the source of truth for availability. The local
  `bookings` table records who booked which event.
- **Profiles** are Markdown files in `knowledge_base/profiles/`, edited from
  the admin panel.

## Known limitations

See the [roadmap](../ROADMAP.md). The main ones are listed under
"Hardening" there, one step at a time.
