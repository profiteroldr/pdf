"""Tesseract ile metin tanıma (OCR).

Tesseract tek çalıştırmada hem düz metni, hem kelime güven değerlerini (TSV), hem de
görselin üzerine görünmez metin katmanı eklenmiş tek sayfalık PDF'i üretir. Belge
dışa aktarılırken bu sayfa PDF'leri birleştirilir; OCR ikinci kez çalışmaz.
"""

from __future__ import annotations

import csv
import io
import os
import re
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path

# Dil kodları Tesseract'ın kodlarıdır: tur, eng, deu, ... "tur+eng" gibi birleştirilebilir.
LANG_PATTERN = re.compile(r"^[a-z]{3}(_[a-z]+)?(\+[a-z]{3}(_[a-z]+)?){0,3}$")
DEFAULT_TIMEOUT = 300
A4_LONG_INCH = 11.69


class OcrError(RuntimeError):
    pass


@dataclass
class OcrResult:
    text: str
    confidence: float | None  # 0-100
    pdf: bytes


def available_languages() -> list[str]:
    try:
        out = subprocess.run(
            ["tesseract", "--list-langs"], capture_output=True, text=True, timeout=20, check=True
        ).stdout
    except (OSError, subprocess.SubprocessError):
        return []
    return sorted(line.strip() for line in out.splitlines()[1:] if line.strip() and line.strip() != "osd")


def validate_language(lang: str) -> str:
    lang = lang.strip()
    if not LANG_PATTERN.match(lang):
        raise ValueError("Geçersiz OCR dili. Örnek: tur veya tur+eng")
    return lang


def dpi_for(width: int, height: int) -> int:
    """Sayfanın A4 olduğu varsayımıyla çözünürlük; PDF sayfa boyutu buna göre gerçekçi olur."""
    return int(min(600, max(150, round(max(width, height) / A4_LONG_INCH))))


def _confidence(tsv: str) -> float | None:
    confs = []
    for row in csv.DictReader(io.StringIO(tsv), delimiter="\t", quoting=csv.QUOTE_NONE):
        try:
            conf = float(row.get("conf") or -1)
        except ValueError:
            continue
        if conf >= 0 and (row.get("text") or "").strip():
            confs.append(conf)
    return round(sum(confs) / len(confs), 1) if confs else None


def _clean(text: str) -> str:
    text = text.replace("\x0c", "")
    # Satır sonunda tireyle bölünmüş kelimeleri birleştir: "ta-\nrama" → "tarama"
    text = re.sub(r"(\w)-\n(\w)", r"\1\2", text)
    text = re.sub(r"[ \t]+\n", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def recognize(image: bytes, suffix: str, lang: str, dpi: int, timeout: int = DEFAULT_TIMEOUT) -> OcrResult:
    lang = validate_language(lang)
    env = dict(os.environ, OMP_THREAD_LIMIT="1")  # birden fazla worker işlemciyi paylaşsın
    with tempfile.TemporaryDirectory(prefix="ocr-") as tmp:
        src = Path(tmp) / f"page.{suffix}"
        src.write_bytes(image)
        base = Path(tmp) / "out"
        cmd = [
            "tesseract", str(src), str(base),
            "-l", lang, "--dpi", str(dpi), "--psm", "1",
            "-c", "tessedit_create_pdf=1",
            "-c", "tessedit_create_txt=1",
            "-c", "tessedit_create_tsv=1",
        ]
        try:
            proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, env=env)
        except subprocess.TimeoutExpired:
            raise OcrError("Metin tanıma zaman aşımına uğradı.") from None
        except FileNotFoundError:
            raise OcrError("Tesseract kurulu değil.") from None
        pdf_path = base.with_suffix(".pdf")
        if proc.returncode != 0 or not pdf_path.exists():
            detail = (proc.stderr or "").strip().splitlines()[-1:] or ["bilinmeyen hata"]
            raise OcrError(f"Metin tanıma başarısız: {detail[0]}")
        text = base.with_suffix(".txt").read_text(encoding="utf-8", errors="replace")
        tsv_path = base.with_suffix(".tsv")
        tsv = tsv_path.read_text(encoding="utf-8", errors="replace") if tsv_path.exists() else ""
        return OcrResult(text=_clean(text), confidence=_confidence(tsv), pdf=pdf_path.read_bytes())
