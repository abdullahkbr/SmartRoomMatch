"""Sending a text message: the one place that knows which SMS provider is used.

No real SMS provider is configured in this project, so none is implemented
here. The "provider" setting is one of:

* "none" (default): nothing can be sent. ``get_sender()`` returns an
  ``UnavailableSender`` and the verification endpoints report that texting is
  not available. Nothing pretends a message went out.
* "console": DEVELOPMENT ONLY. The message is written to the server log
  instead of being sent, so the flow can be tried without a provider. It
  refuses to run unless DEBUG is on, because a code in a log file proves nothing.

A real provider is added by writing one class with a ``send`` method (see
``SmsSender``) and one line in ``get_sender``, once credentials are approved.
"""

from __future__ import annotations

import logging
from typing import Protocol

from app.config import get_settings

logger = logging.getLogger(__name__)


class SmsUnavailable(RuntimeError):
    """No SMS can be sent (no provider configured, or the provider refused)."""


class SmsSender(Protocol):
    def send(self, to_e164: str, body: str) -> None:
        """Send ``body`` to ``to_e164`` (like "+923001234567"); raise SmsUnavailable if it cannot."""


class UnavailableSender:
    """The default: no provider, so nothing is sent."""

    available = False

    def send(self, to_e164: str, body: str) -> None:
        raise SmsUnavailable("No SMS provider is configured.")


class ConsoleSender:
    """Development only: logs the message instead of sending it."""

    available = True

    def send(self, to_e164: str, body: str) -> None:
        # Only the last four digits of the number are logged.
        logger.warning("[DEV SMS - not sent] to ***%s: %s", to_e164[-4:], body)


def to_e164(digits: str, default_country: str = "92") -> str:
    """A phone number written as digits, as "+<country><number>" (Pakistan by default).

    "03001234567" and "923001234567" both become "+923001234567". A number that
    does not look like either local form is taken to include its country code.
    """
    d = "".join(ch for ch in digits if ch.isdigit())
    if d.startswith("00"):
        d = d[2:]
    elif d.startswith("0"):
        d = default_country + d[1:]
    return "+" + d


def get_sender() -> SmsSender:
    """The sender the settings ask for."""
    settings = get_settings()
    provider = settings.SMS_PROVIDER
    if provider == "console":
        if not settings.DEBUG:
            logger.error("SMS_PROVIDER=console is development-only and DEBUG is off; texting is disabled.")
            return UnavailableSender()
        return ConsoleSender()
    return UnavailableSender()


def sms_available() -> bool:
    return bool(getattr(get_sender(), "available", False))
