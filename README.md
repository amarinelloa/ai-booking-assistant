# AI Booking Assistant

[![CI](https://github.com/amarinelloa/ai-booking-assistant/actions/workflows/ci.yml/badge.svg)](https://github.com/amarinelloa/ai-booking-assistant/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/python-3.10%2B-blue)
![Gemini](https://img.shields.io/badge/LLM-Google%20Gemini-4285F4)
[![License: MIT](https://img.shields.io/badge/license-MIT-green)](LICENSE)

A chatbot that books, moves and cancels appointments in **Google Calendar**,
answers questions from a **knowledge base**, and lets clients log in to a
**private area**. It is built with **Google Gemini** function calling and **Flask**.

The demo runs a fictional consulting business, but the business name, opening
hours, services and prices are all configuration. You can adapt it to any
appointment-based business.

> **Status:** learning project and working demo, not production software.
> All business details and the demo client are fictional.

---

## Features

| Feature | What it does |
|---|---|
| 💬 **Conversational booking** | "Do you have anything next Wednesday afternoon?" The agent checks the real calendar, offers free times as buttons and books the one you pick. |
| 🔁 **Reschedule and cancel** | Clients can manage existing appointments, always with an explicit confirmation step. |
| 📚 **Knowledge base** | Services, prices, FAQ and policies live in plain Markdown files. The agent searches them before answering, so it doesn't make up prices. |
| 🔐 **Private area** | Clients log in with a user number and password (PBKDF2-hashed, locked after 5 wrong tries) to see their bookings and their private notes. Private data stays hidden until they log in. |
| ✉️ **Confirmation emails** | HTML emails with an `.ics` invite that adds, updates or removes the appointment in any calendar app. |
| 🙋 **Human handover** | When the bot can't help, it can create a follow-up task for the team in Google Tasks, with a summary of the conversation. |
| 🛠️ **Admin panel** | Create clients, set passwords, edit client notes and manage rate limits at `/admin`. A command-line version is included too. |
| 🗓️ **Calendar page** | A visual availability page for people who prefer clicking to chatting. |
| 🛡️ **Guard rails** | Per-client rate limiting, HTML-escaped output, path-traversal protection, and a weekday-correction pass on the model's replies. |

## How it works

```mermaid
flowchart LR
    U[Visitor] -->|chat message| W[Flask app<br/>web.py]
    W --> A[Gemini agent<br/>agent.py]
    A <-->|function calls| T{{Tools}}
    T --> C[Google Calendar<br/>calendar_service.py]
    T --> K[Knowledge base<br/>Markdown files]
    T --> D[(SQLite<br/>client_store.py)]
    T --> E[Gmail SMTP<br/>email_service.py]
    T --> G[Google Tasks<br/>tasks_service.py]
```

The model never touches the calendar or the database directly. It can only
call **14 small Python functions** (tools), and each tool checks its own inputs
and permissions. For example, `cancel_appointment` refuses to run until the
client has logged in. See [docs/architecture.md](docs/architecture.md) for
the details, and [docs/examples/conversations.md](docs/examples/conversations.md)
for example chats.

## Quick start

Requirements: Python 3.10+ and a [Gemini API key](https://aistudio.google.com/apikey).

```bash
git clone https://github.com/amarinelloa/ai-booking-assistant.git
cd ai-booking-assistant
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env               # then add your GOOGLE_API_KEY
python scripts/seed_demo_data.py   # optional: demo client U000001 / demo1234
python app.py                      # open http://localhost:5000
```

> **macOS:** AirPlay Receiver uses port 5000. If the page doesn't load, run
> `PORT=5001 python app.py` and open http://localhost:5001.

Without Google Calendar credentials, the chat and knowledge-base answers
still work, and the assistant tells you the calendar is unreachable when you
try to book. To connect a real calendar (and optionally email and Google
Tasks), follow [docs/google-setup.md](docs/google-setup.md).

### Other ways to run it

```bash
python -m booking_assistant.agent           # chat in the terminal
python -m booking_assistant.admin_cli list  # manage clients from the terminal
gunicorn app:app                            # production-style server
```

## Configuration

Everything is set in `.env`. See [.env.example](.env.example) for the full,
commented list.

| Variable | Required | What it does |
|---|---|---|
| `GOOGLE_API_KEY` | yes | Gemini API key |
| `GEMINI_MODEL` | | Model name (default `gemini-2.5-flash`) |
| `CALENDAR_ID`, `GOOGLE_SERVICE_ACCOUNT_FILE` | for bookings | Calendar to book into, and the service-account key that can edit it |
| `BUSINESS_NAME`, `BUSINESS_ADDRESS`, `TIMEZONE` | | Shown on the site, in emails and in the prompt |
| `OPENING_HOUR`, `CLOSING_HOUR`, `SLOT_MINUTES`, `SESSION_MINUTES` | | Opening hours and appointment length |
| `EMAIL_SENDER`, `EMAIL_APP_PASSWORD` | for emails | Gmail address and [app password](https://support.google.com/accounts/answer/185833) |
| `FLASK_SECRET_KEY` | in production | Signs the session cookie |
| `ADMIN_PASSWORD` | for `/admin` | The admin panel is disabled while this is empty |
| `MAX_QUESTIONS`, `QUESTION_WINDOW_SECONDS` | | Chat rate limit per client |
| `LOGIN_MAX_ATTEMPTS`, `LOGIN_LOCK_MINUTES` | | Password lockout for chat and admin login (5 tries, 15 min) |
| `BEHIND_PROXY` | when hosted | `1` behind one reverse proxy, so the admin lockout sees real IPs |
| `CHAT_HISTORY_MESSAGES`, `CHAT_RETENTION_HOURS` | | Past messages sent to the model (30), and how long they are kept (24 h) |

To adapt the bot to your own business, edit the Markdown files in
[`knowledge_base/`](knowledge_base) and the prompt in
[`booking_assistant/instructions.py`](booking_assistant/instructions.py).

## Project structure

```
app.py                          Entry point (python app.py / gunicorn app:app)
booking_assistant/
├── agent.py                    Gemini chat session and the tools it can call
├── instructions.py             System prompt
├── web.py                      Flask routes: pages + JSON API
├── admin.py                    Admin panel (/admin)
├── admin_cli.py                Admin command-line tool
├── csrf.py                     CSRF tokens for the admin forms
├── bookings.py                 Book / cancel / reschedule workflows
├── calendar_service.py         Google Calendar + opening hours + date helpers
├── client_store.py             SQLite: clients, bookings, sessions, rate limit
├── email_service.py            HTML emails with .ics invites
├── knowledge_base.py           Keyword search + private notes reader
├── tasks_service.py            Google Tasks follow-ups
├── config.py                   Settings from .env
└── templates/                  Chat page, calendar page, admin pages
knowledge_base/                 Markdown documents the agent can search
└── profiles/                   Private client notes (git-ignored, except the demo)
scripts/                        Demo data, Google Tasks auth, model list, dependency locking
requirements*.in                Direct dependencies (edit these)
requirements*.txt               Pinned lock files, generated from the .in files
tests/                          Pytest suite (no network or API key needed)
evals/                          Evaluation set: scripted conversations against real Gemini
docs/                           Architecture, Google setup, example conversations
```

## Development

```bash
pip install -r requirements-dev.txt
pytest           # 85 tests, run offline with a fake calendar and a temporary database
ruff check .     # lint
ruff format .    # format
```

GitHub Actions runs the linter and the tests on Python 3.10–3.13 for every
push and pull request.

### Evaluation set

The tests check the code; the **evaluation set** checks the model. It runs 17
short conversations against the real Gemini model and checks which tools it
calls and what it answers: that "next Wednesday" becomes the right date, that
it never cancels without a yes, that a prompt-injection attempt leaks nothing,
and so on. The calendar, email and Google Tasks are replaced by fakes, so
nothing real is booked or sent.

```bash
python -m evals.run_evals --list          # see the cases
python -m evals.run_evals                 # run them all (needs GOOGLE_API_KEY)
python -m evals.run_evals --repeat 3      # models vary, so run each case 3 times
python -m evals.run_evals --only cancel   # just the cases about cancelling
```

Run it after every prompt or tool change. It can also run on GitHub: add a
`GOOGLE_API_KEY` repository secret, then **Actions → Evals → Run workflow**.
Cases live in [`evals/cases.py`](evals/cases.py).

## Roadmap

See [ROADMAP.md](ROADMAP.md). Highlights: persistent chat history,
Docker, a public deploy, and semantic (embedding) search for the knowledge
base.

## What I learned

I built this project to learn how AI agents work with real tools:

- **Tool design is prompt design.** Gemini reads each tool's name, type hints
  and docstring, so clear signatures matter as much as the system prompt.
- **Don't trust the model with rules you can enforce in code.** Login
  checks, availability checks and input validation live inside the tools, not
  only in the prompt.
- **Language models are bad at calendars.** Giving the model a lookup table of
  dates and weekdays, and correcting weekdays in its replies, removed a whole
  class of mistakes.
- Google OAuth versus service accounts, and keeping credentials out of git.
- Splitting a growing script into modules with one job each, and testing them
  without calling external APIs.

## Contributing

Issues and pull requests are welcome. Please read [CONTRIBUTING.md](CONTRIBUTING.md).
To report a security problem, see [SECURITY.md](SECURITY.md).

## License

[MIT](LICENSE) © 2026 Alexandre Marinel-lo Amat
