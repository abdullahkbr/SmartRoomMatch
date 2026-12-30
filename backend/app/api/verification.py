"""Phone verification routes: ask for a code, check it (used by checkout)."""

from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, field_validator
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db.session import get_db
from app.security.rate_limit import RateLimiter, client_key, limiter_store
from app.services import phone_verification as pv
from app.services.sms import sms_available

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/verification", tags=["verification"])

#: Codes one client address may ask for, and wrong codes it may type. On top of
#: the per-phone limits in the service, so one address cannot work through many numbers.
SEND_MAX_PER_HOUR = 10
VERIFY_MAX_FAILURES = 10
VERIFY_WINDOW_S = 15 * 60

_send_limiter = RateLimiter(SEND_MAX_PER_HOUR, 3600, limiter_store("otp_send"))
_verify_limiter = RateLimiter(VERIFY_MAX_FAILURES, VERIFY_WINDOW_S, limiter_store("otp_verify"))


class PhoneIn(BaseModel):
    phone: str

    @field_validator("phone")
    @classmethod
    def _digits(cls, v: str) -> str:
        return pv.normalize_phone(v)


class CodeIn(PhoneIn):
    code: str


class StatusOut(BaseModel):
    #: Orders need a verified phone.
    required: bool
    #: A text can actually be sent right now.
    available: bool
    code_length: int = pv.CODE_LENGTH


class SentOut(BaseModel):
    sent: bool = True
    expires_in: int
    resend_in: int


class VerifiedOut(BaseModel):
    verified: bool = True
    token: str
    expires_in: int


def _refuse(err: pv.VerificationError) -> HTTPException:
    headers = {"Retry-After": str(err.retry_after)} if err.retry_after else None
    return HTTPException(status_code=err.status, detail=err.detail, headers=headers)


@router.get("/status", response_model=StatusOut, summary="Whether checkout asks for a verified phone")
def status():
    return StatusOut(required=get_settings().PHONE_OTP_REQUIRED, available=sms_available())


@router.post("/phone/send", response_model=SentOut, summary="Text a verification code to a phone")
def send_code(payload: PhoneIn, request: Request, db: Session = Depends(get_db)):
    if not _send_limiter.allow(client_key(request)):
        raise HTTPException(status_code=429, detail="Too many codes requested. Try again later.",
                            headers={"Retry-After": "3600"})
    try:
        return SentOut(**pv.request_code(db, payload.phone))
    except pv.VerificationError as err:
        raise _refuse(err) from None


@router.post("/phone/verify", response_model=VerifiedOut, summary="Check the code that was texted")
def verify_code(payload: CodeIn, request: Request, db: Session = Depends(get_db)):
    client = client_key(request)
    if _verify_limiter.blocked(client):
        raise HTTPException(status_code=429, detail="Too many wrong codes. Try again in 15 minutes.",
                            headers={"Retry-After": str(VERIFY_WINDOW_S)})
    try:
        result = pv.check_code(db, payload.phone, payload.code)
    except pv.VerificationError as err:
        _verify_limiter.record(client)
        raise _refuse(err) from None
    _verify_limiter.clear(client)
    return VerifiedOut(**result)
