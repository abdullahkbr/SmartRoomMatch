"""Safepay — creating a payment, and believing its result only when verified."""

from __future__ import annotations

import hashlib
import hmac
import json
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Mapping
from urllib.parse import urlencode

#: Relative to the API base.
INIT_PATH = "order/v1/init"
TRACKER_PATH = "order/v1/{tracker}"

#: A tracker in this state has been created but not paid.
STARTED_STATE = "TRACKER_STARTED"
#: A completed payment, as the sandbox reports it (observed on a real paid
#: tracker: state TRACKER_ENDED with its `transaction` attached).
PAID_STATE = "TRACKER_ENDED"


def mask_ref(token: object) -> str:
    """A tracker token as it may appear in a log: enough to tell two apart, not to use."""
    text = str(token or "")
    if len(text) <= 10:
        return "..." if text else "-"
    return f"{text[:text.index('_') + 1] if '_' in text[:8] else ''}...{text[-4:]}"


def to_amount(rupees: float) -> float:
    """Safepay amounts are rupees (``amount: 10`` is Rs 10), to two decimals."""
    return round(float(rupees), 2)


def init_body(*, api_key: str, amount_rupees: float, environment: str, currency: str = "PKR") -> dict:
    return {"amount": to_amount(amount_rupees), "client": api_key, "currency": currency,
            "environment": environment}


def checkout_url(*, checkout_base: str, token: str, environment: str, order_ref: str,
                 redirect_url: str, cancel_url: str, webhooks: bool = False) -> str:
    """Where the customer pays (Safepay's hosted checkout)."""
    params = {
        "beacon": token,
        "cancel_url": cancel_url,
        "env": environment,
        "order_id": order_ref,
        "redirect_url": redirect_url,
        "source": "custom",
        "webhooks": "true" if webhooks else "false",
    }
    return f"{checkout_base.rstrip('/')}/pay?{urlencode(params)}"


def tracker_signature(tracker: str, secret: str) -> str:
    return hmac.new(secret.encode(), tracker.encode(), hashlib.sha256).hexdigest()


def verify_signature(tracker: str, sig: str, secret: str) -> bool:
    """The redirect's ``sig`` was made from ``tracker`` with our secret key."""
    if not tracker or not sig or not secret:
        return False
    # Bytes, so a signature with non-ASCII characters is just "not valid" rather than an error.
    return hmac.compare_digest(str(sig).lower().encode("utf-8"), tracker_signature(tracker, secret).encode("ascii"))


def js_number(x: float | int) -> str:
    """A number as JavaScript's ``JSON.stringify`` writes it (ECMAScript Number::toString)."""
    if isinstance(x, bool):
        raise TypeError("not a number")
    if isinstance(x, int):
        return str(x)
    if x != x or x in (float("inf"), float("-inf")):
        raise ValueError("JSON has no NaN or Infinity")
    if x == 0:
        return "0"                                           # also -0, as JavaScript does
    sign = "-" if x < 0 else ""
    t = Decimal(repr(abs(x))).normalize().as_tuple()         # shortest round-trip digits, as JS uses
    digits = "".join(map(str, t.digits))
    k, n = len(digits), len(digits) + t.exponent             # value = 0.<digits> x 10^n
    if k <= n <= 21:
        return sign + digits + "0" * (n - k)
    if 0 < n <= 21:
        return sign + digits[:n] + "." + digits[n:]
    if -6 < n <= 0:
        return sign + "0." + "0" * (-n) + digits
    e = n - 1
    exp = f"e{'+' if e >= 0 else '-'}{abs(e)}"
    return sign + (digits if k == 1 else digits[0] + "." + digits[1:]) + exp


def js_stringify(value: object) -> str:
    """``JSON.stringify(value)`` for parsed JSON: compact, UTF-8 left as is, numbers the JavaScript way."""
    if value is None:
        return "null"
    if value is True:
        return "true"
    if value is False:
        return "false"
    if isinstance(value, (int, float)):
        return js_number(value)
    if isinstance(value, str):
        return json.dumps(value, ensure_ascii=False)
    if isinstance(value, (list, tuple)):
        return "[" + ",".join(js_stringify(v) for v in value) + "]"
    if isinstance(value, Mapping):
        return "{" + ",".join(json.dumps(str(k), ensure_ascii=False) + ":" + js_stringify(v)
                              for k, v in value.items()) + "}"
    raise TypeError(f"not JSON: {type(value).__name__}")


def webhook_signature(data: object, webhook_secret: str) -> str:
    """HMAC-SHA512 (hex) of ``JSON.stringify(data)`` in UTF-8, keyed with the webhook secret."""
    payload = js_stringify(data).encode("utf-8")
    return hmac.new(webhook_secret.encode(), payload, hashlib.sha512).hexdigest()


def verify_webhook(data: object, signature: str, webhook_secret: str) -> bool:
    """Whether ``X-SFPY-SIGNATURE`` is Safepay's signature of ``data``."""
    if not signature or not webhook_secret:
        return False
    try:
        expected = webhook_signature(data, webhook_secret)
    except (TypeError, ValueError):
        return False
    return hmac.compare_digest(str(signature).encode("utf-8"), expected.encode("ascii"))


def order_ref(order_id: int) -> str:
    """Our order id as Safepay shows it."""
    return f"ORDER{int(order_id)}"


def failed_state(state: object) -> bool:
    """A tracker state that is, whatever else it says, not a completed payment."""
    return any(word in str(state or "").upper() for word in _NOT_PAID_WORDS)


def tracker_problem(tracker: Mapping, *, api_key: str, amount_rupees: float, currency: str = "PKR",
                    require_completed: bool = True) -> str:
    """Why Safepay's record of a tracker does not prove this payment, or ''."""
    if str(tracker.get("client") or "") != api_key:
        return "tracker belongs to another merchant key"
    if str(tracker.get("currency") or "").upper() != currency:
        return f"currency {tracker.get('currency')!r} is not {currency}"
    try:
        amount = float(tracker.get("amount"))
    except (TypeError, ValueError):
        return f"amount {tracker.get('amount')!r} is not a number"
    if abs(amount - to_amount(amount_rupees)) > 0.005:
        return f"amount {amount} is not {to_amount(amount_rupees)}"
    if not require_completed:
        return ""
    state = str(tracker.get("state") or "")
    if not state or state == STARTED_STATE or failed_state(state):
        return f"payment not completed (state {state or 'unknown'})"
    return ""


#: States that, whatever else they say, are not a completed payment.
_NOT_PAID_WORDS = ("FAIL", "CANCEL", "EXPIRE", "REFUND", "REVERS", "VOID", "DECLIN", "ERROR")


def payment_problem(tracker: Mapping, *, token: str, api_key: str, secret: str, amount_rupees: float,
                    currency: str = "PKR") -> str:
    """Why Safepay's own record of ``token`` does not prove the order is paid, or ''."""
    problem = tracker_problem(tracker, api_key=api_key, amount_rupees=amount_rupees, currency=currency)
    if problem:
        return problem
    if str(tracker.get("state")) != PAID_STATE:
        return f"payment not completed (state {tracker.get('state')})"
    txn = tracker.get("transaction")
    if not isinstance(txn, Mapping):
        return "no transaction on the tracker"
    if str(txn.get("tracker") or "") != token:
        return "transaction belongs to another tracker"
    if not verify_signature(token, str(txn.get("signature") or ""), secret):
        return "transaction signature does not verify"
    if str(txn.get("currency") or "").upper() != currency:
        return f"transaction currency {txn.get('currency')!r} is not {currency}"
    try:
        paid = float(txn.get("amount"))
    except (TypeError, ValueError):
        return "transaction amount is not a number"
    if abs(paid - to_amount(amount_rupees)) > 0.005:
        return f"transaction amount {paid} is not {to_amount(amount_rupees)}"
    return ""


def expiry_due(created_at: datetime | None, now: datetime, minutes: int) -> bool:
    """Whether an order placed at ``created_at`` has used up its ``minutes`` to pay."""
    if created_at is None:
        return False
    if created_at.tzinfo is None:
        created_at = created_at.replace(tzinfo=timezone.utc)
    return now - created_at >= timedelta(minutes=minutes)
