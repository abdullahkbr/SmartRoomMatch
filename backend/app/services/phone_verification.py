"""Phone-number verification by a one-time code sent in a text message.

The steps, for one customer:

1. ``request_code``: a 6-digit code is made, only its salted hash is stored, and
   the code is texted to the phone. Asking again to the same phone is limited
   (a cooldown, and a few per hour); a new code replaces the old one.
2. ``check_code``: the customer types the code. It must be right, unexpired and
   tried at most OTP_MAX_ATTEMPTS times. On success a random single-use TOKEN is
   made (only its hash is stored) and handed to the browser.
3. ``consume_token``: placing the order presents the token. It must belong to
   the very phone on the order, be unexpired and unused. Using it marks it used
   in the same transaction that creates the order, so one verification can back
   one order only, and a refused order (for example out of stock) leaves it unused.

Every failure a customer could use to probe the system gets one wording, so
the replies never say which of "wrong code", "expired", "no such code" it was.
"""

from __future__ import annotations

import hashlib
import hmac
import re
import secrets
from datetime import datetime, timedelta, timezone

from sqlalchemy import text, update
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db.models import PhoneVerification
from app.services import sms

CODE_LENGTH = 6
_CODE = re.compile(rf"^\d{{{CODE_LENGTH}}}$")

BAD_CODE = "That code is not right or has expired. Check it, or ask for a new one."
TOO_MANY_TRIES = "Too many wrong codes. Ask for a new code."
BAD_TOKEN = "Phone verification is missing, expired or does not match this phone number. Please verify your phone again."
SMS_DOWN = "We cannot send text messages right now. Please try again later."


class VerificationError(Exception):
    """A refusal with the HTTP status and the words to show the customer."""

    def __init__(self, status: int, detail: str, retry_after: int | None = None) -> None:
        super().__init__(detail)
        self.status = status
        self.detail = detail
        self.retry_after = retry_after


# ── Small pure helpers ────────────────────────────────────────────────────

def normalize_phone(raw: str) -> str:
    """The phone as digits only (the form orders store); ValueError if it cannot be a phone."""
    digits = re.sub(r"\D", "", raw or "")
    if not 10 <= len(digits) <= 15:
        raise ValueError("Enter a phone number with 10 to 15 digits.")
    return digits


def new_code() -> str:
    return f"{secrets.randbelow(10 ** CODE_LENGTH):0{CODE_LENGTH}d}"


def new_salt() -> str:
    return secrets.token_hex(16)


def hash_code(salt: str, phone: str, code: str) -> str:
    """The code is bound to its phone, so a hash cannot be replayed for another number."""
    return hashlib.sha256(f"{salt}:{phone}:{code}".encode()).hexdigest()


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _seconds_left(until: datetime, now: datetime) -> int:
    return max(1, int((until - now).total_seconds() + 0.999))


def sms_text(code: str, ttl_s: int) -> str:
    return f"RoomFit: your verification code is {code}. It expires in {max(1, ttl_s // 60)} minutes. Do not share it with anyone."


# ── 1. Send a code ────────────────────────────────────────────────────────

def request_code(db: Session, phone: str, *, now: datetime | None = None, sender=None) -> dict:
    """Make and text a new code to ``phone`` (digits). Raises VerificationError."""
    s = get_settings()
    sender = sender or sms.get_sender()
    if not getattr(sender, "available", False):
        raise VerificationError(503, SMS_DOWN)
    now = now or _utcnow()

    # One request per phone at a time, so two at once cannot both pass the
    # cooldown below. Released when this transaction ends.
    db.execute(text("SELECT pg_advisory_xact_lock(hashtext(:p))"), {"p": "otp:" + phone})

    latest = (db.query(PhoneVerification).filter(PhoneVerification.phone == phone)
              .order_by(PhoneVerification.created_at.desc()).first())
    if latest is not None:
        wait_until = latest.created_at + timedelta(seconds=s.OTP_RESEND_COOLDOWN_S)
        if now < wait_until:
            wait = _seconds_left(wait_until, now)
            raise VerificationError(429, f"Please wait {wait} seconds before asking for another code.", retry_after=wait)
    sent_last_hour = (db.query(PhoneVerification)
                      .filter(PhoneVerification.phone == phone,
                              PhoneVerification.created_at > now - timedelta(hours=1)).count())
    if sent_last_hour >= s.OTP_MAX_SENDS_PER_HOUR:
        raise VerificationError(429, "Too many codes were requested for this number. Try again in an hour.",
                                retry_after=3600)

    # Older codes that were never used stop working: attempts cannot add up across codes.
    db.execute(update(PhoneVerification)
               .where(PhoneVerification.phone == phone, PhoneVerification.verified_at.is_(None),
                      PhoneVerification.expires_at > now)
               .values(expires_at=now))

    code, salt = new_code(), new_salt()
    row = PhoneVerification(phone=phone, salt=salt, code_hash=hash_code(salt, phone, code),
                            created_at=now, expires_at=now + timedelta(seconds=s.OTP_TTL_S))
    db.add(row)
    db.commit()                                   # saved before sending, so a fast reply finds it

    try:
        sender.send(sms.to_e164(phone), sms_text(code, s.OTP_TTL_S))
    except Exception as exc:                      # noqa: BLE001 - any send failure is the same to the customer
        # A code nobody received must not use up the customer's cooldown or hourly allowance.
        db.delete(row)
        db.commit()
        raise VerificationError(503, SMS_DOWN) from exc
    return {"expires_in": s.OTP_TTL_S, "resend_in": s.OTP_RESEND_COOLDOWN_S}


# ── 2. Check the code ─────────────────────────────────────────────────────

def check_code(db: Session, phone: str, code: str, *, now: datetime | None = None) -> dict:
    """Check ``code`` for ``phone``; on success return {"token", "expires_in"}. Raises VerificationError."""
    s = get_settings()
    now = now or _utcnow()
    code = (code or "").strip()
    if not _CODE.match(code):
        raise VerificationError(400, BAD_CODE)

    row = (db.query(PhoneVerification)
           .filter(PhoneVerification.phone == phone, PhoneVerification.verified_at.is_(None),
                   PhoneVerification.expires_at > now)
           .order_by(PhoneVerification.created_at.desc())
           .with_for_update().first())
    if row is None:
        db.rollback()
        raise VerificationError(400, BAD_CODE)
    if row.attempts >= s.OTP_MAX_ATTEMPTS:
        db.rollback()
        raise VerificationError(400, TOO_MANY_TRIES)

    if not hmac.compare_digest(row.code_hash, hash_code(row.salt, phone, code)):
        row.attempts += 1
        db.commit()                               # the wrong try is counted even though we refuse
        if row.attempts >= s.OTP_MAX_ATTEMPTS:
            raise VerificationError(400, TOO_MANY_TRIES)
        raise VerificationError(400, BAD_CODE)

    token = secrets.token_urlsafe(32)
    row.verified_at = now
    row.token_hash = hash_token(token)
    row.token_expires_at = now + timedelta(seconds=s.OTP_TOKEN_TTL_S)
    db.commit()
    return {"token": token, "expires_in": s.OTP_TOKEN_TTL_S}


# ── 3. Use the verification for an order ──────────────────────────────────

def consume_token(db: Session, token: str, phone: str, *, now: datetime | None = None) -> PhoneVerification:
    """Claim a verification for an order on ``phone``; the caller commits it with the order.

    The row is locked until then, so two orders presenting the same token cannot
    both succeed: the second waits, then finds it used. Raises VerificationError.
    """
    now = now or _utcnow()
    if not token or len(token) > 200:
        raise VerificationError(400, BAD_TOKEN)
    row = (db.query(PhoneVerification)
           .filter(PhoneVerification.token_hash == hash_token(token))
           .with_for_update().first())
    if (row is None
            or not hmac.compare_digest(row.phone, phone)
            or row.verified_at is None
            or row.consumed_at is not None
            or row.token_expires_at is None or row.token_expires_at <= now):
        raise VerificationError(400, BAD_TOKEN)
    row.consumed_at = now
    return row
