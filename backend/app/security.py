"""Şifreleme ve oturum belirteçleri (JWT)."""

import uuid
from datetime import UTC, datetime, timedelta
from typing import Literal

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerifyMismatchError

from app.config import get_settings

TokenType = Literal["access", "refresh", "media"]
MEDIA_TOKEN_HOURS = 8
_hasher = PasswordHasher()
ALGORITHM = "HS256"


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return _hasher.verify(password_hash, password)
    except (VerifyMismatchError, InvalidHashError):
        return False


def create_token(user_id: uuid.UUID, token_version: int, token_type: TokenType) -> str:
    s = get_settings()
    now = datetime.now(UTC)
    lifetime = {
        "access": timedelta(minutes=s.access_token_minutes),
        "refresh": timedelta(days=s.refresh_token_days),
        # Yalnızca görsel ve indirme adreslerinde (<img src>, indirme bağlantısı) kullanılır.
        "media": timedelta(hours=MEDIA_TOKEN_HOURS),
    }[token_type]
    payload = {
        "sub": str(user_id),
        "ver": token_version,
        "type": token_type,
        "iat": now,
        "exp": now + lifetime,
    }
    return jwt.encode(payload, s.secret_key, algorithm=ALGORITHM)


def decode_token(token: str, expected_type: TokenType) -> dict | None:
    """Geçerliyse içeriği döner, değilse None."""
    try:
        payload = jwt.decode(token, get_settings().secret_key, algorithms=[ALGORITHM])
    except jwt.PyJWTError:
        return None
    if payload.get("type") != expected_type:
        return None
    return payload
