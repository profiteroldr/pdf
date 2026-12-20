"""İlk kurulum işlemleri."""

import logging

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import Role, User
from app.security import hash_password

log = logging.getLogger(__name__)


def create_admin(db: Session, email: str, password: str, full_name: str) -> User:
    email = email.strip().lower()
    if len(password) < 10:
        raise ValueError("Şifre en az 10 karakter olmalıdır.")
    if db.scalar(select(User.id).where(User.email == email)):
        raise ValueError(f"{email} zaten kayıtlı.")
    user = User(
        email=email, full_name=full_name, password_hash=hash_password(password), role=Role.ADMIN
    )
    db.add(user)
    db.commit()
    return user


def ensure_initial_admin(db: Session) -> None:
    """Hiç kullanıcı yoksa .env'deki bilgilerle ilk yöneticiyi oluşturur."""
    s = get_settings()
    if not (s.initial_admin_email and s.initial_admin_password):
        return
    if db.scalar(select(func.count()).select_from(User)):
        return
    try:
        create_admin(db, s.initial_admin_email, s.initial_admin_password, s.initial_admin_name)
    except (IntegrityError, ValueError):
        # Birden fazla API süreci aynı anda başladığında yalnızca biri oluşturur.
        db.rollback()
        return
    log.info("İlk yönetici oluşturuldu: %s", s.initial_admin_email)
