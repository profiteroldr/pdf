"""Yedekleme ve geri yükleme (yalnızca yönetici)."""

import shutil
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, File, HTTPException, Response, UploadFile, status
from fastapi.responses import FileResponse
from pydantic import BaseModel

from app import backup
from app.deps import DB, AdminUser, MediaUser
from app.models import Job, Role
from app.schemas import JobOut
from app.worker.jobs import enqueue

router = APIRouter(prefix="/backups", tags=["Yedekleme"])


class BackupOut(BaseModel):
    name: str
    size: int
    created_at: datetime
    automatic: bool


class RestoreIn(BaseModel):
    name: str
    confirm: str  # yanlışlıkla geri yüklemeyi önlemek için "GERI YUKLE" yazılmalı


@router.get("", response_model=list[BackupOut])
def list_backups(_: AdminUser) -> list[dict]:
    return backup.list_backups()


@router.post("", response_model=JobOut, status_code=status.HTTP_202_ACCEPTED)
def create_backup(admin: AdminUser, db: DB) -> Job:
    return enqueue(db, "backup", timeout=6 * 3600, created_by_id=admin.id, params={"automatic": False})


@router.post("/upload", response_model=BackupOut, status_code=status.HTTP_201_CREATED)
def upload_backup(_: AdminUser, file: Annotated[UploadFile, File()]) -> dict:
    """Başka bir sunucudan indirilmiş yedeği yükler (geri yüklemek için ayrıca /restore çağrılır)."""
    name = file.filename or ""
    if not backup.NAME_PATTERN.match(name):
        name = f"yedek-{datetime.now().strftime('%Y%m%d-%H%M%S')}.zip"
    target = backup.backup_path(name)
    with open(target, "wb") as out:
        shutil.copyfileobj(file.file, out, 1024 * 1024)
    import zipfile

    if not zipfile.is_zipfile(target):
        target.unlink(missing_ok=True)
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Dosya bir ZIP yedeği değil.")
    return next(b for b in backup.list_backups() if b["name"] == name)


@router.get("/{name}/download")
def download_backup(name: str, user: MediaUser) -> FileResponse:
    if user.role != Role.ADMIN:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Bu işlem için yönetici yetkisi gerekir.")
    try:
        path = backup.backup_path(name)
    except backup.BackupError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from None
    if not path.exists():
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Yedek bulunamadı.")
    return FileResponse(path, media_type="application/zip", filename=name)


@router.delete("/{name}", status_code=status.HTTP_204_NO_CONTENT)
def delete_backup(name: str, _: AdminUser) -> Response:
    try:
        path = backup.backup_path(name)
    except backup.BackupError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from None
    path.unlink(missing_ok=True)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/restore", response_model=JobOut, status_code=status.HTTP_202_ACCEPTED)
def restore(data: RestoreIn, admin: AdminUser, db: DB) -> Job:
    """DİKKAT: Mevcut tüm belgeler, kullanıcılar ve dosyalar yedektekilerle değiştirilir."""
    if data.confirm.strip().upper() not in ("GERI YUKLE", "GERİ YÜKLE"):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, 'Onay için "GERİ YÜKLE" yazın.')
    try:
        path = backup.backup_path(data.name)
    except backup.BackupError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from None
    if not path.exists():
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Yedek bulunamadı.")
    return enqueue(db, "restore", timeout=6 * 3600, created_by_id=admin.id, params={"name": data.name})
