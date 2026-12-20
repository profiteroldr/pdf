"""Giriş, oturum yenileme ve şifre değiştirme."""

from datetime import UTC, datetime

from fastapi import APIRouter, HTTPException, Request, status
from sqlalchemy import func, select, text

from app import ratelimit
from app.config import get_settings
from app.deps import DB, CurrentUser, user_from_token
from app.models import Role, User
from app.schemas import (
    ChangePasswordIn,
    LoginIn,
    MediaToken,
    RefreshIn,
    SetupIn,
    SetupStatus,
    TokenOut,
    UserOut,
)
from app.security import MEDIA_TOKEN_HOURS, create_token, hash_password, verify_password

router = APIRouter(prefix="/auth", tags=["Giriş"])

# Kullanıcı yoksa da aynı sürede yanıt vermek için sahte bir özet.
_DUMMY_HASH = hash_password("kullanici-yok-sahte-sifre")


def _tokens(user: User) -> TokenOut:
    return TokenOut(
        access_token=create_token(user.id, user.token_version, "access"),
        refresh_token=create_token(user.id, user.token_version, "refresh"),
        expires_in=get_settings().access_token_minutes * 60,
    )


@router.post("/login", response_model=TokenOut)
def login(data: LoginIn, request: Request, db: DB) -> TokenOut:
    ip = request.client.host if request.client else "-"
    if ratelimit.is_locked(data.email, ip):
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            "Çok fazla hatalı deneme. Lütfen biraz sonra tekrar deneyin.",
        )

    user = db.scalar(select(User).where(User.email == data.email))
    valid = verify_password(data.password, user.password_hash if user else _DUMMY_HASH)
    if not user or not valid or not user.is_active:
        ratelimit.register_failure(data.email, ip)
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "E-posta veya şifre hatalı.")

    ratelimit.reset(data.email, ip)
    user.last_login_at = datetime.now(UTC)
    db.commit()
    return _tokens(user)


@router.post("/refresh", response_model=TokenOut)
def refresh(data: RefreshIn, db: DB) -> TokenOut:
    user = user_from_token(db, data.refresh_token, "refresh")
    return _tokens(user)


@router.get("/me", response_model=UserOut)
def me(user: CurrentUser) -> User:
    return user


@router.post("/change-password", response_model=TokenOut)
def change_password(data: ChangePasswordIn, user: CurrentUser, db: DB) -> TokenOut:
    if not verify_password(data.current_password, user.password_hash):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Mevcut şifre hatalı.")
    user.password_hash = hash_password(data.new_password)
    user.token_version += 1  # diğer cihazlardaki oturumları kapat
    db.commit()
    return _tokens(user)


@router.post("/media-token", response_model=MediaToken)
def media_token(user: CurrentUser) -> MediaToken:
    """Görselleri <img> etiketiyle göstermek için kısa ömürlü anahtar (yalnızca okuma)."""
    return MediaToken(
        token=create_token(user.id, user.token_version, "media"),
        expires_in=MEDIA_TOKEN_HOURS * 3600,
    )


# ---------------------------------------------------------------- ilk kurulum


@router.get("/setup", response_model=SetupStatus)
def setup_status(db: DB) -> SetupStatus:
    """Sistemde hiç kullanıcı yoksa panel ilk yönetici formunu gösterir."""
    return SetupStatus(needed=not db.scalar(select(func.count()).select_from(User)))


@router.post("/setup", response_model=TokenOut, status_code=status.HTTP_201_CREATED)
def setup(data: SetupIn, db: DB) -> TokenOut:
    """İlk yönetici hesabını oluşturur. Yalnızca hiç kullanıcı yokken çalışır.

    Tablo kilitlenir; aynı anda iki istek gelse de yalnızca biri yönetici olur.
    """
    db.execute(text("LOCK TABLE users IN SHARE ROW EXCLUSIVE MODE"))
    if db.scalar(select(func.count()).select_from(User)):
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "Kurulum zaten tamamlanmış. Giriş yapın.")
    user = User(
        email=data.email,
        full_name=data.full_name.strip(),
        password_hash=hash_password(data.password),
        role=Role.ADMIN,
        last_login_at=datetime.now(UTC),
    )
    db.add(user)
    db.commit()
    return _tokens(user)
