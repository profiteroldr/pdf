"""Görüntü işleme: belge kenarı algılama, perspektif düzeltme, filtreler.

Tüm fonksiyonlar OpenCV'nin BGR, uint8 görüntüleriyle çalışır. Bu modül veritabanı
veya dosya sistemi bilmez; böylece tek başına test edilebilir ve ileride
kitap modu (Aşama 5) aynı yapı taşlarını kullanır.
"""

from __future__ import annotations

import io
import math
from dataclasses import dataclass

import cv2
import numpy as np
from PIL import Image, ImageOps

try:  # iPhone fotoğrafları (HEIC) için
    from pillow_heif import register_heif_opener

    register_heif_opener()
except ImportError:  # pragma: no cover
    pass

# 60 megapikselden büyük dosyalar reddedilir (bellek taşmasına karşı).
MAX_INPUT_PIXELS = 60_000_000
Image.MAX_IMAGE_PIXELS = MAX_INPUT_PIXELS
# İşlenmiş sayfanın uzun kenarı en fazla bu kadar olur (~A4 için 400 dpi civarı).
MAX_OUTPUT_SIDE = 4000
THUMB_SIDE = 400
# Algılama küçültülmüş görüntüde yapılır; hem hızlı hem gürültüye dayanıklı.
DETECT_SIDE = 1000
MIN_AREA_RATIO = 0.08
# Her kenarın en az bu oranı görüntüdeki gerçek bir kenara oturmalı.
MIN_EDGE_SUPPORT = 0.6

Corners = list[list[float]]  # [[x, y] x4] sol-üst, sağ-üst, sağ-alt, sol-alt


class ImageError(ValueError):
    """Kullanıcıya gösterilebilecek görüntü hatası."""


# ---------------------------------------------------------------- yükleme / kayıt


def load_image(data: bytes) -> np.ndarray:
    """Yüklenen dosyayı okur, EXIF yönünü uygular ve BGR dizisine çevirir."""
    try:
        img = Image.open(io.BytesIO(data))
        img.load()
    except Image.DecompressionBombError:
        raise ImageError("Görsel çok büyük.") from None
    except Exception:
        raise ImageError("Dosya okunamadı. JPEG, PNG, WEBP veya HEIC yükleyin.") from None
    if img.width * img.height > MAX_INPUT_PIXELS:
        raise ImageError("Görsel çok büyük.")
    if min(img.width, img.height) < 200:
        raise ImageError("Görsel çok küçük (en az 200 piksel).")
    img = ImageOps.exif_transpose(img).convert("RGB")
    return cv2.cvtColor(np.asarray(img), cv2.COLOR_RGB2BGR)


def encode_jpeg(img: np.ndarray, quality: int = 90) -> bytes:
    ok, buf = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, quality])
    if not ok:  # pragma: no cover
        raise RuntimeError("JPEG kodlanamadı")
    return buf.tobytes()


def encode_png(img: np.ndarray) -> bytes:
    ok, buf = cv2.imencode(".png", img, [cv2.IMWRITE_PNG_COMPRESSION, 6])
    if not ok:  # pragma: no cover
        raise RuntimeError("PNG kodlanamadı")
    return buf.tobytes()


def decode(data: bytes) -> np.ndarray:
    img = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
    if img is None:
        raise ImageError("Kayıtlı görsel okunamadı.")
    return img


def resize_max(img: np.ndarray, side: int) -> np.ndarray:
    h, w = img.shape[:2]
    scale = side / max(h, w)
    if scale >= 1:
        return img
    return cv2.resize(img, (round(w * scale), round(h * scale)), interpolation=cv2.INTER_AREA)


# ---------------------------------------------------------------- köşe geometrisi


def order_corners(pts: np.ndarray) -> np.ndarray:
    """Dört noktayı sol-üst, sağ-üst, sağ-alt, sol-alt sırasına koyar."""
    pts = np.asarray(pts, dtype=np.float32).reshape(4, 2)
    center = pts.mean(axis=0)
    angles = np.arctan2(pts[:, 1] - center[1], pts[:, 0] - center[0])
    pts = pts[np.argsort(angles)]  # saat yönünde (görüntü koordinatlarında)
    start = int(np.argmin(pts.sum(axis=1)))  # x+y en küçük olan sol-üsttür
    return np.roll(pts, -start, axis=0)


def full_frame(width: int, height: int) -> Corners:
    return [[0.0, 0.0], [width - 1.0, 0.0], [width - 1.0, height - 1.0], [0.0, height - 1.0]]


def _interior_angles(q: np.ndarray) -> list[float]:
    out = []
    for i in range(4):
        a, b, c = q[i - 1], q[i], q[(i + 1) % 4]
        v1, v2 = a - b, c - b
        cos = float(np.dot(v1, v2) / (np.linalg.norm(v1) * np.linalg.norm(v2) + 1e-9))
        out.append(math.degrees(math.acos(max(-1.0, min(1.0, cos)))))
    return out


def is_valid_quad(q: np.ndarray, width: int, height: int, min_area_ratio: float = 0.05) -> bool:
    q = np.asarray(q, dtype=np.float32).reshape(4, 2)
    if not cv2.isContourConvex(q.reshape(-1, 1, 2)):
        return False
    if cv2.contourArea(q) < min_area_ratio * width * height:
        return False
    return all(35 <= a <= 145 for a in _interior_angles(q))


def validate_corners(corners: Corners, width: int, height: int) -> Corners:
    """Kullanıcının gönderdiği köşeleri doğrular, sıralar ve sınırlara kırpar."""
    pts = np.asarray(corners, dtype=np.float32)
    if pts.shape != (4, 2) or not np.isfinite(pts).all():
        raise ImageError("Dört köşe noktası gönderilmelidir.")
    pts[:, 0] = np.clip(pts[:, 0], 0, width - 1)
    pts[:, 1] = np.clip(pts[:, 1], 0, height - 1)
    q = order_corners(pts)
    if not is_valid_quad(q, width, height, min_area_ratio=0.01):
        raise ImageError("Köşeler geçerli bir dörtgen oluşturmuyor.")
    return q.round(1).tolist()


# ---------------------------------------------------------------- kenar algılama


@dataclass
class Detection:
    corners: Corners
    found: bool  # False ise tüm kare kullanıldı, kullanıcı kontrol etmeli


def _quad_from_contour(cnt: np.ndarray) -> np.ndarray | None:
    hull = cv2.convexHull(cnt)
    peri = cv2.arcLength(hull, True)
    for eps in (0.01, 0.02, 0.03, 0.04, 0.06, 0.08):
        approx = cv2.approxPolyDP(hull, eps * peri, True)
        if len(approx) == 4:
            return approx.reshape(4, 2).astype(np.float32)
        if len(approx) < 4:
            break
    return None


def _smooth(gray: np.ndarray) -> np.ndarray:
    """Yazıları silip kâğıdı düz bir yüzey hâline getirir."""
    kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (9, 9))
    smooth = cv2.morphologyEx(gray, cv2.MORPH_CLOSE, kernel, iterations=2)
    return cv2.GaussianBlur(smooth, (5, 5), 0)


def edge_support(smooth: np.ndarray, quad: np.ndarray, offset: float = 4.0, min_diff: float = 5.0) -> float:
    """Dörtgenin her kenarı boyunca, içi ile dışı arasında gerçekten parlaklık farkı var mı?

    Kenarların ne kadarının görüntüde karşılığı olduğunu (0-1) döner; en zayıf
    kenarın değeri kullanılır. Kısmi kenarlardan uydurulmuş yanlış dörtgenleri eler.
    """
    center = quad.mean(axis=0)
    ts = np.linspace(0.05, 0.95, 60, dtype=np.float32)
    worst = 1.0
    for i in range(4):
        a, b = quad[i], quad[(i + 1) % 4]
        d = b - a
        n = np.array([-d[1], d[0]], np.float32) / (np.linalg.norm(d) + 1e-9)
        if np.dot(center - a, n) < 0:  # normal içeri baksın
            n = -n
        pts = a[None, :] + ts[:, None] * d[None, :]
        inner, outer = pts + offset * n, pts - offset * n
        sample = np.concatenate([inner, outer]).astype(np.float32)
        vals = cv2.remap(
            smooth, sample[:, 0].reshape(1, -1), sample[:, 1].reshape(1, -1),
            cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE,
        ).astype(np.float32).ravel()
        diff = np.abs(vals[: len(ts)] - vals[len(ts):])
        worst = min(worst, float((diff >= min_diff).mean()))
    return worst


def _candidates(gray: np.ndarray, smooth: np.ndarray) -> list[np.ndarray]:
    """Farklı yöntemlerle aday dörtgenler üretir."""
    h, w = gray.shape

    masks = []
    # 1) Kenar tabanlı: kâğıt ile zemin arasında kontrast olduğunda en isabetlisi.
    # Düşük kontrastlı zeminler (açık renk masa) için birden fazla eşik denenir.
    med = float(np.median(smooth))
    for lo, hi in ((0.5 * med, 1.3 * med), (15, 45)):
        edges = cv2.Canny(smooth, int(max(0, lo)), int(min(255, hi)))
        edges = cv2.dilate(edges, np.ones((3, 3), np.uint8), iterations=2)
        masks.append(edges)
    # 2) Parlaklık tabanlı: açık renk kâğıt, koyu zemin.
    _, otsu = cv2.threshold(smooth, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    masks.append(otsu)
    masks.append(cv2.bitwise_not(otsu))

    quads = []
    for mask in masks:
        contours, _ = cv2.findContours(mask, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)
        for cnt in sorted(contours, key=cv2.contourArea, reverse=True)[:5]:
            if cv2.contourArea(cnt) < MIN_AREA_RATIO * w * h:
                break
            q = _quad_from_contour(cnt)
            if q is not None:
                quads.append(order_corners(q))
    return quads


def _borders_touched(q: np.ndarray, w: int, h: int) -> int:
    """Dörtgenin kaç kenarı görüntü sınırına yapışık? (gölge sınırı gibi sahte adaylar)"""
    m = 0.01 * max(w, h)
    xs, ys = q[:, 0], q[:, 1]
    return sum((xs.min() <= m, ys.min() <= m, xs.max() >= w - 1 - m, ys.max() >= h - 1 - m))


def _line_intersection(l1, l2) -> np.ndarray | None:
    (vx1, vy1, x1, y1), (vx2, vy2, x2, y2) = l1, l2
    det = vx1 * (-vy2) - vy1 * (-vx2)
    if abs(det) < 1e-6:
        return None
    t = ((x2 - x1) * (-vy2) - (y2 - y1) * (-vx2)) / det
    return np.array([x1 + t * vx1, y1 + t * vy1], np.float32)


def refine_corners(gray: np.ndarray, quad: np.ndarray, radius: int) -> np.ndarray:
    """Küçük görüntüde bulunan köşeleri tam çözünürlükte hassaslaştırır.

    Her kenar boyunca örnek noktalar alınır, kenara dik doğrultuda en güçlü
    parlaklık geçişi aranır ve bu noktalara bir doğru oturtulur. Komşu doğruların
    kesişimi yeni köşelerdir. Sonuç şüpheliyse ilk tahmin korunur.
    """
    n_samples, offsets = 80, np.arange(-radius, radius + 1, dtype=np.float32)
    lines = []
    for i in range(4):
        a, b = quad[i], quad[(i + 1) % 4]
        d = b - a
        length = float(np.linalg.norm(d))
        if length < 10:
            return quad
        d /= length
        normal = np.array([-d[1], d[0]], np.float32)
        ts = np.linspace(0.1, 0.9, n_samples, dtype=np.float32)  # köşelerden uzak dur
        base = a[None, :] + ts[:, None] * (b - a)[None, :]
        pts = base[:, None, :] + offsets[None, :, None] * normal[None, None, :]
        prof = cv2.remap(
            gray, pts[..., 0], pts[..., 1], cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE
        ).astype(np.float32)
        grad = np.abs(np.diff(prof, axis=1))
        idx = grad.argmax(axis=1)
        strong = grad[np.arange(n_samples), idx] > 3
        if strong.sum() < n_samples * 0.4:
            return quad
        edge_pts = base[strong] + (offsets[idx[strong]] + 0.5)[:, None] * normal[None, :]
        vx, vy, x0, y0 = cv2.fitLine(edge_pts, cv2.DIST_HUBER, 0, 0.01, 0.01).ravel()
        lines.append((vx, vy, x0, y0))

    out = []
    for i in range(4):
        p = _line_intersection(lines[i - 1], lines[i])
        if p is None:
            return quad
        out.append(p)
    refined = np.array(out, np.float32)
    if np.max(np.linalg.norm(refined - quad, axis=1)) > radius * 2:
        return quad
    return refined


def detect_book(img: np.ndarray) -> Detection:
    """Açık kitap için köşe bulma.

    Kıvrık kitap kenarları düz değildir ve cilt gölgesi iki sayfayı ayrı parçalar
    gibi gösterebilir. Bu yüzden kâğıdın kapladığı büyük açık bölgelerin birleşimini
    çevreleyen dikdörtgen de hesaplanır; dörtgen algılama yalnızca tek sayfayı
    bulduysa (birleşim belirgin şekilde büyükse) birleşim kullanılır. Kıvrım
    sonra dewarp_spread ile düzeltilir.
    """
    det = detect_document(img)
    H, W = img.shape[:2]
    small = resize_max(img, DETECT_SIDE)
    h, w = small.shape[:2]
    smooth = _smooth(cv2.cvtColor(small, cv2.COLOR_BGR2GRAY))
    _, mask = cv2.threshold(smooth, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    big = [c for c in contours if cv2.contourArea(c) >= 0.08 * w * h]
    if not big:
        return det
    box = order_corners(cv2.boxPoints(cv2.minAreaRect(np.vstack(big))))
    if _borders_touched(box, w, h) >= 2 or not is_valid_quad(box, w, h, 0.2):
        return det
    pts = box * (W / w)
    pts[:, 0] = np.clip(pts[:, 0], 0, W - 1)
    pts[:, 1] = np.clip(pts[:, 1], 0, H - 1)
    if det.found:
        quad_area = cv2.contourArea(np.asarray(det.corners, np.float32))
        if cv2.contourArea(pts) < 1.3 * quad_area:
            return det  # dörtgen zaten iki sayfayı kapsıyor; daha hassas olanı kullan
    return Detection(pts.round(1).tolist(), found=True)


def detect_document(img: np.ndarray) -> Detection:
    """Fotoğraftaki belgenin dört köşesini bulur."""
    H, W = img.shape[:2]
    small = resize_max(img, DETECT_SIDE)
    h, w = small.shape[:2]
    scale = W / w
    gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
    smooth = _smooth(gray)

    best, best_area = None, 0.0
    for q in _candidates(gray, smooth):
        if not is_valid_quad(q, w, h, MIN_AREA_RATIO) or _borders_touched(q, w, h) >= 2:
            continue
        if edge_support(smooth, q) < MIN_EDGE_SUPPORT:
            continue
        area = cv2.contourArea(q)
        if area > best_area:
            best, best_area = q, area

    if best is None:
        return Detection(full_frame(W, H), found=False)
    full_gray = cv2.GaussianBlur(cv2.cvtColor(img, cv2.COLOR_BGR2GRAY), (5, 5), 0)
    pts = refine_corners(full_gray, best * scale, radius=int(math.ceil(scale * 6)))
    if not is_valid_quad(pts, W, H, MIN_AREA_RATIO):
        pts = best * scale
    pts[:, 0] = np.clip(pts[:, 0], 0, W - 1)
    pts[:, 1] = np.clip(pts[:, 1], 0, H - 1)
    return Detection(pts.round(1).tolist(), found=True)


# ---------------------------------------------------------------- düzeltme ve filtreler


# Telefon ana kamerası (~26 mm eşdeğer) için odak uzaklığı ≈ 0,6 × köşegen piksel.
# Yalnızca tek eksende eğik çekimde (odak hesaplanamadığında) kullanılır.
DEFAULT_FOCAL_FACTOR = 0.6


def true_aspect_ratio(quad: np.ndarray, image_size: tuple[int, int]) -> float | None:
    """Perspektifli dörtgenden sayfanın gerçek en/boy oranını (en / boy) tahmin eder.

    Zhang & He (2007, "Whiteboard scanning and image enhancement") yöntemi: kamera
    odak uzaklığı dörtgenin kaçış noktalarından hesaplanır, oran buna göre bulunur.
    Kenar uzunluklarını ölçmek eğik çekimde sayfayı basık/uzun gösterir; bu yöntem
    sayfayı gerçek oranında açar. Hesap güvenilmezse None döner.
    """
    w, h = image_size
    u0, v0 = w / 2.0, h / 2.0
    diag = math.hypot(w, h)
    tl, tr, br, bl = (np.array([p[0], p[1], 1.0]) for p in np.asarray(quad, np.float64))
    m1, m2, m3, m4 = tl, tr, bl, br
    d2 = np.dot(np.cross(m2, m4), m3)
    d3 = np.dot(np.cross(m3, m4), m2)
    if abs(d2) < 1e-9 or abs(d3) < 1e-9:
        return None
    n2 = np.dot(np.cross(m1, m4), m3) / d2 * m2 - m1
    n3 = np.dot(np.cross(m1, m4), m2) / d3 * m3 - m1
    n2x, n2y, n2z = n2
    n3x, n3y, n3z = n3

    # nz ≈ 0 ise o kenar çifti görüntüde paraleldir (kaçış noktası sonsuzda).
    rel2 = abs(n2z) * diag / max(math.hypot(n2x, n2y), 1e-9)
    rel3 = abs(n3z) * diag / max(math.hypot(n3x, n3y), 1e-9)
    if rel2 < 1e-3 and rel3 < 1e-3:  # perspektif yok: oran doğrudan ölçülür
        return math.sqrt((n2x**2 + n2y**2) / (n3x**2 + n3y**2))

    f = None
    if rel2 > 0.05 and rel3 > 0.05:  # iki kaçış noktası da belirgin: odak hesaplanabilir
        f2 = -(
            (n2x * n3x - (n2x * n3z + n2z * n3x) * u0 + n2z * n3z * u0 * u0)
            + (n2y * n3y - (n2y * n3z + n2z * n3y) * v0 + n2z * n3z * v0 * v0)
        ) / (n2z * n3z)
        if f2 > 0 and 0.25 * diag < math.sqrt(f2) < 4 * diag:
            f = math.sqrt(f2)
    if f is None:
        f = DEFAULT_FOCAL_FACTOR * diag

    a_inv = np.linalg.inv(np.array([[f, 0, u0], [0, f, v0], [0, 0, 1]]))
    m = a_inv.T @ a_inv
    ratio = math.sqrt(float(n2 @ m @ n2) / float(n3 @ m @ n3))
    return ratio if 0.2 < ratio < 5 else None


def warp(img: np.ndarray, corners: Corners) -> np.ndarray:
    """Dört köşeyi dikdörtgene açar (perspektif düzeltme)."""
    src = order_corners(np.asarray(corners, dtype=np.float32))
    tl, tr, br, bl = src
    width = max(np.linalg.norm(tr - tl), np.linalg.norm(br - bl))
    height = max(np.linalg.norm(bl - tl), np.linalg.norm(br - tr))
    ratio = true_aspect_ratio(src, (img.shape[1], img.shape[0]))
    naive = width / height
    # Gerçek oran kullanılır; ancak ölçülenden çok farklıysa (hatalı köşe) güvenilmez.
    if ratio is not None and 0.5 < ratio / naive < 2:
        area = width * height
        width, height = math.sqrt(area * ratio), math.sqrt(area / ratio)
    scale = min(1.0, MAX_OUTPUT_SIDE / max(width, height))
    W, H = max(1, round(width * scale)), max(1, round(height * scale))
    dst = np.array([[0, 0], [W - 1, 0], [W - 1, H - 1], [0, H - 1]], dtype=np.float32)
    m = cv2.getPerspectiveTransform(src, dst)
    return cv2.warpPerspective(img, m, (W, H), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)


def rotate(img: np.ndarray, degrees: int) -> np.ndarray:
    codes = {90: cv2.ROTATE_90_CLOCKWISE, 180: cv2.ROTATE_180, 270: cv2.ROTATE_90_COUNTERCLOCKWISE}
    return cv2.rotate(img, codes[degrees]) if degrees in codes else img


def _flatten(channel: np.ndarray) -> np.ndarray:
    """Gölge ve ışık farklarını giderir: kâğıt zemini beyaza çeker, yazıyı korur."""
    h, w = channel.shape
    small = cv2.resize(channel, (max(1, w // 4), max(1, h // 4)), interpolation=cv2.INTER_AREA)
    k = max(3, (min(small.shape) // 40) | 1)
    bg = cv2.dilate(small, cv2.getStructuringElement(cv2.MORPH_RECT, (k, k)))
    bg = cv2.medianBlur(bg, min(k * 2 + 1, 255) | 1)
    bg = cv2.resize(bg, (w, h), interpolation=cv2.INTER_LINEAR)
    return cv2.divide(channel, bg, scale=255)


def apply_filter(img: np.ndarray, name: str) -> np.ndarray:
    if name == "original":
        return img
    if name == "color":
        return cv2.merge([_flatten(c) for c in cv2.split(img)])
    gray = _flatten(cv2.cvtColor(img, cv2.COLOR_BGR2GRAY))
    if name == "gray":
        return gray
    if name == "bw":
        block = max(15, (min(gray.shape) // 30) | 1)
        return cv2.adaptiveThreshold(
            gray, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY, block, 15
        )
    raise ValueError(f"Bilinmeyen filtre: {name}")


# ---------------------------------------------------------------- kitap modu


def find_spine(spread: np.ndarray) -> float:
    """Çift sayfa görüntüsünde cilt çizgisinin yerini (0-1, soldan) bulur.

    Cilt bölgesi iki ipucu verir: kâğıdın kıvrıldığı yerde gölge (koyuluk) ve
    yazı olmayan boşluk. Ortadaki %30'luk bantta ikisinin toplamı en düşük olan
    sütun seçilir.
    """
    gray = spread if spread.ndim == 2 else cv2.cvtColor(spread, cv2.COLOR_BGR2GRAY)
    gray = resize_max(gray, 1200)
    h, w = gray.shape
    kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (15, 15))
    paper = cv2.morphologyEx(gray, cv2.MORPH_CLOSE, kernel)  # yazısız kâğıt parlaklığı
    ink = cv2.subtract(paper, gray)  # yazıların koyuluğu
    band = slice(int(h * 0.1), int(h * 0.9))  # üst/alt kenarlardaki zemini dışarıda bırak
    brightness = paper[band].mean(axis=0).astype(np.float32)
    density = ink[band].mean(axis=0).astype(np.float32)

    def smooth(v: np.ndarray) -> np.ndarray:
        k = max(3, (w // 60) | 1)
        return cv2.GaussianBlur(v.reshape(1, -1), (k, 1), 0).ravel()

    def norm(v: np.ndarray) -> np.ndarray:
        lo, hi = np.percentile(v, 5), np.percentile(v, 95)
        return (v - lo) / (hi - lo + 1e-6)

    lo, hi = int(w * 0.35), int(w * 0.65)
    b = smooth(brightness)
    # 1) Belirgin bir cilt gölgesi varsa en güvenilir ipucu odur.
    if float(np.median(b)) - float(b[lo:hi].min()) > 8:
        return round((lo + int(np.argmin(b[lo:hi]))) / w, 4)

    # 2) Kıvrılmış kitapta kâğıdın üst kenarı cilde doğru iner: en derin nokta cilttir.
    _, mask = cv2.threshold(paper, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    top = _boundary(mask > 0, True)
    top[(top < 0) | (top > h * 0.25)] = np.nan
    if np.isfinite(top[lo:hi]).sum() > (hi - lo) * 0.8:
        t = smooth(np.nan_to_num(top, nan=float(np.nanmedian(top))))
        if float(t[lo:hi].max()) - float(np.median(t)) > h * 0.01:
            return round((lo + int(np.argmax(t[lo:hi]))) / w, 4)

    # 3) Gölgesiz, düz taranmış sayfa: ortadaki yazısız boşluğun tam ortası.
    dens = smooth(density)
    floor = float(dens[lo:hi].min())
    low = dens <= floor + 0.15 * (float(np.percentile(dens, 95)) - floor)
    best, best_dist = None, None
    x = 0
    while x < w:
        if low[x]:
            start = x
            while x < w and low[x]:
                x += 1
            end = x - 1
            if end >= lo and start <= hi:
                mid = (start + end) / 2
                dist = abs(mid - w / 2)
                if best_dist is None or dist < best_dist:
                    best, best_dist = mid, dist
        x += 1
    if best is not None and lo <= best <= hi:
        return round(best / w, 4)
    return 0.5


def _boundary(mask: np.ndarray, from_top: bool) -> np.ndarray:
    """Her sütunda kâğıdın başladığı satırı döner (bulunamazsa -1)."""
    m = mask if from_top else mask[::-1]
    has = m.any(axis=0)
    idx = np.where(has, m.argmax(axis=0), -1).astype(np.float32)
    if not from_top:
        idx = np.where(idx >= 0, mask.shape[0] - 1 - idx, -1)
    return idx


def _fit_curve(xs: np.ndarray, ys: np.ndarray, x_all: np.ndarray, degree: int = 3) -> np.ndarray | None:
    ok = ys >= 0
    if ok.sum() < 20:
        return None
    coeffs = np.polyfit(xs[ok], ys[ok], degree)
    # Aykırı noktaları atıp bir kez daha oturt
    resid = np.abs(np.polyval(coeffs, xs[ok]) - ys[ok])
    keep = resid < max(3.0, 2.5 * float(np.median(resid)) + 1e-6)
    if keep.sum() >= 20:
        coeffs = np.polyfit(xs[ok][keep], ys[ok][keep], degree)
    return np.polyval(coeffs, x_all)


def dewarp_spread(spread: np.ndarray, spine: float) -> tuple[np.ndarray, float]:
    """Açık kitabın kıvrılmış üst ve alt kenarlarını düzleştirir.

    Düzeltilmiş görüntüde kâğıdın üst ve alt kenarı eğri kalır (cilde doğru iner
    veya kalkar). Her sayfa yarısı için bu kenarlara ayrı birer eğri oturtulur;
    sonra her sütun, üst kenarı en üste, alt kenarı en alta gelecek şekilde dikey
    olarak yeniden örneklenir. Böylece satırlar düzleşir. Kenar bulunamazsa
    görüntü olduğu gibi döner. Kenardaki zemin kırpıldığı için cilt çizgisinin
    yeni konumu da döner.
    """
    h, w = spread.shape[:2]
    small = resize_max(spread, 1000)
    sh, sw = small.shape[:2]
    scale = w / sw
    gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY) if small.ndim == 3 else small
    paper = cv2.morphologyEx(gray, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_RECT, (9, 9)))
    paper = cv2.GaussianBlur(paper, (5, 5), 0)
    _, mask = cv2.threshold(paper, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, np.ones((5, 5), np.uint8)) > 0
    # Kâğıt görüntünün çoğunu kaplamıyorsa (eşik başarısız) dokunma.
    if mask.mean() < 0.5:
        return spread, spine

    top = _boundary(mask, True)
    bottom = _boundary(mask, False)
    # Kenar aramayı üst ve alt %25'lik bantla sınırla
    top[(top < 0) | (top > sh * 0.25)] = -1
    bottom[(bottom < 0) | (bottom < sh * 0.75)] = -1

    xs = np.arange(sw, dtype=np.float32)
    x_full = np.arange(w, dtype=np.float32) / scale
    cut = spine * sw
    top_full = np.empty(w, np.float32)
    bot_full = np.empty(w, np.float32)
    for side, side_full in ((xs < cut, x_full < cut), (xs >= cut, x_full >= cut)):
        if not side_full.any():
            continue
        t = _fit_curve(xs[side], top[side], x_full[side_full])
        b = _fit_curve(xs[side], bottom[side], x_full[side_full])
        if t is None or b is None:
            return spread, spine
        top_full[side_full] = t * scale
        bot_full[side_full] = b * scale

    # Eğrilik çok küçükse (düz sayfa) yeniden örneklemeye gerek yok.
    if np.ptp(top_full) < h * 0.005 and np.ptp(bot_full) < h * 0.005:
        return spread, spine
    top_full = np.clip(top_full, 0, h - 1)
    bot_full = np.clip(bot_full, top_full + h * 0.5, h - 1)
    out_h = int(round(float(np.median(bot_full - top_full))))
    ys = np.linspace(0, 1, out_h, dtype=np.float32)[:, None]
    map_y = (top_full[None, :] + ys * (bot_full - top_full)[None, :]).astype(np.float32)
    map_x = np.repeat(np.arange(w, dtype=np.float32)[None, :], out_h, axis=0)
    out = cv2.remap(spread, map_x, map_y, cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)

    # Sağda/solda kalan zemin şeritlerini kırp: kâğıdın sütunların çoğunu kapladığı aralık.
    coverage = mask.mean(axis=0)
    cols = np.where(coverage > 0.7)[0]
    if cols.size:
        x0 = int(cols[0] * scale)
        x1 = int(min(w, (cols[-1] + 1) * scale))
        if x1 - x0 > w * 0.6:
            out = out[:, x0:x1]
            spine = (spine * w - x0) / (x1 - x0)
    return out, spine


def split_spread(spread: np.ndarray, spine: float, side: str) -> np.ndarray:
    w = spread.shape[1]
    x = int(round(spine * w))
    return spread[:, :x] if side == "left" else spread[:, x:]


# ---------------------------------------------------------------- tam işlem


@dataclass
class Processed:
    image: bytes
    extension: str  # "jpg" | "png"
    thumbnail: bytes
    width: int
    height: int
    split_at: float | None = None  # kitap modunda kullanılan cilt çizgisi


def process(
    img: np.ndarray,
    corners: Corners,
    filter_name: str,
    rotation: int,
    split: str = "none",
    split_at: float | None = None,
    dewarp: bool = False,
) -> Processed:
    page = warp(img, corners)
    used_split = None
    if split in ("left", "right"):
        used_split = split_at if split_at is not None else find_spine(page)
        cut = used_split
        if dewarp:
            page, cut = dewarp_spread(page, used_split)
        page = split_spread(page, cut, split)
    elif dewarp:
        page, _ = dewarp_spread(page, 1.0)
    out = rotate(apply_filter(page, filter_name), rotation)
    h, w = out.shape[:2]
    # Siyah-beyaz sayfalar PNG'de hem daha küçük hem daha keskindir.
    if filter_name == "bw":
        data, ext = encode_png(out), "png"
    else:
        data, ext = encode_jpeg(out, 90), "jpg"
    return Processed(data, ext, encode_jpeg(resize_max(out, THUMB_SIDE), 80), w, h, used_split)
