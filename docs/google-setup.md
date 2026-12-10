# Connecting Google services

Only the Gemini key is required to start the app. Add the others when you
want real bookings, emails or staff tasks.

## 1. Gemini API key (required)

1. Go to [Google AI Studio](https://aistudio.google.com/apikey) and create a key.
2. Put it in `.env`: `GOOGLE_API_KEY=...`
3. Optional: run `python scripts/list_gemini_models.py` to see which models you can use.

## 2. Google Calendar (for availability and bookings)

The app uses a **service account**: a robot Google account that can edit one
calendar you share with it.

1. In the [Google Cloud Console](https://console.cloud.google.com/), create a
   project (or pick one) and enable the **Google Calendar API**.
2. Go to **IAM & Admin → Service accounts → Create service account**. No roles are needed.
3. Open the new account → **Keys → Add key → JSON**. Save the file in the
   project folder as `service-account.json` (it is git-ignored).
4. In [Google Calendar](https://calendar.google.com/), create a calendar for
   appointments. Under **Settings and sharing → Share with specific people**,
   add the service account's email (`...@...iam.gserviceaccount.com`) with
   **Make changes to events**.
5. Copy the **Calendar ID** (under *Integrate calendar*) into `.env`:

```env
CALENDAR_ID=abc123@group.calendar.google.com
GOOGLE_SERVICE_ACCOUNT_FILE=service-account.json
TIMEZONE=Europe/Madrid
```

Any event in that calendar (including ones you add by hand) blocks the
matching slots.

The key file is read once and kept in memory. If you replace it, restart the app.

## 3. Email confirmations (optional)

Emails are sent through Gmail with an **app password** (your normal password
will not work).

1. Turn on 2-Step Verification for the Google account.
2. Create an [app password](https://support.google.com/accounts/answer/185833).
3. Add to `.env`:

```env
EMAIL_SENDER=you@gmail.com
EMAIL_APP_PASSWORD=your-app-password
```

## 4. Google Tasks for staff follow-ups (optional)

Google Tasks belongs to a personal account, so it uses OAuth instead of a
service account.

1. In the Cloud Console, enable the **Google Tasks API**.
2. Configure the **OAuth consent screen** (External, add yourself as a test user).
3. Create **Credentials → OAuth client ID → Desktop app**, download the JSON and
   save it as `credentials_tasks.json`.
4. Run once, and sign in in the browser window that opens:

```bash
python scripts/authorize_google_tasks.py
```

This saves `token_tasks.json`, which the web app uses from then on. Both files
are git-ignored.
