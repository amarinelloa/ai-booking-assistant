# Security policy

This is a learning project and is not meant to handle real personal data as is.
If you build on it for real clients, review it carefully first, especially
session handling, hosting over HTTPS and where client notes are stored.

## Reporting a vulnerability

Please **don't open a public issue** for security problems. Use GitHub's
[private vulnerability reporting](https://github.com/amarinelloa/ai-booking-assistant/security/advisories/new)
instead. I'll reply as soon as I can.

## What the project already does

- Passwords are hashed with PBKDF2-SHA256 (200,000 iterations, random salt).
- The admin panel is disabled unless `ADMIN_PASSWORD` is set.
- After 5 wrong passwords in 15 minutes, chat login is locked for that user number and
  admin login for that IP address (`LOGIN_MAX_ATTEMPTS`, `LOGIN_LOCK_MINUTES`). Behind a
  reverse proxy, set `BEHIND_PROXY=1` so the real visitor IP is used.
- Every admin form carries a CSRF token, and admin POSTs without the right token are refused.
  The session cookie is `HttpOnly` and `SameSite=Lax`. The public APIs accept only JSON bodies,
  which a cross-site form can't send.
- Private tools (bookings, profile) refuse to run until the client logs in.
- Profile files are read only from `knowledge_base/profiles/`, and path traversal is blocked.
- Bot replies are HTML-escaped in the browser before formatting.
- Secrets, databases and real client profiles are git-ignored.
