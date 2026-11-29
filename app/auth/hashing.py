"""Password, PIN and token hashing with the standard library only.

Secrets: hashlib.scrypt (n=2**14, r=8, p=1, 16-byte random salt, 32-byte key), stored as
"scrypt$16384$8$1$<salt b64>$<key b64>" and compared in constant time. scrypt ships with
CPython's OpenSSL build, so nothing native has to be compiled on aarch64.

Tokens: 32 random bytes, URL-safe base64 for the cookie; only their SHA-256 hex is stored.

Nothing in this module logs or returns a secret.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import secrets

N, R, P, DKLEN, SALT_BYTES = 2**14, 8, 1, 32, 16
_MAXMEM = 64 * 1024 * 1024


def _b64(raw: bytes) -> str:
    return base64.b64encode(raw).decode("ascii")


def _scrypt(secret: str, salt: bytes, n: int, r: int, p: int, dklen: int) -> bytes:
    return hashlib.scrypt(secret.encode("utf-8"), salt=salt, n=n, r=r, p=p, dklen=dklen,
                          maxmem=_MAXMEM)


def hash_secret(secret: str) -> str:
    salt = secrets.token_bytes(SALT_BYTES)
    key = _scrypt(secret, salt, N, R, P, DKLEN)
    return f"scrypt${N}${R}${P}${_b64(salt)}${_b64(key)}"


def verify_secret(secret: str, stored: str) -> bool:
    """True when `secret` matches `stored`. Malformed hashes simply fail."""
    try:
        algo, n, r, p, salt_b64, key_b64 = stored.split("$")
        if algo != "scrypt":
            return False
        salt = base64.b64decode(salt_b64)
        expected = base64.b64decode(key_b64)
        actual = _scrypt(secret, salt, int(n), int(r), int(p), len(expected))
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(actual, expected)


# A real hash of a random value: checking against it costs the same time as a real check, so an
# unknown username takes as long to reject as a wrong secret.
_DUMMY = hash_secret(secrets.token_urlsafe(16))


def burn_time(secret: str) -> None:
    verify_secret(secret, _DUMMY)


def new_token() -> str:
    return secrets.token_urlsafe(32)


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("ascii", "ignore")).hexdigest()
