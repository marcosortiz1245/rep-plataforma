"""Password hashing for REP Academy. Plaintext passwords are never stored."""

from hashlib import scrypt
from hmac import compare_digest
from secrets import token_bytes
from threading import BoundedSemaphore


_work = BoundedSemaphore(2)
_dummy = "scrypt:" + "0" * 32 + ":" + "0" * 64


def digest(password, salt):
    with _work:
        return scrypt(password.encode(), salt=salt, n=2**15, r=8, p=3,
                      maxmem=64 * 1024**2, dklen=32)


def encode_password(password):
    salt = token_bytes(16)
    return "scrypt:" + salt.hex() + ":" + digest(password, salt).hex()


def password_matches(password, encoded):
    _, salt, expected = (encoded or _dummy).split(":")
    matches = compare_digest(digest(password, bytes.fromhex(salt)), bytes.fromhex(expected))
    return bool(encoded) and matches
