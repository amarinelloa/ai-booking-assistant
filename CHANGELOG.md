# Changelog

All notable changes to this project are documented here. The format is based
on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## [Unreleased]

### Changed
- The demo is now a neutral consulting business instead of a hearing-care clinic.
- `CLINIC_NAME` / `CLINIC_ADDRESS` are renamed to `BUSINESS_NAME` / `BUSINESS_ADDRESS`.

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
