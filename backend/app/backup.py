"""Yedekleme ve geri yükleme.

Yedek tek bir ZIP dosyasıdır; başka hiçbir araç gerektirmeden açılabilir:

    manifest.json        sürüm, tarih, veritabanı şema sürümü, kayıt sayıları
    data/<tablo>.jsonl   her satır bir kayıt
    files/...            taranan görseller ve OCR PDF'leri (dışa aktarmalar hariç)

Yedekler storage_dir/backups altında tutulur. Sunucu çökmesine karşı düzenli
olarak indirilip başka bir yerde saklanmalıdır.
"""

from __future__ import annotations

import enum
import json
import logging
import os
import re
import shutil
import tempfile
import uuid
import zipfile
from datetime import UTC, date, datetime
from pathlib import Path

from alembic.runtime.migration import MigrationContext
from sqlalchemy import DateTime, Uuid, insert, select, text
from sqlalchemy.orm import Session

from app import __version__, storage
from app.config import get_settings
from app.db import Base
from app.models import Job, JobStatus

log = logging.getLogger(__name__)

BACKUP_DIR = "backups"
NAME_PATTERN = re.compile(r"^yedek-\d{8}-\d{6}(-oto)?\.zip$")
# Geri yüklemede sırayla doldurulacak tablolar (yabancı anahtar sırası). İş geçmişi yedeklenmez.
TABLES = ["users", "app_settings", "folders", "tags", "documents", "document_tags", "pages"]
SKIP_DIRS = {BACKUP_DIR}
SKIP_PARTS = {"exports"}


class BackupError(ValueError):
    pass


def backup_dir() -> Path:
    path = storage.absolute(BACKUP_DIR)
    path.mkdir(parents=True, exist_ok=True)
    return path


def backup_path(name: str) -> Path:
    if not NAME_PATTERN.match(name):
        raise BackupError("Geçersiz yedek adı.")
    return backup_dir() / name


def list_backups() -> list[dict]:
    items = []
    for f in sorted(backup_dir().glob("yedek-*.zip"), reverse=True):
        if NAME_PATTERN.match(f.name):
            st = f.stat()
            items.append({
                "name": f.name,
                "size": st.st_size,
                "created_at": datetime.fromtimestamp(st.st_mtime, UTC),
                "automatic": f.name.endswith("-oto.zip"),
            })
    return items


def _schema_revision(db: Session) -> str | None:
    return MigrationContext.configure(db.connection()).get_current_revision()


def _encode(value):
    if isinstance(value, uuid.UUID):
        return str(value)
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, enum.Enum):
        return value.value
    return value


def _decode(column, value):
    if value is None:
        return None
    if isinstance(column.type, Uuid):
        return uuid.UUID(value)
    if isinstance(column.type, DateTime):
        return datetime.fromisoformat(value)
    return value


def _iter_files():
    root = storage.absolute(".")
    for dirpath, dirnames, filenames in os.walk(root):
        rel_dir = Path(dirpath).relative_to(root)
        if rel_dir.parts and rel_dir.parts[0] in SKIP_DIRS:
            dirnames[:] = []
            continue
        dirnames[:] = [d for d in dirnames if d not in SKIP_PARTS and not d.startswith(".")]
        for name in filenames:
            if not name.startswith(".tmp-"):
                yield Path(dirpath) / name, (rel_dir / name).as_posix()


def write_backup(db: Session, automatic: bool = False) -> dict:
    stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
    name = f"yedek-{stamp}{'-oto' if automatic else ''}.zip"
    target = backup_dir() / name
    counts: dict[str, int] = {}
    fd, tmp = tempfile.mkstemp(dir=backup_dir(), prefix=".tmp-")
    os.close(fd)
    try:
        with zipfile.ZipFile(tmp, "w", compression=zipfile.ZIP_DEFLATED, allowZip64=True) as zf:
            for table_name in TABLES:
                table = Base.metadata.tables[table_name]
                n = 0
                with zf.open(f"data/{table_name}.jsonl", "w") as out:
                    for row in db.execute(select(table)).mappings().yield_per(500):
                        out.write(json.dumps({k: _encode(v) for k, v in row.items()}, ensure_ascii=False).encode() + b"\n")
                        n += 1
                counts[table_name] = n
            files = 0
            for path, arcname in _iter_files():
                # Görseller zaten sıkıştırılmış; yeniden sıkıştırmak yalnızca zaman kaybı.
                zf.write(path, f"files/{arcname}", compress_type=zipfile.ZIP_STORED)
                files += 1
            manifest = {
                "app": "kitap-tarama",
                "version": __version__,
                "schema_revision": _schema_revision(db),
                "created_at": datetime.now(UTC).isoformat(),
                "counts": counts,
                "files": files,
            }
            zf.writestr("manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2))
        os.replace(tmp, target)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise
    return {"name": name, "size": target.stat().st_size, "counts": counts, "files": files}


def prune(keep: int) -> list[str]:
    """Otomatik yedeklerden en yeni `keep` tanesini tutar, eskilerini siler."""
    autos = [b for b in list_backups() if b["automatic"]]
    removed = []
    for b in autos[keep:]:
        (backup_dir() / b["name"]).unlink(missing_ok=True)
        removed.append(b["name"])
    return removed


def create_backup(db: Session, job: Job) -> dict:
    automatic = bool((job.params or {}).get("automatic"))
    result = write_backup(db, automatic)
    if automatic:
        result["pruned"] = prune(get_settings().backup_keep)
    return result


def _safe_member(name: str) -> str | None:
    if not name.startswith("files/") or name.endswith("/"):
        return None
    rel = name[len("files/"):]
    parts = Path(rel).parts
    if not parts or any(p in ("..", "") or p.startswith("/") for p in parts) or parts[0] in SKIP_DIRS:
        return None
    return rel


def restore_backup(db: Session, job: Job) -> dict:
    name = (job.params or {}).get("name", "")
    path = backup_path(name)
    if not path.exists():
        raise BackupError("Yedek dosyası bulunamadı.")
    with zipfile.ZipFile(path) as zf:
        try:
            manifest = json.loads(zf.read("manifest.json"))
        except KeyError:
            raise BackupError("Bu dosya bir Kitap Tarama yedeği değil.") from None
        if manifest.get("app") != "kitap-tarama":
            raise BackupError("Bu dosya bir Kitap Tarama yedeği değil.")
        current = _schema_revision(db)
        if manifest.get("schema_revision") != current:
            raise BackupError(
                f"Yedek farklı bir veritabanı sürümüne ait ({manifest.get('schema_revision')} ≠ {current})."
            )

        # 1) Veritabanı: tek işlemde boşalt ve doldur; hata olursa hiçbir şey değişmez.
        all_tables = ", ".join(Base.metadata.tables[t].name for t in TABLES + ["jobs"])
        job_id, job_params = job.id, job.params
        db.expunge(job)  # iş kaydı da silinecek; sonunda yeniden yazılır
        db.execute(text(f"TRUNCATE {all_tables} CASCADE"))
        counts = {}
        for table_name in TABLES:
            table = Base.metadata.tables[table_name]
            batch, n = [], 0
            with zf.open(f"data/{table_name}.jsonl") as f:
                for line in f:
                    raw = json.loads(line)
                    batch.append({c.name: _decode(c, raw.get(c.name)) for c in table.columns if c.name in raw})
                    if len(batch) >= 500:
                        db.execute(insert(table), batch)
                        n += len(batch)
                        batch = []
            if batch:
                db.execute(insert(table), batch)
                n += len(batch)
            counts[table_name] = n

        # 2) Dosyalar: önce geçici klasöre aç, sonra eskilerle değiştir.
        root = storage.absolute(".")
        staging = Path(tempfile.mkdtemp(dir=root, prefix=".tmp-restore-"))
        try:
            files = 0
            for info in zf.infolist():
                rel = _safe_member(info.filename)
                if rel is None:
                    continue
                dest = staging / rel
                dest.parent.mkdir(parents=True, exist_ok=True)
                with zf.open(info) as src, open(dest, "wb") as out:
                    shutil.copyfileobj(src, out, 1024 * 1024)
                files += 1
            # Bu geri yükleme işinin kaydı (durumu izlenebilsin diye)
            db.add(Job(id=job_id, type="restore", status=JobStatus.RUNNING, params=job_params,
                       started_at=datetime.now(UTC)))
            db.commit()
            for child in root.iterdir():
                if child.name in SKIP_DIRS or child == staging:
                    continue
                if child.is_dir():
                    shutil.rmtree(child, ignore_errors=True)
                else:
                    child.unlink(missing_ok=True)
            for child in staging.iterdir():
                os.replace(child, root / child.name)
        finally:
            shutil.rmtree(staging, ignore_errors=True)
    log.info("Yedek geri yüklendi: %s", name)
    return {"name": name, "counts": counts, "files": files}
