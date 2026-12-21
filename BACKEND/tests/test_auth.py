from uuid import uuid4

from app.auth import (
    AuthIdentity,
    create_access_token,
    hash_password,
    verify_access_token,
    verify_password,
)


def test_password_hash_round_trip() -> None:
    password_hash = hash_password("safe-password")
    assert verify_password("safe-password", password_hash)
    assert not verify_password("wrong-password", password_hash)


def test_access_token_round_trip() -> None:
    identity = AuthIdentity(
        user_id=uuid4(),
        tenant_id=uuid4(),
        role="owner",
    )
    token = create_access_token(identity)
    restored = verify_access_token(token)
    assert restored == identity
