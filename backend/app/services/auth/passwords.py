"""Password hashing and policy.

Argon2id with parameters recorded in the hash string itself, so a later change to
:data:`HASHER` can be applied lazily: on the next successful login the stored hash
is upgraded in place if it used older parameters.
"""

from __future__ import annotations

import re

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

# OWASP-recommended starting point for Argon2id: 64 MiB, 3 iterations, 4 lanes.
HASHER = PasswordHasher(time_cost=3, memory_cost=65536, parallelism=4, hash_len=32, salt_len=16)

#: Rejected regardless of length. A short list is deliberate: it catches the
#: passwords that actually appear in breach corpora without pretending to be a
#: full dictionary, which belongs in the policy of a real deployment.
COMMON_PASSWORDS: frozenset[str] = frozenset(
    {
        "password",
        "password1",
        "password123",
        "12345678",
        "123456789",
        "qwertyui",
        "qwerty123",
        "letmein",
        "welcome1",
        "admin123",
        "iloveyou",
        "changeme",
        "password1234",
        "administrator",
    }
)


class PasswordPolicyError(ValueError):
    """Raised with a message safe to show the user."""


def hash_password(password: str) -> str:
    return HASHER.hash(password)


def verify_password(password_hash: str, password: str) -> bool:
    try:
        return HASHER.verify(password_hash, password)
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def needs_rehash(password_hash: str) -> bool:
    try:
        return HASHER.check_needs_rehash(password_hash)
    except InvalidHashError:
        return True


def validate_password_strength(
    password: str, *, email: str | None = None, min_length: int = 12
) -> None:
    """Raise :class:`PasswordPolicyError` if the password is unacceptable."""
    if len(password) < min_length:
        raise PasswordPolicyError(f"Password must be at least {min_length} characters.")
    if len(password) > 256:
        raise PasswordPolicyError("Password must be at most 256 characters.")
    if password.strip().lower() in COMMON_PASSWORDS:
        raise PasswordPolicyError("That password is too common. Choose something unique.")
    if email:
        local_part = email.split("@", 1)[0].lower()
        if local_part and local_part in password.lower():
            raise PasswordPolicyError("Password must not contain your email address.")
    if not re.search(r"[A-Za-z]", password) or not re.search(r"\d", password):
        raise PasswordPolicyError("Password must contain at least one letter and one number.")
