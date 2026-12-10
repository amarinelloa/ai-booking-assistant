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

## 🔜 Next

- [ ] **Persistent chat history:** chats are kept in memory today, so they are
      lost on restart and don't work with several server processes. Store the
      history in SQLite and rebuild the Gemini session from it.
- [ ] **Docker:** a `Dockerfile` and `docker compose up` for a one-command start.
- [ ] **Live demo:** deploy to a free tier (Cloud Run or Render) with a demo calendar.
- [ ] **Screenshots and a GIF** of the chat in the README.
- [ ] **CSRF protection** for the admin forms (Flask-WTF).

## 🧭 Later

- [ ] **Semantic search:** replace keyword search with Gemini embeddings so
      "how long does the first visit take?" finds "Duration: 60 minutes".
- [ ] **Several staff members / rooms:** book against more than one calendar.
- [ ] **Reminders:** email or SMS reminder 24 hours before an appointment.
- [ ] **Streaming replies:** show the answer word by word as Gemini writes it.
- [ ] **Evaluation set:** scripted conversations that check the agent still
      calls the right tools after prompt changes.
- [ ] **Multi-language:** optional replies in the visitor's language.

## 💡 Ideas

- A WhatsApp or Telegram channel using the same agent and tools
- Analytics in the admin panel: bookings per week, common questions
- Self-service password reset by email
