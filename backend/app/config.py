"""Uygulama ayarları. Tüm değerler ortam değişkenlerinden (.env) okunur."""

from functools import lru_cache
from pathlib import Path

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_name: str = "Kitap Tarama"
    environment: str = Field(default="production", description="production | development | test")

    # Veritabanı ve kuyruk
    database_url: str = "postgresql+psycopg://tarama:tarama@postgres:5432/tarama"
    redis_url: str = "redis://redis:6379/0"
    queue_name: str = "tarama"

    # Güvenlik
    secret_key: str = Field(min_length=32)
    access_token_minutes: int = 30
    refresh_token_days: int = 30
    login_max_attempts: int = 10
    login_lock_minutes: int = 15

    # İlk yönetici (yalnızca hiç kullanıcı yoksa kullanılır)
    initial_admin_email: str | None = None
    initial_admin_password: str | None = None
    initial_admin_name: str = "Yönetici"

    # Dosyalar
    storage_dir: Path = Path("/data")
    max_upload_mb: int = 25

    # Yedekleme: kaç saatte bir otomatik yedek (0: kapalı) ve kaç otomatik yedek tutulacağı
    backup_interval_hours: int = 24
    backup_keep: int = 7
    # Dışa aktarılan dosyalar kaç gün saklanır
    export_keep_days: int = 7

    # Web panelinin derlenmiş dosyaları (Docker imajında /app/web). Yoksa yalnızca API çalışır.
    web_dir: Path | None = Path("/app/web")

    # Paneli başka bir adresten sunuyorsanız o adres(ler) (virgülle ayrılmış).
    # Android uygulamasının adresi (https://localhost) her zaman izinlidir.
    cors_origins: str = ""

    @field_validator("secret_key", mode="before")
    @classmethod
    def _secret(cls, v: str | None) -> str:
        if not v or len(v) < 32:
            raise ValueError(
                "SECRET_KEY eksik veya kısa (en az 32 karakter). Nasıl üretileceği: docs/kurulum.md"
            )
        return v

    @field_validator("database_url")
    @classmethod
    def _psycopg_driver(cls, v: str) -> str:
        # Coolify gibi araçlar "postgres://" verebilir; SQLAlchemy için sürücüyü sabitle.
        for prefix in ("postgres://", "postgresql://"):
            if v.startswith(prefix):
                return "postgresql+psycopg://" + v[len(prefix):]
        return v

    @property
    def cors_origin_list(self) -> list[str]:
        extra = [o.strip().rstrip("/") for o in self.cors_origins.split(",") if o.strip()]
        return list(dict.fromkeys(["https://localhost", "capacitor://localhost", *extra]))


@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]
