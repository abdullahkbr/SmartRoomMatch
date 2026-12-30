"""Keep payment secrets out of the logs (finding S-7)."""

from __future__ import annotations

import logging
import re

#: ``name=value`` pairs in URLs, forms and messages whose value is a credential.
_PAIR = re.compile(r"(?i)\b(tracker|sig|signature|beacon|token|secret|api_key|apikey|client)=([^&\s\"')]+)")
#: A Safepay tracker or transaction token wherever it appears (path, message).
_TRACKER = re.compile(r"\b(track|trans)_[A-Za-z0-9][A-Za-z0-9_-]*")
#: A Safepay API key.
_API_KEY = re.compile(r"\bsec_[A-Za-z0-9][A-Za-z0-9_-]*")
#: A hex digest long enough to be an HMAC (SHA-256 is 64 characters, SHA-512 128).
_DIGEST = re.compile(r"\b[0-9a-fA-F]{64,}\b")
#: The webhook signature header, if a header dump is ever logged.
_HEADER = re.compile(r"(?i)(x-sfpy-signature['\"]?\s*[:=]\s*['\"]?)[^\s'\",;]+")


def redact(text: str) -> str:
    """``text`` with every payment credential replaced by ``***``."""
    text = _HEADER.sub(r"\1***", text)
    text = _PAIR.sub(lambda m: f"{m.group(1)}=***", text)
    text = _TRACKER.sub(lambda m: f"{m.group(1)}_***", text)
    text = _API_KEY.sub("sec_***", text)
    return _DIGEST.sub("***", text)


class RedactingFilter(logging.Filter):
    """Rewrites a record's message so no handler ever receives a credential."""

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            message = record.getMessage()
        except Exception:                                   # a malformed record is not ours to fix
            return True
        cleaned = redact(message)
        if cleaned != message:
            record.msg, record.args = cleaned, None
        return True


_FILTER = RedactingFilter()


def install() -> None:
    """Attach the filter to every root handler and to uvicorn's access log. Safe to call repeatedly."""
    for handler in logging.getLogger().handlers:
        if _FILTER not in handler.filters:
            handler.addFilter(_FILTER)
    for name in ("uvicorn.access", "uvicorn.error", "httpx", "httpcore"):
        target = logging.getLogger(name)
        if _FILTER not in target.filters:
            target.addFilter(_FILTER)
