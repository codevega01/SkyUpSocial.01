import os

from cryptography.fernet import Fernet, InvalidToken


def _cipher() -> Fernet:
    key = os.getenv("TOKEN_ENCRYPTION_KEY")
    if not key:
        raise RuntimeError("TOKEN_ENCRYPTION_KEY must be configured to connect platforms.")
    try:
        return Fernet(key.encode("ascii"))
    except (ValueError, UnicodeEncodeError) as error:
        raise RuntimeError("TOKEN_ENCRYPTION_KEY must be a valid Fernet key.") from error


def encrypt_token(token: str) -> str:
    return _cipher().encrypt(token.encode("utf-8")).decode("ascii")


def decrypt_token(token: str) -> str:
    try:
        return _cipher().decrypt(token.encode("ascii")).decode("utf-8")
    except (InvalidToken, ValueError, UnicodeEncodeError) as error:
        raise RuntimeError(
            "Stored platform token cannot be decrypted; check TOKEN_ENCRYPTION_KEY."
        ) from error
