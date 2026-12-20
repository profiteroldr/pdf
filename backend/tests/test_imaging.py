import io

import cv2
import numpy as np
import pytest
from PIL import Image

from app import imaging
from tests.synthetic import corner_error, make_photo, project_page

DARK = (60, 90, 120)
LIGHT = (200, 205, 210)

CASES = {
    "duz": ([[400, 500], [2600, 520], [2580, 3500], [420, 3480]], DARK),
    "perspektif": ([[700, 600], [2300, 450], [2750, 3600], [250, 3300]], DARK),
    "egik": ([[900, 300], [2800, 900], [2100, 3800], [200, 3200]], DARK),
    "kadraja_yakin": ([[80, 120], [2920, 60], [2950, 3900], [40, 3950]], DARK),
    "acik_zemin_golgeli": ([[400, 500], [2600, 520], [2580, 3500], [420, 3480]], LIGHT),
    "kucuk_belge": ([[1000, 1300], [2000, 1300], [2000, 2700], [1000, 2700]], DARK),
}


@pytest.mark.parametrize("name", CASES)
def test_kenar_algilama_hassasiyeti(name):
    corners, bg = CASES[name]
    data, expected = make_photo(corners, background=bg, seed=len(name))
    det = imaging.detect_document(imaging.load_image(data))
    assert det.found
    # 3000x4000 fotoğrafta köşeler en fazla 6 piksel sapabilir (%0,15).
    assert corner_error(det.corners, expected) < 6


def test_belge_yoksa_tum_kare_ve_inceleme_gerekir():
    rng = np.random.default_rng(1)
    noise = cv2.GaussianBlur(rng.integers(0, 255, (1200, 900, 3), dtype=np.uint8), (0, 0), 25)
    ok, buf = cv2.imencode(".jpg", noise)
    det = imaging.detect_document(imaging.load_image(buf.tobytes()))
    assert not det.found
    assert det.corners == imaging.full_frame(900, 1200)


@pytest.mark.parametrize(
    "angles",
    [(0, 0, 0), (25, 0, 0), (40, 0, 0), (0, 30, 5), (30, 20, 10), (15, -25, -8)],
    ids=["duz", "one_egik_25", "one_egik_40", "yana_egik_30", "iki_eksen", "iki_eksen_ters"],
)
def test_egik_cekimde_gercek_sayfa_orani(angles):
    """Eğik çekilen A4 sayfa, gerçek oranında (1,414) açılmalı."""
    quad = project_page(*angles, dist=420)
    data, expected = make_photo(quad.tolist(), seed=3)
    out = imaging.process(imaging.load_image(data), expected.tolist(), "original", 0)
    assert abs(out.height / out.width - 297 / 210) < 0.03
    assert max(out.width, out.height) <= imaging.MAX_OUTPUT_SIDE


def test_oran_tahmini_odak_farkli_olsa_da_iyilesir():
    """Telefonun odak uzaklığı varsayılandan farklıysa da kenar ölçümünden iyi sonuç verir."""
    for f in (2200, 4500):
        q = imaging.order_corners(project_page(25, 0, 0, dist=400, f=f))
        tl, tr, br, bl = q
        naive = max(np.linalg.norm(bl - tl), np.linalg.norm(br - tr)) / max(
            np.linalg.norm(tr - tl), np.linalg.norm(br - bl)
        )
        est = 1 / imaging.true_aspect_ratio(q, (3000, 4000))
        assert abs(est - 1.414) < abs(naive - 1.414) / 2


@pytest.mark.parametrize("name,ext,channels", [("original", "jpg", 3), ("color", "jpg", 3), ("gray", "jpg", 1), ("bw", "png", 1)])
def test_filtreler(name, ext, channels):
    data, expected = make_photo([[400, 500], [2600, 520], [2580, 3500], [420, 3480]], background=LIGHT, seed=4)
    out = imaging.process(imaging.load_image(data), expected.tolist(), name, 0)
    assert out.extension == ext
    decoded = cv2.imdecode(np.frombuffer(out.image, np.uint8), cv2.IMREAD_UNCHANGED)
    assert (decoded.ndim == 2) == (channels == 1)
    thumb = cv2.imdecode(np.frombuffer(out.thumbnail, np.uint8), cv2.IMREAD_COLOR)
    assert max(thumb.shape[:2]) <= imaging.THUMB_SIDE


def test_renkli_filtre_golgeyi_giderir():
    data, expected = make_photo([[400, 500], [2600, 520], [2580, 3500], [420, 3480]], background=LIGHT, seed=5)
    img = imaging.load_image(data)
    warped = cv2.cvtColor(imaging.warp(img, expected.tolist()), cv2.COLOR_BGR2GRAY)
    cleaned = imaging.apply_filter(imaging.warp(img, expected.tolist()), "gray")
    # Kenar boşluğunda (yazısız şerit) sol ve sağ parlaklık farkı kapanmalı.
    def margin_gap(g):
        strip = g[g.shape[0] // 2 - 200 : g.shape[0] // 2 + 200]
        return abs(float(np.median(strip[:, 10:60])) - float(np.median(strip[:, -60:-10])))
    assert margin_gap(warped) > 40
    assert margin_gap(cleaned) < 8
    assert np.median(cleaned) > 235  # zemin beyaza yakın


def test_dondurme():
    img = np.zeros((100, 200, 3), np.uint8)
    assert imaging.rotate(img, 90).shape[:2] == (200, 100)
    assert imaging.rotate(img, 180).shape[:2] == (100, 200)
    assert imaging.rotate(img, 0) is img


def test_kose_siralama():
    pts = np.array([[10, 90], [90, 10], [10, 10], [90, 90]], np.float32)
    assert imaging.order_corners(pts).tolist() == [[10, 10], [90, 10], [90, 90], [10, 90]]


def test_kullanici_koseleri_dogrulanir():
    c = imaging.validate_corners([[5, 5], [1000, 0], [990, 800], [-20, 790]], 1000, 800)
    assert c[0] == [5, 5] and c[3] == [0, 790] and c[1] == [999, 0]  # sınıra kırpılır
    with pytest.raises(imaging.ImageError):
        imaging.validate_corners([[0, 0], [10, 0], [10, 10]], 1000, 800)
    with pytest.raises(imaging.ImageError):  # kendini kesen / bükük dörtgen
        imaging.validate_corners([[0, 0], [500, 400], [999, 0], [500, 401]], 1000, 800)


def _encode_pil(img: Image.Image, fmt: str, **kw) -> bytes:
    buf = io.BytesIO()
    img.save(buf, fmt, **kw)
    return buf.getvalue()


def test_exif_yonu_uygulanir():
    img = Image.new("RGB", (400, 300), "white")
    exif = img.getexif()
    exif[0x0112] = 6  # telefon dik tutulmuş: 90° döndür
    arr = imaging.load_image(_encode_pil(img, "JPEG", exif=exif))
    assert arr.shape[:2] == (400, 300)


def test_png_ve_webp_okunur():
    img = Image.new("RGB", (400, 300), "white")
    for fmt in ("PNG", "WEBP"):
        assert imaging.load_image(_encode_pil(img, fmt)).shape[:2] == (300, 400)


def test_heic_okunur():
    pytest.importorskip("pillow_heif")
    img = Image.new("RGB", (400, 300), "white")
    try:
        data = _encode_pil(img, "HEIF")
    except Exception:  # bazı ortamlarda HEIC yazıcı yok
        pytest.skip("HEIC kodlayıcı yok")
    assert imaging.load_image(data).shape[:2] == (300, 400)


def test_gecersiz_ve_kucuk_dosyalar_reddedilir():
    with pytest.raises(imaging.ImageError):
        imaging.load_image(b"bu bir resim degil")
    with pytest.raises(imaging.ImageError):
        imaging.load_image(_encode_pil(Image.new("RGB", (100, 100)), "PNG"))


@pytest.mark.parametrize("angles", [(20, -15, 5), (0, 0, 0), (30, 10, -10)])
@pytest.mark.parametrize(
    "background",
    [(30, 30, 30), (120, 80, 50), (200, 205, 210), (215, 220, 225), (228, 230, 232), (236, 238, 240)],
)
def test_yanlis_kose_uretilmez(angles, background):
    """Kâğıt zeminden ayırt edilemese bile yanlış köşe verilmez; ya doğru bulunur
    ya da 'bulunamadı' denir ve kullanıcı incelemesine bırakılır."""
    size, f = (1500, 2000), 1500
    quad = project_page(*angles, dist=420, f=f, size=size)
    data, expected = make_photo(quad.tolist(), size=size, background=background, seed=9)
    det = imaging.detect_document(imaging.load_image(data))
    if background[0] < 210:  # yeterli kontrast: mutlaka bulunmalı
        assert det.found
    if det.found:
        assert corner_error(det.corners, expected) < 5
