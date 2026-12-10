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
    F->>G: chat.send_message(...)
    G->>T: check_availability("2026-05-13")
    T->>C: list events for that day
    C-->>T: busy events
    T-->>G: ["09:00", "10:00", "14:00"]
    G-->>F: "Free times: [btn:09:00] [btn:10:00] [btn:14:00]"
    F->>F: fix_weekdays(reply)
    F-->>B: {"reply": "..."}
    B->>B: render [btn:HH:MM] as buttons
```

The **Google Gen AI SDK** runs the tool loop for us ("automatic function
calling"): when Gemini asks for a tool, the SDK calls the Python function and
sends the result back, up to 10 times per message.

## Modules

| Module | Responsibility | Talks to |
|---|---|---|
| `web.py` | HTTP routes, browser sessions, rate limit | agent, bookings, calendar_service |
| `agent.py` | Builds the Gemini chat and the tools | everything below |
| `instructions.py` | The system prompt | config |
| `bookings.py` | Book / cancel / reschedule (calendar + database together) | calendar_service, client_store |
| `calendar_service.py` | Opening hours, free slots, Google Calendar API, date helpers | Google Calendar |
| `client_store.py` | All SQL | SQLite |
| `knowledge_base.py` | Document search and private profile reader | the file system |
| `email_service.py` | Email bodies, `.ics` invites, SMTP | Gmail |
| `tasks_service.py` | Staff follow-up tasks | Google Tasks |
| `admin.py`, `admin_cli.py` | Administration | client_store |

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

- **SQLite** (`clients.db`): clients, bookings, sessions and the rate-limit log.
  It is created automatically on first start.
- **Google Calendar** is the source of truth for availability. The local
  `bookings` table records who booked which event.
- **Profiles** are Markdown files in `knowledge_base/profiles/`, edited from
  the admin panel.

## Known limitations

See the [roadmap](../ROADMAP.md). The main ones: chat sessions are held in
memory (one process, lost on restart), and the admin forms have no CSRF
tokens yet.
