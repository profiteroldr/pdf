"""Uç noktalarda kullanılan ortak bağımlılıklar (giriş kontrolü, rol kontrolü)."""

import uuid
from typing import Annotated

from fastapi import Depends, HTTPException, Query, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import Role, User
from app.security import decode_token

_bearer = HTTPBearer(auto_error=False)

DB = Annotated[Session, Depends(get_db)]

UNAUTHORIZED = HTTPException(
    status_code=status.HTTP_401_UNAUTHORIZED,
    detail="Oturum geçersiz veya süresi dolmuş.",
    headers={"WWW-Authenticate": "Bearer"},
)


def user_from_token(db: Session, token: str, token_type: str) -> User:
    payload = decode_token(token, token_type)  # type: ignore[arg-type]
    if payload is None:
        raise UNAUTHORIZED
    try:
        user_id = uuid.UUID(payload["sub"])
    except (KeyError, ValueError):
        raise UNAUTHORIZED from None
    user = db.get(User, user_id)
    if user is None or not user.is_active or user.token_version != payload.get("ver"):
        raise UNAUTHORIZED
    return user


def get_current_user(
    db: DB,
    creds: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
) -> User:
    if creds is None:
        raise UNAUTHORIZED
    return user_from_token(db, creds.credentials, "access")


CurrentUser = Annotated[User, Depends(get_current_user)]


def require_admin(user: CurrentUser) -> User:
    if user.role != Role.ADMIN:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Bu işlem için yönetici yetkisi gerekir.")
    return user


AdminUser = Annotated[User, Depends(require_admin)]


def get_media_user(
    db: DB,
    creds: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
    t: Annotated[str | None, Query(description="Medya anahtarı (/auth/media-token)")] = None,
) -> User:
    """Görsel/indirme uçları: Authorization başlığı veya ?t= medya anahtarı kabul edilir."""
    if creds is not None:
        return user_from_token(db, creds.credentials, "access")
    if t:
        return user_from_token(db, t, "media")
    raise UNAUTHORIZED


MediaUser = Annotated[User, Depends(get_media_user)]
