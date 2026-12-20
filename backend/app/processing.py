"""Worker işleri: sayfa işleme, OCR ve dışa aktarma; belge durumu hesaplama."""

import io
import logging
import re
import uuid
from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import imaging, ocr, storage
from app.models import (
    Document,
    DocumentStatus,
    Job,
    OcrStatus,
    Page,
    PageSplit,
    PageStatus,
)
from app.textsearch import search_text

log = logging.getLogger(__name__)

PAGE_JOB_TIMEOUT = 180
OCR_JOB_TIMEOUT = 600
EXPORT_JOB_TIMEOUT = 3600
EXPORT_FORMATS = {"pdf", "docx", "txt"}


def refresh_document(db: Session, document_id: uuid.UUID) -> None:
    """Belgenin durumunu sayfalarının durumundan yeniden hesaplar.

    Birden fazla worker aynı belgenin sayfalarını aynı anda bitirebilir; satır
    kilidi (FOR UPDATE) sayesinde hesap sırayla yapılır.
    """
    doc = db.get(Document, document_id, with_for_update=True)
    if doc is None:
        return
    statuses = list(db.scalars(select(Page.status).where(Page.document_id == document_id)))
    doc.page_count = len(statuses)
    pending = {PageStatus.UPLOADED, PageStatus.PROCESSING}
    if not statuses:
        doc.status = DocumentStatus.DRAFT
    elif any(s in pending for s in statuses):
        doc.status = DocumentStatus.PROCESSING
    elif any(s == PageStatus.FAILED for s in statuses):
        doc.status = DocumentStatus.FAILED
    else:
        doc.status = DocumentStatus.READY
    db.commit()


def delete_page_files(db: Session, page: Page) -> None:
    """Sayfanın türetilmiş dosyalarını siler. Orijinal fotoğraf, kitap modunda diğer
    yarı sayfa da kullandığı için yalnızca başka sayfa kullanmıyorsa silinir.
    Sayfa kaydı silinip kaydedildikten (commit) sonra çağrılmalıdır."""
    storage.delete_tree(storage.page_dir(page.document_id, page.id))
    others = db.scalar(
        select(func.count()).select_from(Page).where(Page.original_path == page.original_path)
    )
    if not others:
        storage.delete(page.original_path)


# ---------------------------------------------------------------- sayfa işleme


def process_page(db: Session, job: Job) -> dict:
    from app.worker.jobs import enqueue_from_worker

    page = db.get(Page, job.page_id) if job.page_id else None
    if page is None:
        return {"skipped": "Sayfa silinmiş."}
    revision = (job.params or {}).get("revision")
    if revision != page.revision:
        # Bu iş kuyruktayken sayfa yeniden düzenlenmiş; yeni iş zaten sırada.
        return {"skipped": "Sayfa daha yeni bir ayarla yeniden işlenecek."}

    document_id = page.document_id
    try:
        img = imaging.decode(storage.read(page.original_path))
        h, w = img.shape[:2]
        found = True
        if page.corners is None:
            book = page.split != PageSplit.NONE or page.dewarp
            detection = imaging.detect_book(img) if book else imaging.detect_document(img)
            corners, found = detection.corners, detection.found
        else:
            corners = page.corners
        result = imaging.process(
            img,
            corners,
            page.filter.value,
            page.rotation,
            split=page.split.value,
            split_at=page.split_at,
            dewarp=page.dewarp,
        )

        base = storage.page_dir(document_id, page.id)
        processed_path = f"{base}/processed_r{revision}.{result.extension}"
        thumb_path = f"{base}/thumb_r{revision}.jpg"
        storage.write(processed_path, result.image)
        storage.write(thumb_path, result.thumbnail)
    except Exception:
        db.rollback()
        page = db.get(Page, job.page_id)
        if page is not None and page.revision == revision:
            page.status = PageStatus.FAILED
            db.commit()
            refresh_document(db, document_id)
        raise

    # Dosyalar yazılırken sayfa düzenlenmiş olabilir; kilitleyip tekrar kontrol et.
    page = db.get(Page, job.page_id, with_for_update=True)
    if page is None or page.revision != revision:
        db.rollback()
        storage.delete(processed_path)
        storage.delete(thumb_path)
        return {"skipped": "Sayfa işlem sırasında değişti."}

    old = (page.processed_path, page.thumbnail_path)
    page.corners = corners
    page.processed_path = processed_path
    page.thumbnail_path = thumb_path
    page.width, page.height = result.width, result.height
    page.original_width, page.original_height = w, h
    if result.split_at is not None:
        page.split_at = result.split_at
    page.status = PageStatus.READY if found else PageStatus.NEEDS_REVIEW
    page.ocr_status = OcrStatus.PENDING
    db.commit()
    for path in old:
        if path and path not in (processed_path, thumb_path):
            storage.delete(path)

    refresh_document(db, document_id)
    enqueue_from_worker(
        db, "ocr_page", timeout=OCR_JOB_TIMEOUT, document_id=document_id, page_id=page.id,
        created_by_id=job.created_by_id, params={"revision": revision},
    )
    return {
        "page_id": str(page.id),
        "edge_found": found,
        "width": result.width,
        "height": result.height,
    }


# ---------------------------------------------------------------- OCR


def _run_ocr(db: Session, page: Page, lang: str) -> None:
    """Sayfanın güncel görselinde OCR yapar ve sonucu kaydeder (sayfa kilitli değilken)."""
    revision = page.revision
    data = storage.read(page.processed_path)
    suffix = page.processed_path.rsplit(".", 1)[-1]
    result = ocr.recognize(data, suffix, lang, ocr.dpi_for(page.width or 0, page.height or 0))
    pdf_path = f"{storage.page_dir(page.document_id, page.id)}/ocr_r{revision}.pdf"
    storage.write(pdf_path, result.pdf)

    locked = db.get(Page, page.id, with_for_update=True)
    if locked is None or locked.revision != revision:
        db.rollback()
        storage.delete(pdf_path)
        return
    old = locked.ocr_pdf_path
    locked.ocr_text = result.text
    locked.search_text = search_text(result.text)
    locked.ocr_confidence = result.confidence
    locked.ocr_pdf_path = pdf_path
    locked.ocr_revision = revision
    locked.ocr_status = OcrStatus.DONE
    db.commit()
    if old and old != pdf_path:
        storage.delete(old)


def ocr_is_current(page: Page) -> bool:
    return (
        page.ocr_status == OcrStatus.DONE
        and page.ocr_revision == page.revision
        and storage.exists(page.ocr_pdf_path)
    )


def ocr_page(db: Session, job: Job) -> dict:
    page = db.get(Page, job.page_id) if job.page_id else None
    if page is None:
        return {"skipped": "Sayfa silinmiş."}
    revision = (job.params or {}).get("revision")
    if revision != page.revision or page.processed_path is None:
        return {"skipped": "Sayfa daha yeni bir ayarla yeniden işlenecek."}
    if ocr_is_current(page):
        return {"skipped": "OCR zaten güncel."}

    page.ocr_status = OcrStatus.PROCESSING
    db.commit()
    try:
        _run_ocr(db, page, page.document.ocr_language)
    except Exception:
        db.rollback()
        page = db.get(Page, job.page_id)
        if page is not None and page.revision == revision:
            page.ocr_status = OcrStatus.FAILED
            db.commit()
        raise
    db.refresh(page)
    return {"page_id": str(page.id), "confidence": page.ocr_confidence, "characters": len(page.ocr_text or "")}


# ---------------------------------------------------------------- dışa aktarma


def safe_filename(title: str) -> str:
    name = re.sub(r"[^\w\s.-]", "", title, flags=re.UNICODE).strip()
    name = re.sub(r"\s+", " ", name)[:120].strip(" .")
    return name or "belge"


def _export_pdf(doc: Document, pages: list[Page]) -> bytes:
    from pypdf import PdfReader, PdfWriter

    writer = PdfWriter()
    for page in pages:
        writer.append(PdfReader(io.BytesIO(storage.read(page.ocr_pdf_path))))
    writer.add_metadata({"/Title": doc.title, "/Producer": "Kitap Tarama", "/Creator": "Kitap Tarama"})
    buf = io.BytesIO()
    writer.write(buf)
    return buf.getvalue()


def _export_docx(doc: Document, pages: list[Page], include_images: bool) -> bytes:
    from docx import Document as Docx
    from docx.enum.text import WD_BREAK
    from docx.shared import Cm, Pt

    d = Docx()
    style = d.styles["Normal"]
    style.font.name = "Calibri"
    style.font.size = Pt(11)
    section = d.sections[0]
    section.page_width, section.page_height = Cm(21), Cm(29.7)
    for side in ("left_margin", "right_margin", "top_margin", "bottom_margin"):
        setattr(section, side, Cm(2))
    d.core_properties.title = doc.title
    d.add_heading(doc.title, level=1)

    for i, page in enumerate(pages):
        if i:
            d.add_paragraph().add_run().add_break(WD_BREAK.PAGE)
        if include_images:
            img = imaging.decode(storage.read(page.processed_path))
            d.add_picture(io.BytesIO(imaging.encode_jpeg(imaging.resize_max(img, 1800), 85)), width=Cm(17))
        text = (page.ocr_text or "").strip()
        for block in re.split(r"\n\s*\n", text):
            block = " ".join(line.strip() for line in block.splitlines() if line.strip())
            if block:
                d.add_paragraph(block)
    buf = io.BytesIO()
    d.save(buf)
    return buf.getvalue()


def _export_txt(pages: list[Page]) -> bytes:
    parts = [f"=== Sayfa {i} ===\n\n{(p.ocr_text or '').strip()}\n" for i, p in enumerate(pages, 1)]
    return "\n".join(parts).encode("utf-8")


def export_document(db: Session, job: Job) -> dict:
    params = job.params or {}
    fmt = params.get("format")
    if fmt not in EXPORT_FORMATS:
        raise ValueError("Geçersiz biçim.")
    doc = db.get(Document, job.document_id) if job.document_id else None
    if doc is None:
        return {"skipped": "Belge silinmiş."}

    pages = [p for p in doc.pages if p.processed_path and p.status in (PageStatus.READY, PageStatus.NEEDS_REVIEW)]
    skipped = doc.page_count - len(pages)
    if not pages:
        raise ValueError("Dışa aktarılacak hazır sayfa yok.")

    # Metin gereken her biçim için eksik OCR'ları şimdi tamamla.
    for i, page in enumerate(pages):
        if not ocr_is_current(page):
            _run_ocr(db, page, doc.ocr_language)
            db.refresh(page)
            if not ocr_is_current(page):
                raise RuntimeError("Sayfa dışa aktarma sırasında değişti; lütfen tekrar deneyin.")
        job.progress = int(80 * (i + 1) / len(pages))
        db.commit()

    if fmt == "pdf":
        data, mime = _export_pdf(doc, pages), "application/pdf"
    elif fmt == "docx":
        data = _export_docx(doc, pages, bool(params.get("include_images")))
        mime = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    else:
        data, mime = _export_txt(pages), "text/plain; charset=utf-8"

    path = f"{storage.document_dir(doc.id)}/exports/{job.id}.{fmt}"
    storage.write(path, data)
    return {
        "path": path,
        "filename": f"{safe_filename(doc.title)}.{fmt}",
        "media_type": mime,
        "size": len(data),
        "pages": len(pages),
        "skipped_pages": skipped,
        "created_at": datetime.now(UTC).isoformat(),
    }
