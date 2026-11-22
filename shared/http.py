"""Consistent JSON responses without leaking internal exceptions."""

import uuid

from flask import g, jsonify, request
from werkzeug.exceptions import RequestEntityTooLarge


def valid_unicode_text(value):
    """Reject text that cannot safely reach PostgreSQL or UTF-8 consumers."""
    if not isinstance(value, str) or "\x00" in value:
        return False
    try:
        value.encode("utf-8")
    except UnicodeEncodeError:
        return False
    return True


def empty_json_body():
    """Read through Flask's bounded stream, also when Content-Length is absent."""
    raw = request.get_data(cache=True)
    limit = request.max_content_length
    # An unknown-length stream stops at the limit; do not parse truncated JSON
    # as a 400, or read past the cap to discover whether more bytes are coming.
    if raw and not request.content_length and limit is not None and len(raw) >= limit:
        raise RequestEntityTooLarge()
    return not raw or request.get_json() == {}


def error(code, message, status, details=None):
    body = {"code": code, "message": message, "request_id": getattr(g, "request_id", None)}
    if details is not None:
        body["details"] = details
    return jsonify(error=body), status


def install_http(app):
    @app.before_request
    def request_id():
        # Generate locally: arbitrary client input must not enter audit fields.
        g.request_id = str(uuid.uuid4())

    @app.after_request
    def security_headers(response):
        response.headers["X-Request-ID"] = g.request_id
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "same-origin"
        response.headers["Cache-Control"] = "no-store"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; style-src 'self'; frame-ancestors 'none'; form-action 'self'"
        )
        return response

    for status, code, message in [
        (400, "bad_request", "The request could not be processed."),
        (404, "not_found", "Resource not found."),
        (405, "method_not_allowed", "Method not allowed."),
        (413, "request_too_large", "Request exceeds the size limit."),
        (415, "unsupported_media_type", "Send application/json."),
        (429, "rate_limited", "Too many requests. Try again later."),
        (500, "internal_error", "An internal error occurred."),
    ]:
        app.register_error_handler(status, lambda exc, s=status, c=code, m=message: error(c, m, s))
