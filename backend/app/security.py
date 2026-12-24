"""Passwörter (Argon2id), Tokens und TOTP (RFC 6238) ohne externe Abhängigkeit."""
from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
import struct
import time
from urllib.parse import quote

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

_ph = PasswordHasher()  # Argon2id ist der Standardtyp
DUMMY_HASH = _ph.hash("rwp-timing-equalizer-password")
MIN_PASSWORD_LENGTH = 12


def hash_password(password: str) -> str:
    return _ph.hash(password)


def verify_password(stored: str, password: str) -> bool:
    try:
        return _ph.verify(stored, password)
    except (VerificationError, InvalidHashError):
        return False


def check_password_policy(password: str, username: str = "") -> None:
    if len(password) < MIN_PASSWORD_LENGTH:
        raise ValueError(f"Das Passwort muss mindestens {MIN_PASSWORD_LENGTH} Zeichen lang sein.")
    if len(password) > 256:
        raise ValueError("Das Passwort ist zu lang (max. 256 Zeichen).")
    if username and password.lower() == username.lower():
        raise ValueError("Das Passwort darf nicht dem Benutzernamen entsprechen.")
    if len(set(password)) < 5:
        raise ValueError("Das Passwort ist zu einfach.")


def new_token() -> str:
    return secrets.token_urlsafe(32)


def sha256_hex(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def new_totp_secret() -> str:
    return base64.b32encode(secrets.token_bytes(20)).decode().rstrip("=")


def totp_at(secret: str, for_time: float | None = None, step: int = 30, digits: int = 6) -> str:
    padded = secret + "=" * (-len(secret) % 8)
    key = base64.b32decode(padded, casefold=True)
    counter = int((for_time if for_time is not None else time.time()) // step)
    digest = hmac.new(key, struct.pack(">Q", counter), hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    code = (struct.unpack(">I", digest[offset : offset + 4])[0] & 0x7FFFFFFF) % (10**digits)
    return str(code).zfill(digits)


def verify_totp(secret: str, code: str, window: int = 1, for_time: float | None = None) -> bool:
    code = (code or "").strip().replace(" ", "")
    if not code.isdigit() or len(code) != 6:
        return False
    now = for_time if for_time is not None else time.time()
    ok = False
    for delta in range(-window, window + 1):
        if hmac.compare_digest(totp_at(secret, now + delta * 30), code):
            ok = True
    return ok


def totp_uri(secret: str, username: str, issuer: str = "RisingWorldPanel") -> str:
    return f"otpauth://totp/{quote(issuer)}:{quote(username)}?secret={secret}&issuer={quote(issuer)}&digits=6&period=30"
