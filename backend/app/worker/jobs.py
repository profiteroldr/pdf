"""Arka plan işleri.

Her iş önce veritabanına bir `Job` kaydı olarak yazılır, sonra Redis kuyruğuna
yalnızca bu kaydın kimliği gönderilir. Böylece işin durumu (sırada, çalışıyor,
bitti, hata) API ve uygulamalar tarafından her zaman veritabanından okunabilir.

Yeni bir iş türü eklemek için: bir fonksiyon yazıp HANDLERS sözlüğüne ekleyin.
"""

import logging
import time
import uuid
from collections.abc import Callable
from datetime import UTC, datetime

from fastapi import HTTPException, status
from redis.exceptions import RedisError
from sqlalchemy.orm import Session

from app.db import SessionLocal
from app.models import Job, JobStatus
from app.queue import get_queue

log = logging.getLogger(__name__)

# Bir işin en fazla çalışma süresi (saniye). OCR gibi uzun işler kendi süresini verebilir.
DEFAULT_TIMEOUT = 600

Handler = Callable[[Session, Job], dict | None]


def _ping(db: Session, job: Job) -> dict:
    time.sleep(0.1)
    return {"message": "pong"}


def _process_page(db: Session, job: Job) -> dict:
    from app.processing import process_page

    return process_page(db, job)


def _ocr_page(db: Session, job: Job) -> dict:
    from app.processing import ocr_page

    return ocr_page(db, job)


def _export_document(db: Session, job: Job) -> dict:
    from app.processing import export_document

    return export_document(db, job)


def _backup(db: Session, job: Job) -> dict:
    from app.backup import create_backup

    return create_backup(db, job)


def _restore(db: Session, job: Job) -> dict:
    from app.backup import restore_backup

    return restore_backup(db, job)


HANDLERS: dict[str, Handler] = {
    "ping": _ping,
    "process_page": _process_page,
    "ocr_page": _ocr_page,
    "export_document": _export_document,
    "backup": _backup,
    "restore": _restore,
}


def _create_and_queue(db: Session, job_type: str, timeout: int, fields: dict) -> Job:
    if job_type not in HANDLERS:
        raise ValueError(f"Bilinmeyen iş türü: {job_type}")
    job = Job(type=job_type, **fields)
    db.add(job)
    db.commit()
    try:
        get_queue().enqueue(run_job, str(job.id), job_timeout=timeout, job_id=str(job.id))
    except RedisError:
        job.status = JobStatus.FAILED
        job.error = "Kuyruğa ulaşılamadı."
        db.commit()
        raise
    return job


def enqueue(db: Session, job_type: str, *, timeout: int = DEFAULT_TIMEOUT, **fields) -> Job:
    """API'den iş gönderir; kuyruk erişilemezse 503 döner."""
    try:
        return _create_and_queue(db, job_type, timeout, fields)
    except RedisError:
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE, "İş kuyruğuna şu an ulaşılamıyor."
        ) from None


def enqueue_from_worker(db: Session, job_type: str, *, timeout: int = DEFAULT_TIMEOUT, **fields) -> Job:
    """Bir işin içinden yeni iş gönderir (ör. sayfa işlendikten sonra OCR)."""
    return _create_and_queue(db, job_type, timeout, fields)


def run_job(job_id: str) -> None:
    """Worker tarafından çalıştırılır."""
    with SessionLocal() as db:
        job = db.get(Job, uuid.UUID(job_id))
        if job is None:
            log.warning("İş kaydı bulunamadı: %s", job_id)
            return
        job.status = JobStatus.RUNNING
        job.started_at = datetime.now(UTC)
        db.commit()

        try:
            result = HANDLERS[job.type](db, job)
        except Exception as exc:
            db.rollback()
            log.exception("İş başarısız: %s (%s)", job.id, job.type)
            job.status = JobStatus.FAILED
            job.error = str(exc)[:2000] or exc.__class__.__name__
            job.finished_at = datetime.now(UTC)
            db.commit()
            raise

        job = db.get(Job, uuid.UUID(job_id))
        if job is None:  # iş kaydı bu arada silinmiş (ör. tüm geçmiş temizlendi)
            return
        job.status = JobStatus.DONE
        job.progress = 100
        job.result = result
        job.finished_at = datetime.now(UTC)
        db.commit()
