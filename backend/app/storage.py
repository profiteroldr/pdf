"""Dosya deposu.

Veritabanında yalnızca storage_dir'e göre göreli yollar tutulur. İleride S3/MinIO'ya
geçmek için yalnızca bu modülün değiştirilmesi yeterlidir.

Düzen:
    documents/<belge_id>/<sayfa_id>/original.jpg
    documents/<belge_id>/<sayfa_id>/processed_r<revizyon>.jpg|png
    documents/<belge_id>/<sayfa_id>/thumb_r<revizyon>.jpg
"""

import os
import shutil
import tempfile
import uuid
from pathlib import Path

from app.config import get_settings


def _root() -> Path:
    return get_settings().storage_dir.resolve()


def absolute(rel: str) -> Path:
    """Göreli yolu mutlak yola çevirir; depo dışına çıkmayı engeller."""
    root = _root()
    path = (root / rel).resolve()
    if path != root and root not in path.parents:
        raise ValueError("Geçersiz dosya yolu")
    return path


def document_dir(document_id: uuid.UUID) -> str:
    return f"documents/{document_id}"


def page_dir(document_id: uuid.UUID, page_id: uuid.UUID) -> str:
    return f"{document_dir(document_id)}/{page_id}"


def write(rel: str, data: bytes) -> None:
    """Önce geçici dosyaya yazar, sonra yerine taşır (yarım dosya oluşmaz)."""
    path = absolute(rel)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".tmp-")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def read(rel: str) -> bytes:
    return absolute(rel).read_bytes()


def exists(rel: str | None) -> bool:
    return bool(rel) and absolute(rel).is_file()


def delete(rel: str | None) -> None:
    if rel:
        absolute(rel).unlink(missing_ok=True)


def delete_tree(rel: str) -> None:
    shutil.rmtree(absolute(rel), ignore_errors=True)
