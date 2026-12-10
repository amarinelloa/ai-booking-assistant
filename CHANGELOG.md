# Changelog

All notable changes to this project are documented here. The format is based
on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## [Unreleased]

### Changed
- Chat history is stored in SQLite instead of server memory: conversations survive
  restarts, work with several server processes, and old ones are deleted. The
  system prompt is rebuilt for every message, so the date and login state are always current.
- Logging out deletes the conversation from the server.
- Password lockout: after 5 wrong passwords in 15 minutes, chat login is locked for
  that user number and admin login for that IP address. New `BEHIND_PROXY` setting.
- Admin login starts a fresh session.
- No double bookings: a slot is locked in the database while it is checked and booked,
  so two people booking the same time at once can't both get it. The web calendar and
  the chat now share this one booking path.
- Every booking needs a phone number or email, enforced in code, not only asked for in
  the prompt. The calendar page has a new "Phone or email" field. Phone numbers are validated.
- The Google Calendar connection is reused: credentials (and their access token) are loaded
  once instead of on every request, and each thread keeps its own API client.
- CSRF protection: every admin form carries a token, and admin POSTs without it are refused.
  The session cookie is `SameSite=Lax`. A disabled admin panel answers 404 to every request.
- "Today" is computed in the business timezone, not the server's.
- The demo is now a neutral consulting business instead of a hearing-care clinic.
- `CLINIC_NAME` / `CLINIC_ADDRESS` are renamed to `BUSINESS_NAME` / `BUSINESS_ADDRESS`.
- Calendar invites use UTC times and escape text fields, so all calendar apps read them correctly.
- The calendar page hides times that have already passed and says when the business is closed.

### Fixed
- Times earlier today could still be booked.
- A logged-in client who booked for someone else had their own name overwritten.
- An invalid date made the assistant report that the calendar was unreachable.
- The admin login crashed on passwords with accented characters.
- The APIs returned server errors for JSON fields of the wrong type.

### Added
- Code of conduct, and a link to private security reporting in the issue chooser.
- Evaluation set (`evals/`): 17 scripted conversations run against the real Gemini model,
  checking the tools it calls and its replies. Run with `python -m evals.run_evals`, or by
  hand on GitHub Actions. The harness itself is tested offline.

## [1.0.0] - 2026-12-10

First public release.

### Added
- Gemini agent with 14 tools for booking, rescheduling, cancelling, knowledge-base
  search, private-area login, private client notes, emails and staff follow-ups.
- Flask web app with a chat widget, a calendar page and a JSON API.
- Admin panel (`/admin`) and admin command-line tool.
- Demo data script, example conversations and Google setup guide.
- Offline pytest suite and GitHub Actions CI.

### Changed (compared with the private prototype)
- All code, prompts, documents and UI are in English.
- Moved to the current `google-genai` SDK (the old `google-generativeai` package is deprecated).
- Restructured into the `booking_assistant` package.
- Timezone handling uses `zoneinfo`, so daylight-saving changes are handled correctly.
- Rescheduling and booking from the chat now check that the new time is still free.
