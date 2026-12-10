# Roadmap

Ideas and planned work, roughly in priority order. Suggestions are welcome:
open an issue with the **Feature request** template.

## ✅ Done (v1.0)

- Conversational booking, rescheduling and cancelling with Gemini function calling
- Google Calendar availability with configurable opening hours and timezone
- Markdown knowledge base with keyword search
- Private area with hashed passwords and per-client profiles
- Confirmation emails with `.ics` calendar invites
- Staff follow-up tasks in Google Tasks
- Admin panel and admin command-line tool
- Rate limiting per client
- Offline test suite and CI (lint + tests on Python 3.10–3.13)

## 🔧 Hardening (in progress, one step at a time)

Found in a full code review. Each step ships with offline tests.

1. [x] **Persistent chat history:** chats live in a Python dictionary today, so
       they are never freed, are lost on restart, and break with several server
       processes. Store the history in SQLite and rebuild the Gemini session for
       each message, with a fresh system prompt (today's date, logged-in state).
2. [x] **Password lockout:** lock a user number for 15 minutes after 5 wrong
       passwords in the chat, and limit admin login attempts.
3. [x] **No double bookings:** hold a lock around "check the slot, then create
       the event", so two people can't take the same time at once.
4. [x] **Contact details enforced in code:** `book_appointment` refuses to book
       until the client has a phone number or email, instead of trusting the prompt.
5. [x] **Reuse the Google Calendar connection** instead of building a new one on
       every call.
6. [ ] **CSRF protection** for the admin forms.
7. [ ] **Evaluation set:** scripted conversations run against the real Gemini
       model, checking it still calls the right tools after prompt changes.
8. [ ] **Pinned dependencies:** a lock file so every install gets the same versions.

## 🔜 Next

- [ ] **Docker:** a `Dockerfile` and `docker compose up` for a one-command start.
- [ ] **Live demo:** deploy to a free tier (Cloud Run or Render) with a demo calendar.
- [ ] **Screenshots and a GIF** of the chat in the README.

## 🧭 Later

- [ ] **Semantic search:** replace keyword search with Gemini embeddings so
      "how long does the first visit take?" finds "Duration: 60 minutes".
- [ ] **Several staff members / rooms:** book against more than one calendar.
- [ ] **Reminders:** email or SMS reminder 24 hours before an appointment.
- [ ] **Streaming replies:** show the answer word by word as Gemini writes it.
- [ ] **Multi-language:** optional replies in the visitor's language.

## 💡 Ideas

- A WhatsApp or Telegram channel using the same agent and tools
- Analytics in the admin panel: bookings per week, common questions
- Self-service password reset by email
