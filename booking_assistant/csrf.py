"""
CSRF protection for the admin forms.

Without it, any website the admin visits while logged in could contain a hidden
form that posts to /admin/... and, say, changes a client's password: the
browser would send the admin's session cookie along with it.

The fix: each session gets a random token, every admin form sends it back in a
hidden field, and any POST without the right token is refused. Another site
can't read the token, so it can't forge the form.

The public JSON APIs (/api/book, /api/chat) don't need a token: they only read
`application/json` bodies, which a cross-site HTML form can't send.
"""

from __future__ import annotations

import hmac
import secrets

from flask import Blueprint, abort, request, session

FIELD = "csrf_token"


def get_token() -> str:
    """This session's token, created on first use. Templates call it as csrf_token()."""
    token = session.get(FIELD)
    if not token:
        token = session[FIELD] = secrets.token_urlsafe(32)
    return token


def _check() -> None:
    if request.method != "POST":
        return
    sent = request.form.get(FIELD, "")
    expected = session.get(FIELD, "")
    if not (sent and expected and hmac.compare_digest(sent.encode(), expected.encode())):
        abort(400, description="The form expired. Go back, reload the page and try again.")


def protect(blueprint: Blueprint) -> None:
    """Require a valid token on every POST to this blueprint."""
    blueprint.before_request(_check)
