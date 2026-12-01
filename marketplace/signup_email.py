"""Email ownership challenges for public Buyer registration."""

import hmac
import secrets
import time

import requests
from flask import current_app, session
from sqlalchemy import delete, update
from sqlalchemy.exc import IntegrityError

from marketplace.models import SignupCode, db

LIFETIME = 600
RETRY_DELAY = 60
MAX_ATTEMPTS = 5


def digest(*parts):
    data = "\0".join(("signup-email", *parts)).encode()
    return hmac.digest(current_app.secret_key.encode(), data, "sha256").hex()


def send_code(address, code):
    response = requests.post(
        "https://api.resend.com/emails",
        headers={"Authorization": "Bearer " + current_app.config["RESEND_API_KEY"]},
        json={
            "from": "Souq <login@souq.business>",
            "to": [address],
            "subject": "Your Souq verification code",
            "text": f"Your Souq verification code is {code}. It expires in 10 minutes. "
            "If you did not start signing up, ignore this email.",
        },
        timeout=(3, 5),
        allow_redirects=False,
    )
    if response.status_code != 200:
        raise requests.RequestException("Verification email rejected")


def issue_code(address):
    now = int(time.time())
    key = digest(address)
    nonce = secrets.token_urlsafe(32)
    code = f"{secrets.randbelow(1_000_000):06d}"
    values = {
        "nonce_digest": digest(nonce),
        "code_digest": digest(address, nonce, code),
        "issued_at": now,
        "attempts": 0,
    }
    db.session.execute(delete(SignupCode).where(SignupCode.issued_at <= now - LIFETIME))
    refreshed = db.session.execute(
        update(SignupCode)
        .where(
            SignupCode.email_key == key,
            SignupCode.nonce_digest == digest(session.get("signup_email_nonce") or ""),
            SignupCode.issued_at <= now - RETRY_DELAY,
        )
        .values(**values)
    )
    if not refreshed.rowcount:
        db.session.add(SignupCode(email_key=key, **values))
    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        return "cooldown"
    session["signup_email_nonce"] = nonce
    try:
        send_code(address, code)
    except requests.RequestException:
        current_app.logger.warning("Signup email delivery failed")
        return "unavailable"
    return "sent"


def consume_code(address, code):
    nonce = session.get("signup_email_nonce")
    if not nonce:
        return False
    # These predicates are rechecked by the database after concurrent writes.
    eligible = (
        SignupCode.email_key == digest(address),
        SignupCode.nonce_digest == digest(nonce),
        SignupCode.issued_at > int(time.time()) - LIFETIME,
        SignupCode.attempts < MAX_ATTEMPTS,
    )
    used = db.session.execute(
        delete(SignupCode).where(*eligible, SignupCode.code_digest == digest(address, nonce, code))
    )
    if used.rowcount:
        return True
    db.session.execute(update(SignupCode).where(*eligible).values(attempts=SignupCode.attempts + 1))
    db.session.commit()
    return False
