"""Password hashing and policy."""

from __future__ import annotations

import pytest

from app.services.auth.passwords import (
    PasswordPolicyError,
    hash_password,
    needs_rehash,
    validate_password_strength,
    verify_password,
)

pytestmark = pytest.mark.unit


def test_hash_is_argon2id_and_verifies() -> None:
    digest = hash_password("a-long-unique-passphrase-1")
    assert digest.startswith("$argon2id$")
    assert verify_password(digest, "a-long-unique-passphrase-1")
    assert not verify_password(digest, "a-long-unique-passphrase-2")


def test_same_password_hashes_differently() -> None:
    """A per-hash salt means two identical passwords never share a digest."""
    assert hash_password("same-password-123") != hash_password("same-password-123")


def test_verification_rejects_a_corrupt_hash() -> None:
    assert not verify_password("not-a-hash", "anything")
    assert needs_rehash("not-a-hash")


def test_current_parameters_do_not_need_rehash() -> None:
    assert not needs_rehash(hash_password("a-long-unique-passphrase-1"))


@pytest.mark.parametrize(
    ("password", "reason"),
    [
        ("short1", "at least"),
        ("password1234", "too common"),
        ("alllettersonly", "letter and one number"),
        ("12345678901234", "letter and one number"),
    ],
)
def test_policy_rejects_weak_passwords(password: str, reason: str) -> None:
    with pytest.raises(PasswordPolicyError, match=reason):
        validate_password_strength(password, min_length=12)


def test_policy_rejects_a_password_containing_the_email() -> None:
    with pytest.raises(PasswordPolicyError, match="email"):
        validate_password_strength("mariam-secret-2026", email="mariam@example.com")


def test_policy_accepts_a_reasonable_password() -> None:
    validate_password_strength("correct-horse-battery-9", email="mariam@example.com")
