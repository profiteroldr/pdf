"""Sağlık kontrolü ve iş durumu."""

import uuid

from fastapi import APIRouter, HTTPException, Response, status
from redis.exceptions import RedisError
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app import __version__
from app.deps import DB, AdminUser, CurrentUser
from app.models import Job
from app.queue import get_redis
from app.schemas import HealthOut, JobOut
from app.worker.jobs import enqueue

router = APIRouter(tags=["Sistem"])


@router.get("/health", response_model=HealthOut)
def health(db: DB, response: Response) -> HealthOut:
    try:
        db.execute(text("SELECT 1"))
        db_ok = True
    except SQLAlchemyError:
        db_ok = False
    try:
        queue_ok = bool(get_redis().ping())
    except RedisError:
        queue_ok = False

    ok = db_ok and queue_ok
    if not ok:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return HealthOut(
        status="ok" if ok else "degraded", database=db_ok, queue=queue_ok, version=__version__
    )


@router.post("/system/test-job", response_model=JobOut, status_code=status.HTTP_202_ACCEPTED)
def test_job(admin: AdminUser, db: DB) -> Job:
    """Kuyruk ve worker'ın çalıştığını doğrulamak için basit bir iş gönderir."""
    return enqueue(db, "ping", created_by_id=admin.id)


@router.get("/jobs/{job_id}", response_model=JobOut)
def get_job(job_id: uuid.UUID, _: CurrentUser, db: DB) -> Job:
    job = db.get(Job, job_id)
    if job is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "İş bulunamadı.")
    return job
