"""Veritabanı modelleri.

Yapı:
    Kullanıcı ─┬─ Klasör (iç içe olabilir)
               └─ Belge ─┬─ Sayfa (sıralı, her biri ayrı işlenir)
                         └─ Etiket (çoka çok)
    İş (Job): kuyruğa giden her işlemin durum kaydı.

Enum alanları veritabanında metin + CHECK kısıtı olarak tutulur; yeni bir değer
eklemek basit bir migration ile yapılabilir.
"""

import enum
import uuid
from datetime import datetime

from sqlalchemy import (
    JSON,
    Column,
    DateTime,
    Enum,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Table,
    Text,
    UniqueConstraint,
    Uuid,
    func,
    text,
)
from sqlalchemy import false as sa_false
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base


def _enum(cls: type[enum.Enum], name: str) -> Enum:
    return Enum(
        cls,
        name=name,
        native_enum=False,
        create_constraint=True,
        length=20,
        values_callable=lambda e: [m.value for m in e],
    )


class Role(str, enum.Enum):
    ADMIN = "admin"
    MEMBER = "member"


class DocumentKind(str, enum.Enum):
    DOCUMENT = "document"
    BOOK = "book"


class DocumentStatus(str, enum.Enum):
    DRAFT = "draft"  # sayfalar yükleniyor
    PROCESSING = "processing"
    READY = "ready"
    FAILED = "failed"


class PageStatus(str, enum.Enum):
    UPLOADED = "uploaded"
    PROCESSING = "processing"
    NEEDS_REVIEW = "needs_review"  # kenar bulunamadı, elle düzeltme bekliyor
    READY = "ready"
    FAILED = "failed"


class PageFilter(str, enum.Enum):
    ORIGINAL = "original"
    COLOR = "color"
    GRAY = "gray"
    BW = "bw"


class OcrStatus(str, enum.Enum):
    PENDING = "pending"  # sayfa görseli hazır olunca yapılacak
    PROCESSING = "processing"
    DONE = "done"
    FAILED = "failed"


class PageSplit(str, enum.Enum):
    NONE = "none"
    LEFT = "left"  # kitap modu: çift sayfa fotoğrafının sol yarısı
    RIGHT = "right"


class JobStatus(str, enum.Enum):
    QUEUED = "queued"
    RUNNING = "running"
    DONE = "done"
    FAILED = "failed"


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )


class User(TimestampMixin, Base):
    __tablename__ = "users"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    email: Mapped[str] = mapped_column(String(255), unique=True, nullable=False)
    full_name: Mapped[str] = mapped_column(String(120), nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[Role] = mapped_column(_enum(Role, "user_role"), default=Role.MEMBER, nullable=False)
    is_active: Mapped[bool] = mapped_column(default=True, nullable=False)
    # Şifre değişince veya hesap kapatılınca artırılır; eski oturumlar geçersiz olur.
    token_version: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Folder(TimestampMixin, Base):
    __tablename__ = "folders"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    parent_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("folders.id", ondelete="CASCADE"), index=True
    )
    created_by_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )

    parent: Mapped["Folder | None"] = relationship(remote_side=[id], back_populates="children")
    # Silme işini veritabanı yapar (ON DELETE CASCADE): alt klasörler de silinir.
    children: Mapped[list["Folder"]] = relationship(back_populates="parent", passive_deletes=True)


document_tags = Table(
    "document_tags",
    Base.metadata,
    Column("document_id", ForeignKey("documents.id", ondelete="CASCADE"), primary_key=True),
    Column("tag_id", ForeignKey("tags.id", ondelete="CASCADE"), primary_key=True),
)


class Tag(Base):
    __tablename__ = "tags"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(60), unique=True, nullable=False)
    color: Mapped[str] = mapped_column(String(7), default="#6B7280", nullable=False)  # HEX


class Document(TimestampMixin, Base):
    __tablename__ = "documents"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    kind: Mapped[DocumentKind] = mapped_column(
        _enum(DocumentKind, "document_kind"), default=DocumentKind.DOCUMENT, nullable=False
    )
    status: Mapped[DocumentStatus] = mapped_column(
        _enum(DocumentStatus, "document_status"), default=DocumentStatus.DRAFT, nullable=False
    )
    folder_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("folders.id", ondelete="SET NULL"), index=True
    )
    ocr_language: Mapped[str] = mapped_column(String(30), default="tur", nullable=False)
    page_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    created_by_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), index=True
    )

    pages: Mapped[list["Page"]] = relationship(
        back_populates="document", order_by="Page.position", cascade="all, delete-orphan"
    )
    tags: Mapped[list[Tag]] = relationship(secondary=document_tags)


class Page(TimestampMixin, Base):
    __tablename__ = "pages"
    __table_args__ = (
        Index("ix_pages_document_position", "document_id", "position"),
        # Mobil uygulama aynı sayfayı tekrar gönderirse ikinci kayıt oluşmaz.
        UniqueConstraint("document_id", "client_id", name="uq_pages_document_client"),
        Index(
            "ix_pages_search",
            text("to_tsvector('turkish'::regconfig, coalesce(search_text, ''))"),
            postgresql_using="gin",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    document_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("documents.id", ondelete="CASCADE"), nullable=False
    )
    position: Mapped[int] = mapped_column(Integer, nullable=False)
    # Uygulamanın ürettiği kimlik; tekrar yüklemelerde aynı sayfayı bulmak için.
    client_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    # Her düzenlemede artar; eski işlerin yeni ayarların üzerine yazmasını önler.
    revision: Mapped[int] = mapped_column(Integer, default=0, server_default="0", nullable=False)
    status: Mapped[PageStatus] = mapped_column(
        _enum(PageStatus, "page_status"), default=PageStatus.UPLOADED, nullable=False
    )
    filter: Mapped[PageFilter] = mapped_column(
        _enum(PageFilter, "page_filter"), default=PageFilter.COLOR, nullable=False
    )
    # Dosya yolları storage_dir'e göre görelidir.
    original_path: Mapped[str] = mapped_column(String(500), nullable=False)
    processed_path: Mapped[str | None] = mapped_column(String(500))
    thumbnail_path: Mapped[str | None] = mapped_column(String(500))
    # Belgenin dört köşesi: [[x, y], ...] (sol-üst, sağ-üst, sağ-alt, sol-alt)
    corners: Mapped[list | None] = mapped_column(JSON)
    rotation: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    # Köşeler bu boyutlara göredir (EXIF yönü uygulanmış orijinal).
    original_width: Mapped[int] = mapped_column(Integer, default=0, server_default="0", nullable=False)
    original_height: Mapped[int] = mapped_column(Integer, default=0, server_default="0", nullable=False)
    # İşlenmiş sayfanın boyutları.
    width: Mapped[int | None] = mapped_column(Integer)
    height: Mapped[int | None] = mapped_column(Integer)
    # Kitap modu
    split: Mapped[PageSplit] = mapped_column(
        _enum(PageSplit, "page_split"), default=PageSplit.NONE, server_default="none", nullable=False
    )
    split_at: Mapped[float | None] = mapped_column(Float)  # 0-1; boşsa cilt çizgisi otomatik bulunur
    dewarp: Mapped[bool] = mapped_column(default=False, server_default=sa_false(), nullable=False)

    # OCR
    ocr_status: Mapped[OcrStatus] = mapped_column(
        _enum(OcrStatus, "ocr_status"), default=OcrStatus.PENDING, server_default="pending", nullable=False
    )
    ocr_revision: Mapped[int | None] = mapped_column(Integer)  # OCR'ın yapıldığı sayfa revizyonu
    ocr_text: Mapped[str | None] = mapped_column(Text)
    ocr_confidence: Mapped[float | None] = mapped_column(Float)  # 0-100, kelime güveni ortalaması
    ocr_pdf_path: Mapped[str | None] = mapped_column(String(500))  # metin katmanlı tek sayfa PDF
    # Arama için normalleştirilmiş metin (Türkçe küçük harf + Türkçe karaktersiz hâli).
    search_text: Mapped[str | None] = mapped_column(Text)

    document: Mapped[Document] = relationship(back_populates="pages")


class Job(TimestampMixin, Base):
    __tablename__ = "jobs"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    type: Mapped[str] = mapped_column(String(50), nullable=False)
    status: Mapped[JobStatus] = mapped_column(
        _enum(JobStatus, "job_status"), default=JobStatus.QUEUED, nullable=False, index=True
    )
    progress: Mapped[int] = mapped_column(Integer, default=0, nullable=False)  # 0-100
    # Belge/sayfa silinse de iş geçmişi kalır (kimlik boşaltılır).
    document_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("documents.id", ondelete="SET NULL"), index=True
    )
    page_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("pages.id", ondelete="SET NULL"))
    created_by_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    params: Mapped[dict | None] = mapped_column(JSON)
    result: Mapped[dict | None] = mapped_column(JSON)
    error: Mapped[str | None] = mapped_column(Text)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class AppSetting(Base):
    """Yönetici tarafından değiştirilebilen uygulama ayarları (ad, renkler vb.)."""

    __tablename__ = "app_settings"

    key: Mapped[str] = mapped_column(String(60), primary_key=True)
    value: Mapped[dict | list | str | int | float | bool | None] = mapped_column(JSON)
