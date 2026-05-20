"""Fernet symmetric encryption for at-rest sensitive values (DB credentials, API tokens).

The ENCRYPTION_KEY env var must be a 32-byte url-safe base64 key.
Generate one with: `python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"`
"""
from __future__ import annotations

import logging
from functools import lru_cache

from cryptography.fernet import Fernet, InvalidToken

from app.config import settings

logger = logging.getLogger(__name__)


@lru_cache(maxsize=1)
def _fernet() -> Fernet:
    key = settings.ENCRYPTION_KEY.encode()
    # Allow dev-friendly raw strings — pad/derive a real Fernet key if user provided
    # something that isn't a valid 44-char url-safe base64 string.
    try:
        return Fernet(key)
    except (ValueError, Exception):
        # Derive a deterministic Fernet key from the provided secret via SHA-256.
        import base64
        import hashlib

        derived = base64.urlsafe_b64encode(hashlib.sha256(key).digest())
        logger.warning(
            "ENCRYPTION_KEY was not a valid Fernet key — using SHA-256-derived fallback. "
            "Generate a real one with Fernet.generate_key() for production."
        )
        return Fernet(derived)


def encrypt(plaintext: str) -> str:
    return _fernet().encrypt(plaintext.encode()).decode()


def decrypt(ciphertext: str) -> str:
    try:
        return _fernet().decrypt(ciphertext.encode()).decode()
    except InvalidToken as exc:
        raise ValueError("Encrypted value is invalid or was encrypted with a different key") from exc
