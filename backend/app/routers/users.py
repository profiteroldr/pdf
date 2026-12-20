"""Ekip üyelerinin yönetimi (yalnızca yönetici)."""

import uuid

from fastapi import APIRouter, HTTPException, status
from sqlalchemy import func, select

from app.deps import DB, AdminUser
from app.models import Role, User
from app.schemas import UserCreate, UserOut, UserUpdate
from app.security import hash_password

router = APIRouter(prefix="/users", tags=["Kullanıcılar"])


def _active_admin_count(db: DB) -> int:
    return db.scalar(
        select(func.count()).select_from(User).where(User.role == Role.ADMIN, User.is_active)
    ) or 0


@router.get("", response_model=list[UserOut])
def list_users(_: AdminUser, db: DB) -> list[User]:
    return list(db.scalars(select(User).order_by(User.created_at)))


@router.post("", response_model=UserOut, status_code=status.HTTP_201_CREATED)
def create_user(data: UserCreate, _: AdminUser, db: DB) -> User:
    if db.scalar(select(User.id).where(User.email == data.email)):
        raise HTTPException(status.HTTP_409_CONFLICT, "Bu e-posta ile kayıtlı bir kullanıcı var.")
    user = User(
        email=data.email,
        full_name=data.full_name,
        password_hash=hash_password(data.password),
        role=data.role,
    )
    db.add(user)
    db.commit()
    return user


@router.patch("/{user_id}", response_model=UserOut)
def update_user(user_id: uuid.UUID, data: UserUpdate, admin: AdminUser, db: DB) -> User:
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Kullanıcı bulunamadı.")

    losing_admin = (data.role is not None and data.role != Role.ADMIN) or data.is_active is False
    if user.role == Role.ADMIN and user.is_active and losing_admin:
        if _active_admin_count(db) <= 1:
            raise HTTPException(
                status.HTTP_400_BAD_REQUEST, "Sistemde en az bir aktif yönetici kalmalıdır."
            )

    if data.full_name is not None:
        user.full_name = data.full_name
    if data.role is not None:
        user.role = data.role
    if data.is_active is not None:
        if not data.is_active:
            user.token_version += 1  # açık oturumları kapat
        user.is_active = data.is_active
    if data.password is not None:
        user.password_hash = hash_password(data.password)
        user.token_version += 1

    db.commit()
    return user
