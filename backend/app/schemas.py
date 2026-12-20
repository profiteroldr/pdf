"""API giriş/çıkış şemaları."""

import uuid
from datetime import datetime
from typing import Annotated

from pydantic import AfterValidator, BaseModel, ConfigDict, EmailStr, Field

from app.models import JobStatus, Role

PASSWORD_FIELD = Field(min_length=10, max_length=128)

# E-posta her zaman küçük harfle saklanır ve karşılaştırılır.
Email = Annotated[EmailStr, AfterValidator(lambda v: v.strip().lower())]


class LoginIn(BaseModel):
    email: Email
    password: str = Field(max_length=128)


class SetupStatus(BaseModel):
    needed: bool


class SetupIn(BaseModel):
    email: Email
    full_name: str = Field(min_length=1, max_length=120)
    password: str = PASSWORD_FIELD


class RefreshIn(BaseModel):
    refresh_token: str


class TokenOut(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    expires_in: int  # saniye


class ChangePasswordIn(BaseModel):
    current_password: str = Field(max_length=128)
    new_password: str = PASSWORD_FIELD


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    email: str
    full_name: str
    role: Role
    is_active: bool
    created_at: datetime
    last_login_at: datetime | None


class UserCreate(BaseModel):
    email: Email
    full_name: str = Field(min_length=1, max_length=120)
    password: str = PASSWORD_FIELD
    role: Role = Role.MEMBER


class UserUpdate(BaseModel):
    full_name: str | None = Field(default=None, min_length=1, max_length=120)
    role: Role | None = None
    is_active: bool | None = None
    password: str | None = Field(default=None, min_length=10, max_length=128)


class JobOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    type: str
    status: JobStatus
    progress: int
    result: dict | None
    error: str | None
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None


class HealthOut(BaseModel):
    status: str
    database: bool
    queue: bool
    version: str


# ---------------------------------------------------------------- belgeler ve sayfalar

import re  # noqa: E402

from pydantic import field_validator  # noqa: E402

from app.models import (  # noqa: E402
    DocumentKind,
    DocumentStatus,
    OcrStatus,
    PageFilter,
    PageSplit,
    PageStatus,
)

HEX_COLOR = re.compile(r"^#[0-9A-Fa-f]{6}$")


def _hex(v: str | None) -> str | None:
    if v is not None and not HEX_COLOR.match(v):
        raise ValueError("Renk #RRGGBB biçiminde olmalıdır.")
    return v.upper() if v else v


def _lang(v: str | None) -> str | None:
    if v is None:
        return v
    from app.ocr import validate_language

    return validate_language(v)


class TagOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    color: str


class TagIn(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    color: str = "#6B7280"

    _c = field_validator("color")(classmethod(lambda cls, v: _hex(v)))


class TagUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=60)
    color: str | None = None

    _c = field_validator("color")(classmethod(lambda cls, v: _hex(v)))


class FolderOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    parent_id: uuid.UUID | None
    document_count: int = 0


class FolderIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    parent_id: uuid.UUID | None = None


class FolderUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    parent_id: uuid.UUID | None = None


class DocumentCreate(BaseModel):
    # Mobil uygulama çevrim dışıyken kimliği kendisi üretir; aynı kimlik tekrar
    # gönderilirse yeni belge açılmaz.
    id: uuid.UUID | None = None
    title: str = Field(min_length=1, max_length=300)
    kind: DocumentKind = DocumentKind.DOCUMENT
    folder_id: uuid.UUID | None = None
    ocr_language: str = "tur"

    _l = field_validator("ocr_language")(classmethod(lambda cls, v: _lang(v)))


class DocumentUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=300)
    kind: DocumentKind | None = None
    folder_id: uuid.UUID | None = None
    ocr_language: str | None = None

    _l = field_validator("ocr_language")(classmethod(lambda cls, v: _lang(v)))


class PageOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    document_id: uuid.UUID
    client_id: uuid.UUID | None
    position: int
    status: PageStatus
    filter: PageFilter
    rotation: int
    revision: int
    corners: list[list[float]] | None
    split: PageSplit
    split_at: float | None
    dewarp: bool
    original_width: int
    original_height: int
    width: int | None
    height: int | None
    ocr_status: OcrStatus
    ocr_confidence: float | None
    created_at: datetime
    updated_at: datetime


class PageText(BaseModel):
    page_id: uuid.UUID
    status: OcrStatus
    text: str | None
    confidence: float | None


class DocumentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    title: str
    kind: DocumentKind
    status: DocumentStatus
    folder_id: uuid.UUID | None
    ocr_language: str
    page_count: int
    created_by_id: uuid.UUID | None
    created_at: datetime
    updated_at: datetime
    tags: list[TagOut] = []
    cover_page_id: uuid.UUID | None = None


class DocumentDetail(DocumentOut):
    pages: list[PageOut]


class DocumentList(BaseModel):
    items: list[DocumentOut]
    total: int


class PageUploadOut(BaseModel):
    page: PageOut
    pages: list[PageOut] = []  # kitap modunda çift sayfa: sol ve sağ
    job_id: uuid.UUID | None  # tekrar yüklemede (aynı client_id) None
    duplicate: bool = False


class PageUpdate(BaseModel):
    corners: list[list[float]] | None = Field(default=None, description="4 köşe [[x,y],...]")
    auto_detect: bool = Field(default=False, description="Köşeleri yeniden otomatik bul")
    filter: PageFilter | None = None
    rotation: int | None = Field(default=None, description="0, 90, 180 veya 270")
    split_at: float | None = Field(default=None, ge=0.2, le=0.8, description="Cilt çizgisi (0-1); null: otomatik")
    dewarp: bool | None = None


class PageEditOut(BaseModel):
    page: PageOut
    job_id: uuid.UUID


class PageOrder(BaseModel):
    page_ids: list[uuid.UUID]


class DocumentTags(BaseModel):
    tag_ids: list[uuid.UUID]


class ExportIn(BaseModel):
    format: str = Field(pattern="^(pdf|docx|txt)$")
    include_images: bool = False


class SearchHit(BaseModel):
    page_id: uuid.UUID
    position: int
    snippet: str


class SearchResult(BaseModel):
    document: DocumentOut
    hits: list[SearchHit]
    title_match: bool


class SearchOut(BaseModel):
    items: list[SearchResult]
    total: int


class MediaToken(BaseModel):
    token: str
    expires_in: int


class SettingsOut(BaseModel):
    app_name: str
    primary_color: str
    ocr_languages: list[str] = []


class SettingsUpdate(BaseModel):
    app_name: str | None = Field(default=None, min_length=1, max_length=60)
    primary_color: str | None = None

    _c = field_validator("primary_color")(classmethod(lambda cls, v: _hex(v)))
