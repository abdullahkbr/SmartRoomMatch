"""Password hashing for customer accounts: scrypt from the Python standard library.

scrypt is memory-hard and well established; it needs no extra package. A stored
hash looks like ``scrypt$16384$8$1$<salt>$<hash>`` (base64), so the cost can be
raised later and old hashes still verify with the numbers they were made with.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import secrets

N, R, P = 2 ** 14, 8, 1
KEY_LEN = 32
_MAXMEM = 64 * 1024 * 1024

MIN_LENGTH = 8
#: scrypt costs the same however long the password is only up to a point; an
#: absurdly long one is a way to burn the server's time, so it is refused.
MAX_LENGTH = 128


def _b64(raw: bytes) -> str:
    return base64.b64encode(raw).decode()


def _derive(password: str, salt: bytes, n: int, r: int, p: int) -> bytes:
    return hashlib.scrypt(password.encode("utf-8"), salt=salt, n=n, r=r, p=p, dklen=KEY_LEN, maxmem=_MAXMEM)


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    return f"scrypt${N}${R}${P}${_b64(salt)}${_b64(_derive(password, salt, N, R, P))}"


def verify_password(password: str, stored: str) -> bool:
    """True when ``password`` matches ``stored``; never raises on a malformed hash."""
    try:
        scheme, n, r, p, salt, expected = stored.split("$")
        if scheme != "scrypt":
            return False
        want = base64.b64decode(expected)
        got = _derive(password, base64.b64decode(salt), int(n), int(r), int(p))
    except Exception:  # noqa: BLE001 - a bad stored value is simply "no match"
        return False
    return hmac.compare_digest(got, want)


#: A real hash of a random password, so a login for an unknown e-mail costs the
#: same time as one for a known e-mail: response time does not reveal which exist.
_DUMMY = hash_password(secrets.token_urlsafe(16))


def spend_time_like_a_check(password: str) -> None:
    verify_password(password, _DUMMY)


def password_problem(password: str, email: str = "") -> str | None:
    """Why this password is refused, or None. Length matters; composition rules do not."""
    if len(password) < MIN_LENGTH:
        return f"Use at least {MIN_LENGTH} characters."
    if len(password) > MAX_LENGTH:
        return f"Use at most {MAX_LENGTH} characters."
    if email and password.strip().lower() == email.strip().lower():
        return "The password must not be your e-mail address."
    if len(set(password)) < 3:
        return "Choose a less repetitive password."
    return None
