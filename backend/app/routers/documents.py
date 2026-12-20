"""Belgeler, sayfalar ve dışa aktarma."""

import uuid
from typing import Annotated, Literal

from fastapi import (
    APIRouter,
    File,
    Form,
    HTTPException,
    Query,
    Response,
    UploadFile,
    status,
)
from fastapi.responses import FileResponse
from sqlalchemy import exists, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import selectinload

from app import imaging, storage
from app.config import get_settings
from app.deps import DB, CurrentUser, MediaUser
from app.models import (
    Document,
    DocumentKind,
    DocumentStatus,
    Folder,
    Job,
    JobStatus,
    OcrStatus,
    Page,
    PageSplit,
    PageStatus,
    Role,
    Tag,
    User,
)
from app.processing import (
    EXPORT_JOB_TIMEOUT,
    OCR_JOB_TIMEOUT,
    PAGE_JOB_TIMEOUT,
    delete_page_files,
    refresh_document,
)
from app.schemas import (
    DocumentCreate,
    DocumentDetail,
    DocumentList,
    DocumentOut,
    DocumentTags,
    DocumentUpdate,
    ExportIn,
    JobOut,
    PageEditOut,
    PageOrder,
    PageOut,
    PageText,
    PageUpdate,
    PageUploadOut,
)
from app.textsearch import ascii_fold, prefix_query, tr_lower
from app.worker.jobs import enqueue

router = APIRouter(tags=["Belgeler"])

NOT_FOUND_DOC = HTTPException(status.HTTP_404_NOT_FOUND, "Belge bulunamadı.")
NOT_FOUND_PAGE = HTTPException(status.HTTP_404_NOT_FOUND, "Sayfa bulunamadı.")
ROTATIONS = {0, 90, 180, 270}


# ---------------------------------------------------------------- yardımcılar


def _get_document(db: DB, document_id: uuid.UUID, lock: bool = False) -> Document:
    doc = db.get(Document, document_id, with_for_update=lock)
    if doc is None:
        raise NOT_FOUND_DOC
    return doc


def _get_page(db: DB, page_id: uuid.UUID, lock: bool = False) -> Page:
    page = db.get(Page, page_id, with_for_update=lock)
    if page is None:
        raise NOT_FOUND_PAGE
    return page


def _check_folder(db: DB, folder_id: uuid.UUID | None) -> None:
    if folder_id is not None and db.get(Folder, folder_id) is None:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Klasör bulunamadı.")


def _can_delete(user: User, doc: Document) -> bool:
    return user.role == Role.ADMIN or doc.created_by_id == user.id


def _enqueue_page(db: DB, page: Page, user: User):
    return enqueue(
        db,
        "process_page",
        timeout=PAGE_JOB_TIMEOUT,
        document_id=page.document_id,
        page_id=page.id,
        created_by_id=user.id,
        params={"revision": page.revision},
    )


def _read_upload(file: UploadFile) -> bytes:
    limit = get_settings().max_upload_mb * 1024 * 1024
    chunks, size = [], 0
    while chunk := file.file.read(1024 * 1024):
        size += len(chunk)
        if size > limit:
            raise HTTPException(
                status.HTTP_413_CONTENT_TOO_LARGE,
                f"Dosya en fazla {get_settings().max_upload_mb} MB olabilir.",
            )
        chunks.append(chunk)
    if not size:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Dosya boş.")
    return b"".join(chunks)


def _with_covers(db: DB, docs: list[Document]) -> list[DocumentOut]:
    """Liste görünümü için her belgenin ilk sayfasının kimliğini ekler."""
    ids = [d.id for d in docs]
    covers = dict(
        db.execute(select(Page.document_id, Page.id).where(Page.document_id.in_(ids), Page.position == 1)).all()
    ) if ids else {}
    out = []
    for d in docs:
        item = DocumentOut.model_validate(d)
        item.cover_page_id = covers.get(d.id)
        out.append(item)
    return out


def text_match_clause(q: str):
    """Sayfa metninde Türkçe tam metin araması (kök bulma dahil) ve Türkçe karaktersiz yazım."""
    low = tr_lower(q)
    folded = ascii_fold(low)
    vector = func.to_tsvector("turkish", func.coalesce(Page.search_text, ""))
    query = func.websearch_to_tsquery("turkish", low)
    variants = [low] if folded == low else [low, folded]
    if folded != low:
        query = query.op("||")(func.websearch_to_tsquery("turkish", folded))
    for v in variants:
        prefix = prefix_query(v)
        if prefix:
            query = query.op("||")(func.to_tsquery("simple", prefix))
    return vector.op("@@")(query), query


def _like(q: str) -> str:
    escaped = q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


# ---------------------------------------------------------------- belgeler


@router.post(
    "/documents",
    response_model=DocumentOut,
    status_code=status.HTTP_201_CREATED,
    responses={200: {"description": "Bu kimlikle belge zaten var"}},
)
def create_document(data: DocumentCreate, user: CurrentUser, db: DB, response: Response) -> DocumentOut:
    if data.id is not None:
        existing = db.get(Document, data.id)
        if existing is not None:
            if existing.created_by_id != user.id and user.role != Role.ADMIN:
                raise HTTPException(status.HTTP_409_CONFLICT, "Bu kimlik başka bir belgeye ait.")
            response.status_code = status.HTTP_200_OK
            return _with_covers(db, [existing])[0]
    _check_folder(db, data.folder_id)
    doc = Document(
        title=data.title.strip(),
        kind=data.kind,
        folder_id=data.folder_id,
        ocr_language=data.ocr_language,
        created_by_id=user.id,
    )
    if data.id is not None:
        doc.id = data.id
    db.add(doc)
    try:
        db.commit()
    except IntegrityError:  # aynı kimlikle eşzamanlı iki istek
        db.rollback()
        response.status_code = status.HTTP_200_OK
        return _with_covers(db, [_get_document(db, data.id)])[0]
    return _with_covers(db, [doc])[0]


@router.get("/documents", response_model=DocumentList)
def list_documents(
    _: CurrentUser,
    db: DB,
    folder_id: uuid.UUID | None = None,
    unfiled: Annotated[bool, Query(description="Yalnızca klasörsüz belgeler")] = False,
    tag_id: uuid.UUID | None = None,
    kind: DocumentKind | None = None,
    status_: Annotated[DocumentStatus | None, Query(alias="status")] = None,
    q: Annotated[str | None, Query(max_length=200, description="Başlıkta ve sayfa metninde ara")] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> DocumentList:
    stmt = select(Document)
    if folder_id is not None:
        stmt = stmt.where(Document.folder_id == folder_id)
    elif unfiled:
        stmt = stmt.where(Document.folder_id.is_(None))
    if tag_id is not None:
        stmt = stmt.where(Document.tags.any(Tag.id == tag_id))
    if kind is not None:
        stmt = stmt.where(Document.kind == kind)
    if status_ is not None:
        stmt = stmt.where(Document.status == status_)
    if q and q.strip():
        match, _query = text_match_clause(q.strip())
        stmt = stmt.where(
            or_(
                Document.title.ilike(_like(q.strip()), escape="\\"),
                exists().where(Page.document_id == Document.id, match),
            )
        )
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    docs = list(
        db.scalars(
            stmt.options(selectinload(Document.tags))
            .order_by(Document.updated_at.desc())
            .limit(limit)
            .offset(offset)
        )
    )
    return DocumentList(items=_with_covers(db, docs), total=total)


@router.get("/documents/{document_id}", response_model=DocumentDetail)
def get_document(document_id: uuid.UUID, _: CurrentUser, db: DB) -> DocumentDetail:
    doc = db.scalar(
        select(Document)
        .where(Document.id == document_id)
        .options(selectinload(Document.pages), selectinload(Document.tags))
    )
    if doc is None:
        raise NOT_FOUND_DOC
    out = DocumentDetail.model_validate(doc)
    out.cover_page_id = doc.pages[0].id if doc.pages else None
    return out


@router.patch("/documents/{document_id}", response_model=DocumentOut)
def update_document(document_id: uuid.UUID, data: DocumentUpdate, _: CurrentUser, db: DB) -> DocumentOut:
    doc = _get_document(db, document_id)
    fields = data.model_fields_set
    if data.title is not None:
        doc.title = data.title.strip()
    if data.kind is not None:
        doc.kind = data.kind
    if data.ocr_language is not None:
        doc.ocr_language = data.ocr_language
    if "folder_id" in fields:  # null gönderilirse klasörden çıkarılır
        _check_folder(db, data.folder_id)
        doc.folder_id = data.folder_id
    db.commit()
    return _with_covers(db, [doc])[0]


@router.put("/documents/{document_id}/tags", response_model=DocumentOut)
def set_document_tags(document_id: uuid.UUID, data: DocumentTags, _: CurrentUser, db: DB) -> DocumentOut:
    doc = _get_document(db, document_id)
    tags = list(db.scalars(select(Tag).where(Tag.id.in_(set(data.tag_ids))))) if data.tag_ids else []
    if len(tags) != len(set(data.tag_ids)):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Etiketlerden biri bulunamadı.")
    doc.tags = tags
    db.commit()
    return _with_covers(db, [doc])[0]


@router.delete("/documents/{document_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_document(document_id: uuid.UUID, user: CurrentUser, db: DB) -> Response:
    doc = _get_document(db, document_id)
    if not _can_delete(user, doc):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Belgeyi yalnızca oluşturan kişi veya yönetici silebilir.")
    db.delete(doc)
    db.commit()
    storage.delete_tree(storage.document_dir(document_id))
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/documents/{document_id}/reocr", response_model=list[JobOut], status_code=status.HTTP_202_ACCEPTED)
def reocr_document(document_id: uuid.UUID, user: CurrentUser, db: DB) -> list[Job]:
    """Tüm sayfaların metnini yeniden tanır (ör. OCR dili değiştirildikten sonra)."""
    doc = _get_document(db, document_id)
    jobs = []
    for page in doc.pages:
        if page.processed_path is None:
            continue
        page.ocr_status = OcrStatus.PENDING
        page.ocr_revision = None
        db.commit()
        jobs.append(
            enqueue(db, "ocr_page", timeout=OCR_JOB_TIMEOUT, document_id=doc.id, page_id=page.id,
                    created_by_id=user.id, params={"revision": page.revision})
        )
    return jobs


@router.post("/documents/{document_id}/export", response_model=JobOut, status_code=status.HTTP_202_ACCEPTED)
def export_document(document_id: uuid.UUID, data: ExportIn, user: CurrentUser, db: DB) -> Job:
    """PDF (aranabilir), DOCX veya TXT üretir. İş bitince /jobs/{id}/download ile indirilir."""
    doc = _get_document(db, document_id)
    if not doc.page_count:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Belgede sayfa yok.")
    return enqueue(
        db, "export_document", timeout=EXPORT_JOB_TIMEOUT, document_id=doc.id, created_by_id=user.id,
        params={"format": data.format, "include_images": data.include_images},
    )


# ---------------------------------------------------------------- sayfa yükleme


@router.post(
    "/documents/{document_id}/pages",
    response_model=PageUploadOut,
    status_code=status.HTTP_201_CREATED,
    responses={200: {"description": "Bu client_id ile sayfa zaten yüklenmiş"}},
)
def upload_page(
    document_id: uuid.UUID,
    user: CurrentUser,
    db: DB,
    response: Response,
    file: Annotated[UploadFile, File(description="JPEG, PNG, WEBP veya HEIC")],
    client_id: Annotated[uuid.UUID | None, Form(description="Uygulamanın ürettiği sayfa kimliği")] = None,
    spread: Annotated[bool | None, Form(description="Çift sayfa (açık kitap) fotoğrafı")] = None,
) -> PageUploadOut:
    """Sayfa fotoğrafı yükler ve işleme kuyruğuna ekler.

    `client_id` gönderilirse aynı fotoğraf ikinci kez yüklendiğinde yeni kayıt açılmaz;
    mobil uygulama bağlantı koptuğunda güvenle tekrar deneyebilir.

    Kitap türündeki belgelerde fotoğraf varsayılan olarak çift sayfa kabul edilir
    (`spread`): sol ve sağ olmak üzere iki sayfa oluşturulur, kıvrım düzeltmesi açıktır.
    """
    doc = _get_document(db, document_id)
    is_spread = spread if spread is not None else doc.kind == DocumentKind.BOOK

    if client_id is not None:
        existing = _pages_for_client(db, document_id, client_id)
        if existing:
            return _duplicate(db, existing, user, response)

    data = _read_upload(file)
    try:
        img = imaging.load_image(data)
    except imaging.ImageError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from None
    height, width = img.shape[:2]

    upload_id = uuid.uuid4()
    original_path = f"{storage.document_dir(document_id)}/originals/{upload_id}.jpg"
    # EXIF yönü uygulanmış, standart JPEG olarak saklanır (HEIC dahil).
    storage.write(original_path, imaging.encode_jpeg(img, 95))
    del img

    sides = [PageSplit.LEFT, PageSplit.RIGHT] if is_spread else [PageSplit.NONE]
    pages: list[Page] = []
    try:
        doc = _get_document(db, document_id, lock=True)  # sıra numarası çakışmasın
        position = db.scalar(select(func.max(Page.position)).where(Page.document_id == doc.id)) or 0
        for i, side in enumerate(sides):
            position += 1
            page = Page(
                id=upload_id if i == 0 else uuid.uuid4(),
                document_id=doc.id,
                client_id=_side_client_id(client_id, i),
                position=position,
                status=PageStatus.PROCESSING,
                original_path=original_path,
                original_width=width,
                original_height=height,
                split=side,
                dewarp=is_spread,
            )
            db.add(page)
            pages.append(page)
        doc.page_count = position
        doc.status = DocumentStatus.PROCESSING
        db.commit()
    except IntegrityError:
        # Aynı client_id ile eşzamanlı iki yükleme: ilki kazandı.
        db.rollback()
        storage.delete(original_path)
        existing = _pages_for_client(db, document_id, client_id) if client_id else []
        if not existing:
            raise
        return _duplicate(db, existing, user, response)
    except BaseException:
        db.rollback()
        storage.delete(original_path)
        raise

    jobs = [_enqueue_page(db, page, user) for page in pages]
    out = [PageOut.model_validate(p) for p in pages]
    return PageUploadOut(page=out[0], pages=out, job_id=jobs[0].id)


def _side_client_id(client_id: uuid.UUID | None, index: int) -> uuid.UUID | None:
    if client_id is None or index == 0:
        return client_id
    return uuid.uuid5(client_id, "sag-sayfa")


def _pages_for_client(db: DB, document_id: uuid.UUID, client_id: uuid.UUID) -> list[Page]:
    ids = [client_id, uuid.uuid5(client_id, "sag-sayfa")]
    pages = db.scalars(
        select(Page).where(Page.document_id == document_id, Page.client_id.in_(ids)).order_by(Page.position)
    )
    return list(pages)


def _duplicate(db: DB, pages: list[Page], user: User, response: Response) -> PageUploadOut:
    response.status_code = status.HTTP_200_OK
    job_id = None
    for page in pages:
        if page.status == PageStatus.FAILED:  # önceki deneme başarısızsa yeniden işle
            page.status = PageStatus.PROCESSING
            db.commit()
            job = _enqueue_page(db, page, user)
            job_id = job_id or job.id
    if job_id:
        refresh_document(db, pages[0].document_id)
    out = [PageOut.model_validate(p) for p in pages]
    return PageUploadOut(page=out[0], pages=out, job_id=job_id, duplicate=True)


# ---------------------------------------------------------------- sayfalar


@router.put("/documents/{document_id}/pages/order", response_model=list[PageOut])
def reorder_pages(document_id: uuid.UUID, data: PageOrder, _: CurrentUser, db: DB) -> list[Page]:
    doc = _get_document(db, document_id, lock=True)
    pages = {p.id: p for p in db.scalars(select(Page).where(Page.document_id == doc.id))}
    if len(data.page_ids) != len(set(data.page_ids)) or set(data.page_ids) != set(pages):
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST, "Sıralama belgenin tüm sayfalarını birer kez içermelidir."
        )
    for i, pid in enumerate(data.page_ids, start=1):
        pages[pid].position = i
    doc.updated_at = func.now()
    db.commit()
    return [pages[pid] for pid in data.page_ids]


@router.get("/pages/{page_id}", response_model=PageOut)
def get_page(page_id: uuid.UUID, _: CurrentUser, db: DB) -> Page:
    return _get_page(db, page_id)


@router.get("/pages/{page_id}/text", response_model=PageText)
def get_page_text(page_id: uuid.UUID, _: CurrentUser, db: DB) -> PageText:
    page = _get_page(db, page_id)
    return PageText(page_id=page.id, status=page.ocr_status, text=page.ocr_text, confidence=page.ocr_confidence)


@router.patch("/pages/{page_id}", response_model=PageEditOut)
def update_page(page_id: uuid.UUID, data: PageUpdate, user: CurrentUser, db: DB) -> PageEditOut:
    """Köşe, filtre, döndürme veya kitap ayarlarını değiştirir ve sayfayı yeniden işler.

    Köşeler orijinal fotoğrafın piksel koordinatlarıdır (döndürme öncesi).
    """
    fields = data.model_fields_set
    if data.corners is not None and data.auto_detect:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "corners ve auto_detect birlikte gönderilemez.")
    if data.rotation is not None and data.rotation not in ROTATIONS:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Döndürme 0, 90, 180 veya 270 olmalıdır.")
    changes = {"corners", "filter", "rotation", "split_at", "dewarp"} & {
        f for f in fields if f == "split_at" or getattr(data, f) is not None
    }
    if not changes and not data.auto_detect:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Değiştirilecek bir alan gönderin.")

    page = _get_page(db, page_id, lock=True)
    if data.corners is not None:
        try:
            page.corners = imaging.validate_corners(data.corners, page.original_width, page.original_height)
        except imaging.ImageError as exc:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from None
    if data.auto_detect:
        page.corners = None
    if data.filter is not None:
        page.filter = data.filter
    if data.rotation is not None:
        page.rotation = data.rotation
    if "split_at" in fields:
        if page.split == PageSplit.NONE and data.split_at is not None:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "Bu sayfa çift sayfa değil.")
        page.split_at = data.split_at
    if data.dewarp is not None:
        page.dewarp = data.dewarp
    page.revision += 1
    page.status = PageStatus.PROCESSING
    page.ocr_status = OcrStatus.PENDING

    # Kitap modunda sol ve sağ sayfa aynı fotoğraftan gelir: köşeler ve cilt çizgisi ortaktır.
    sibling = None
    if page.split != PageSplit.NONE and (data.corners is not None or data.auto_detect or "split_at" in fields):
        sibling = db.scalar(
            select(Page)
            .where(
                Page.document_id == page.document_id,
                Page.original_path == page.original_path,
                Page.id != page.id,
            )
            .with_for_update()
        )
        if sibling is not None:
            sibling.corners = page.corners
            sibling.split_at = page.split_at
            sibling.revision += 1
            sibling.status = PageStatus.PROCESSING
            sibling.ocr_status = OcrStatus.PENDING
    db.commit()
    refresh_document(db, page.document_id)

    job = _enqueue_page(db, page, user)
    if sibling is not None:
        _enqueue_page(db, sibling, user)
    return PageEditOut(page=PageOut.model_validate(page), job_id=job.id)


@router.delete("/pages/{page_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_page(page_id: uuid.UUID, user: CurrentUser, db: DB) -> Response:
    page = _get_page(db, page_id)
    doc = _get_document(db, page.document_id, lock=True)
    if not _can_delete(user, doc):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Sayfayı yalnızca belgeyi oluşturan kişi veya yönetici silebilir.")
    db.delete(page)
    db.flush()
    remaining = db.scalars(select(Page).where(Page.document_id == doc.id).order_by(Page.position))
    for i, p in enumerate(remaining, start=1):
        p.position = i
    db.commit()
    delete_page_files(db, page)  # kayıt silindikten sonra: orijinali başka sayfa kullanıyor mu?
    refresh_document(db, doc.id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/pages/{page_id}/image/{variant}")
def page_image(
    page_id: uuid.UUID,
    variant: Literal["original", "processed", "thumbnail"],
    _: MediaUser,
    db: DB,
) -> FileResponse:
    page = _get_page(db, page_id)
    rel = {
        "original": page.original_path,
        "processed": page.processed_path,
        "thumbnail": page.thumbnail_path,
    }[variant]
    if not storage.exists(rel):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Görsel henüz hazır değil.")
    path = storage.absolute(rel)
    media = "image/png" if path.suffix == ".png" else "image/jpeg"
    # İçerik düzenlemeyle değişebilir: tarayıcı her seferinde ETag ile doğrular.
    return FileResponse(path, media_type=media, headers={"Cache-Control": "private, no-cache"})


@router.get("/jobs/{job_id}/download")
def download_export(job_id: uuid.UUID, _: MediaUser, db: DB) -> FileResponse:
    job = db.get(Job, job_id)
    if job is None or job.type != "export_document":
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Dışa aktarma bulunamadı.")
    if job.status != JobStatus.DONE or not job.result or "path" not in job.result:
        raise HTTPException(status.HTTP_409_CONFLICT, "Dosya henüz hazır değil.")
    if not storage.exists(job.result["path"]):
        raise HTTPException(status.HTTP_410_GONE, "Dosyanın süresi dolmuş; lütfen yeniden oluşturun.")
    return FileResponse(
        storage.absolute(job.result["path"]),
        media_type=job.result.get("media_type", "application/octet-stream"),
        headers={"Content-Disposition": content_disposition(job.result.get("filename", "belge"))},
    )


def content_disposition(filename: str) -> str:
    """Türkçe karakterli dosya adı: eski tarayıcılar için ASCII, yeniler için UTF-8 ad."""
    from urllib.parse import quote

    fallback = ascii_fold(tr_lower(filename)) if filename else "belge"
    fallback = "".join(c if c.isascii() and c not in '"\\' else "_" for c in fallback)
    # Büyük harfleri korumak için yalnızca Türkçe harfleri dönüştür
    fallback = "".join(
        f if not o.isupper() else f.upper() for f, o in zip(fallback, filename, strict=True)
    ) if len(fallback) == len(filename) else fallback
    return f"attachment; filename=\"{fallback}\"; filename*=UTF-8''{quote(filename)}"
