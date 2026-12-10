"""
Appointment emails sent through Gmail SMTP with an app password.

Every email has an HTML body, a plain-text fallback and an `.ics` attachment
so the client can add (or update, or remove) the appointment in any calendar
app: Google Calendar, Apple Calendar, Outlook...
"""

from __future__ import annotations

import datetime as dt
import html
import logging
import smtplib
import uuid
from email.message import EmailMessage
from urllib.parse import quote

from booking_assistant import config
from booking_assistant.calendar_service import TZ, format_date

log = logging.getLogger(__name__)

EMAIL_TYPES = ("booking", "cancellation", "change")

_BRAND_COLOR = "#2f6f8f"
_BACKGROUND = "#f5f8fa"


def _local_times(date: str, time: str) -> tuple[dt.datetime, dt.datetime]:
    start = dt.datetime.strptime(f"{date} {time}", "%Y-%m-%d %H:%M").replace(tzinfo=TZ)
    return start, start + dt.timedelta(minutes=config.SESSION_MINUTES)


def _ics_times(date: str, time: str) -> tuple[str, str]:
    """Start and end in UTC, the most portable iCalendar format."""
    start, end = _local_times(date, time)
    fmt = "%Y%m%dT%H%M%SZ"
    return start.astimezone(dt.timezone.utc).strftime(fmt), end.astimezone(dt.timezone.utc).strftime(fmt)


def _ics_text(value: str) -> str:
    """Escape a value for an iCalendar text field (RFC 5545, section 3.3.11)."""
    value = value.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,")
    return value.replace("\r\n", "\\n").replace("\n", "\\n")


def _ics_param(value: str) -> str:
    """Quote a parameter value such as a CN name."""
    return '"' + value.replace('"', "'") + '"'


def build_ics(
    email_type: str,
    client_name: str,
    client_email: str,
    date: str,
    time: str,
    new_date: str = "",
    new_time: str = "",
    event_uid: str = "",
) -> str:
    """Build an iCalendar invite. Reusing the calendar event id as UID lets
    calendar apps update or cancel the same appointment later."""
    uid = (event_uid or "").strip() or str(uuid.uuid4())
    when_date, when_time = (new_date, new_time) if email_type == "change" else (date, time)
    start, end = _ics_times(when_date, when_time)
    stamp = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ")

    method, status, sequence, description = {
        "booking": ("REQUEST", "CONFIRMED", 0, f"Appointment confirmed for {client_name}"),
        "cancellation": ("CANCEL", "CANCELLED", 1, f"Appointment cancelled for {client_name}"),
        "change": ("REQUEST", "CONFIRMED", 1, f"Appointment moved for {client_name} (was {date} at {time})"),
    }[email_type]

    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//AI Booking Assistant//EN",
        "CALSCALE:GREGORIAN",
        f"METHOD:{method}",
        "BEGIN:VEVENT",
        f"UID:{uid}@ai-booking-assistant",
        f"DTSTAMP:{stamp}",
        f"SEQUENCE:{sequence}",
        f"DTSTART:{start}",
        f"DTEND:{end}",
        f"SUMMARY:{_ics_text(config.BUSINESS_NAME)}",
        f"DESCRIPTION:{_ics_text(description)}",
        f"LOCATION:{_ics_text(config.BUSINESS_ADDRESS)}",
        f"STATUS:{status}",
        f"ORGANIZER;CN={_ics_param(config.BUSINESS_NAME)}:mailto:{config.EMAIL_SENDER}",
        f"ATTENDEE;CN={_ics_param(client_name)};ROLE=REQ-PARTICIPANT;RSVP=TRUE:mailto:{client_email}",
        "END:VEVENT",
        "END:VCALENDAR",
    ]
    return "\r\n".join(lines) + "\r\n"


def google_calendar_link(date: str, time: str, client_name: str) -> str:
    """Link that opens Google Calendar with the appointment pre-filled."""
    start, end = _ics_times(date, time)
    return (
        "https://calendar.google.com/calendar/render?action=TEMPLATE"
        f"&text={quote(f'{config.BUSINESS_NAME} - {client_name}', safe='')}"
        f"&dates={start}/{end}"
        f"&ctz={quote(config.TIMEZONE, safe='')}"
        f"&location={quote(config.BUSINESS_ADDRESS, safe='')}"
    )


def build_email(
    email_type: str,
    client_name: str,
    date: str,
    time: str,
    new_date: str = "",
    new_time: str = "",
) -> tuple[str, str, str]:
    """Return (subject, plain_text, html) for an appointment email."""
    date_text = format_date(date)
    new_date_text = format_date(new_date) if new_date else ""
    name = html.escape(client_name)
    business = html.escape(config.BUSINESS_NAME)
    address = html.escape(config.BUSINESS_ADDRESS)

    def row(label: str, value: str, struck: bool = False) -> str:
        style = "text-decoration:line-through;color:#999" if struck else ""
        return (
            f'<tr><td style="color:#666;padding:4px 12px 4px 0">{label}</td>'
            f'<td style="font-weight:600;padding:4px 0;{style}">{value}</td></tr>'
        )

    calendar_button = ""
    if email_type == "booking":
        subject = f"Appointment confirmed: {date_text} at {time}"
        title, badge, badge_color = "Appointment confirmed", "CONFIRMED", "#2e7d50"
        rows = row("Date", date_text) + row("Time", time) + row("Location", f"{business}<br>{address}")
        text = (
            f"Hello {client_name},\n\nYour appointment is confirmed.\n"
            f"  Date: {date_text}\n  Time: {time}\n  Location: {config.BUSINESS_NAME}, {config.BUSINESS_ADDRESS}\n\n"
            "The attached .ics file adds it to your calendar.\n"
            "To change or cancel it, just reply to this email."
        )
        link = google_calendar_link(date, time, client_name)
    elif email_type == "cancellation":
        subject = f"Appointment cancelled: {date_text} at {time}"
        title, badge, badge_color = "Appointment cancelled", "CANCELLED", "#c0392b"
        rows = row("Date", date_text, struck=True) + row("Time", time, struck=True)
        text = (
            f"Hello {client_name},\n\nYour appointment on {date_text} at {time} has been cancelled.\n"
            "You are welcome to book a new one at any time."
        )
        link = ""
    elif email_type == "change":
        subject = f"Appointment moved: {new_date_text} at {new_time}"
        title, badge, badge_color = "Appointment moved", "RESCHEDULED", "#d9822b"
        rows = (
            row("Previous", f"{date_text}, {time}", struck=True)
            + row("New date", new_date_text)
            + row("New time", new_time)
            + row("Location", f"{business}<br>{address}")
        )
        text = (
            f"Hello {client_name},\n\nYour appointment has been moved.\n"
            f"  Previous: {date_text} at {time}\n  New: {new_date_text} at {new_time}\n"
            f"  Location: {config.BUSINESS_NAME}, {config.BUSINESS_ADDRESS}\n\n"
            "The attached .ics file updates it in your calendar."
        )
        link = google_calendar_link(new_date, new_time, client_name)
    else:
        raise ValueError(f"Unknown email type: {email_type}")

    if link:
        calendar_button = (
            f'<p><a href="{html.escape(link)}" style="display:inline-block;padding:8px 16px;'
            'background:#4285f4;color:#fff;text-decoration:none;border-radius:6px;font-size:13px">'
            "Add to Google Calendar</a></p>"
        )

    body = f"""<!DOCTYPE html>
<html lang="en">
<body style="margin:0;padding:32px 0;background:{_BACKGROUND};font-family:Arial,Helvetica,sans-serif">
  <table width="560" align="center" cellpadding="0" cellspacing="0"
         style="max-width:560px;width:100%;background:#fff;border-radius:12px;overflow:hidden">
    <tr><td style="background:{_BRAND_COLOR};padding:24px 32px;color:#fff">
      <h1 style="margin:0;font-size:22px">{title}</h1>
    </td></tr>
    <tr><td style="padding:28px 32px">
      <p style="margin:0 0 16px;font-size:16px;color:#333">Hello <strong>{name}</strong>,</p>
      <span style="display:inline-block;padding:3px 10px;border-radius:12px;background:{badge_color};
                   color:#fff;font-size:11px;font-weight:700;letter-spacing:1px">{badge}</span>
      <table cellpadding="0" cellspacing="0" style="margin:20px 0;font-size:15px">{rows}</table>
      {calendar_button}
    </td></tr>
    <tr><td style="padding:16px 32px 24px;border-top:1px solid #eee;font-size:13px;color:#888">
      {business} &middot; Reply to this email if you have any questions.
    </td></tr>
  </table>
</body>
</html>"""
    return subject, text, body


def _send(message: EmailMessage) -> bool:
    if not config.EMAIL_SENDER or not config.EMAIL_APP_PASSWORD:
        log.warning("Email is not configured: set EMAIL_SENDER and EMAIL_APP_PASSWORD in .env")
        return False
    try:
        with smtplib.SMTP_SSL("smtp.gmail.com", 465) as server:
            server.login(config.EMAIL_SENDER, config.EMAIL_APP_PASSWORD)
            server.send_message(message)
        return True
    except Exception:
        log.exception("Could not send email to %s", message["To"])
        return False


def send_appointment_email(
    email_type: str,
    client_email: str,
    client_name: str,
    date: str,
    time: str,
    new_date: str = "",
    new_time: str = "",
    event_uid: str = "",
) -> bool:
    """Send a booking, cancellation or change email with an .ics attachment."""
    subject, text, body = build_email(email_type, client_name, date, time, new_date, new_time)
    ics = build_ics(email_type, client_name, client_email, date, time, new_date, new_time, event_uid)

    message = EmailMessage()
    message["Subject"] = subject
    message["From"] = config.EMAIL_SENDER
    message["To"] = client_email
    message.set_content(text)
    message.add_alternative(body, subtype="html")
    method = "CANCEL" if email_type == "cancellation" else "REQUEST"
    message.add_attachment(
        ics.encode("utf-8"),
        maintype="text",
        subtype="calendar",
        filename="appointment.ics",
        params={"method": method},
    )
    return _send(message)
