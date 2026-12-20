"""Testler için gerçekçi sentetik belge fotoğrafları üretir.

Beyaz bir sayfaya metin satırları yazılır, perspektifle bir zemine yerleştirilir,
gölge, gürültü ve JPEG sıkıştırması eklenir. Gerçek köşe koordinatları da döner.
"""

import cv2
import numpy as np


def make_page(w: int = 1240, h: int = 1754, seed: int = 0) -> np.ndarray:
    rng = np.random.default_rng(seed)
    page = np.full((h, w, 3), (245, 247, 250), np.uint8)
    y = 140
    cv2.putText(page, "KITAP TARAMA", (110, y), cv2.FONT_HERSHEY_DUPLEX, 2.2, (20, 20, 20), 4, cv2.LINE_AA)
    y += 90
    words = ["lorem", "ipsum", "dolor", "sit", "amet", "tarama", "belge", "sayfa", "metin", "kitap"]
    while y < h - 120:
        x = 110
        while x < w - 220:
            word = words[int(rng.integers(len(words)))]
            cv2.putText(page, word, (x, y), cv2.FONT_HERSHEY_SIMPLEX, 1.0, (30, 30, 30), 2, cv2.LINE_AA)
            x += 30 + 18 * len(word)
        y += 52
    return page


def make_photo(
    corners: list[list[float]],
    size: tuple[int, int] = (3000, 4000),
    background: tuple[int, int, int] = (60, 90, 120),
    shadow: bool = True,
    seed: int = 0,
    page: np.ndarray | None = None,
) -> tuple[bytes, np.ndarray]:
    rng = np.random.default_rng(seed)
    W, H = size
    page = make_page(seed=seed) if page is None else page
    ph, pw = page.shape[:2]

    bg = np.empty((H, W, 3), np.uint8)
    bg[:] = background
    noise = rng.normal(0, 12, (H // 8, W // 8, 3))
    noise = cv2.resize(noise, (W, H), interpolation=cv2.INTER_CUBIC)
    bg = np.clip(bg.astype(np.float32) + noise, 0, 255).astype(np.uint8)

    src = np.array([[0, 0], [pw - 1, 0], [pw - 1, ph - 1], [0, ph - 1]], np.float32)
    dst = np.array(corners, np.float32)
    m = cv2.getPerspectiveTransform(src, dst)
    warped = cv2.warpPerspective(page, m, (W, H))
    mask = cv2.warpPerspective(np.full((ph, pw), 255, np.uint8), m, (W, H))
    img = np.where(mask[..., None] > 127, warped, bg)

    if shadow:
        xs = np.linspace(0.55, 1.0, W, dtype=np.float32)
        grad = np.tile(xs, (H, 1))[..., None]
        img = (img.astype(np.float32) * grad).astype(np.uint8)

    img = np.clip(img.astype(np.int16) + rng.integers(-6, 7, img.shape), 0, 255).astype(np.uint8)
    ok, buf = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 85])
    assert ok
    return buf.tobytes(), dst


def corner_error(found, expected) -> float:
    """Köşeler arasındaki en büyük uzaklık (piksel)."""
    return float(np.max(np.linalg.norm(np.asarray(found) - np.asarray(expected), axis=1)))


def project_page(rx: float, ry: float, rz: float, dist: float, f: float = 3000,
                 size: tuple[int, int] = (3000, 4000)) -> np.ndarray:
    """A4 sayfayı (210x297 mm) 3B'de döndürüp kamerayla izdüşürür; köşeleri döner.

    Gerçek bir telefon çekimini fiziksel olarak doğru taklit eder; en/boy oranı
    testleri için gereklidir.
    """
    import math

    W, H = size
    w, h = 210, 297
    pts = np.array([[-w / 2, -h / 2, 0], [w / 2, -h / 2, 0], [w / 2, h / 2, 0], [-w / 2, h / 2, 0]], float)
    a, b, c = map(math.radians, (rx, ry, rz))
    Rx = np.array([[1, 0, 0], [0, math.cos(a), -math.sin(a)], [0, math.sin(a), math.cos(a)]])
    Ry = np.array([[math.cos(b), 0, math.sin(b)], [0, 1, 0], [-math.sin(b), 0, math.cos(b)]])
    Rz = np.array([[math.cos(c), -math.sin(c), 0], [math.sin(c), math.cos(c), 0], [0, 0, 1]])
    X = (Rz @ Ry @ Rx @ pts.T).T + np.array([0, 0, dist])
    return np.stack([f * X[:, 0] / X[:, 2] + W / 2, f * X[:, 1] / X[:, 2] + H / 2], 1)


TR_TEXT = (
    "Güneş doğarken çarşının dar sokaklarında ilk dükkânlar açılıyordu. Çaycı, ışıl ışıl "
    "bardakları tepsiye dizerken öğrenciler okula doğru ağır adımlarla yürüyordu. Şöyle "
    "düşündü: İnsan, yaşadığı şehri ancak ondan uzaklaştığında gerçekten tanır. Ağaçların "
    "gölgesinde oturan yaşlı adam gazetesini katlayıp gökyüzüne baktı; yağmur yağacağa benziyordu."
)


def make_text_page(w: int = 1240, h: int = 1754, title: str = "Birinci Bölüm", font_size: int = 30) -> np.ndarray:
    """Türkçe metinli kitap sayfası (DejaVu Serif)."""
    import textwrap

    from PIL import Image, ImageDraw, ImageFont

    img = Image.new("RGB", (w, h), (246, 244, 238))
    d = ImageDraw.Draw(img)
    font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSerif.ttf", font_size)
    bold = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf", int(font_size * 1.5))
    margin = int(w * 0.11)
    d.text((margin, int(h * 0.08)), title, font=bold, fill=(20, 20, 20))
    y = int(h * 0.16)
    width_chars = int((w - 2 * margin) / (font_size * 0.52))
    while y < h * 0.88:
        for line in textwrap.wrap(TR_TEXT, width_chars):
            if y > h * 0.88:
                break
            d.text((margin, y), line, font=font, fill=(25, 25, 25))
            y += int(font_size * 1.5)
        y += font_size
    return cv2.cvtColor(np.asarray(img), cv2.COLOR_RGB2BGR)


def make_book_photo(curl: float = 60.0, shadow: float = 0.45, size=(3000, 2200), seed: int = 0):
    """Açık kitap fotoğrafı: iki sayfa, ortada cilt gölgesi ve kıvrılmış kenarlar.

    Döner: (jpeg bayt, cilt çizgisinin fotoğraftaki x konumu, sayfaların dış köşeleri)
    """
    left = make_text_page(title="Birinci Bölüm")
    right = make_text_page(title="İkinci Bölüm")
    spread = np.hstack([left, right])
    h, w = spread.shape[:2]
    mid = w / 2

    # Kıvrım: cilde yaklaştıkça üst kenar aşağı iner, alt kenar biraz yukarı kalkar
    xs = np.arange(w, dtype=np.float32)
    d = np.clip(1 - np.abs(xs - mid) / mid, 0, 1)
    dip = curl * d**3
    top_y = dip
    bot_y = h - 1 - 0.6 * dip
    out_h = h + int(curl) + 4
    ys = np.arange(out_h, dtype=np.float32)[:, None]
    # hedef satır y → kaynak satır: (y - top) / (bot - top) * (h-1)
    src_y = (ys - top_y[None, :]) / (bot_y - top_y)[None, :] * (h - 1)
    map_x = np.repeat(xs[None, :], out_h, axis=0)
    curled = cv2.remap(spread, map_x, src_y.astype(np.float32), cv2.INTER_LINEAR,
                       borderMode=cv2.BORDER_CONSTANT, borderValue=(0, 0, 0))
    valid = cv2.remap(np.full((h, w), 255, np.uint8), map_x, src_y.astype(np.float32), cv2.INTER_NEAREST,
                      borderMode=cv2.BORDER_CONSTANT, borderValue=0)

    # Cilt gölgesi
    shade = 1 - shadow * np.exp(-(((xs - mid) / (w * 0.025)) ** 2))
    curled = (curled.astype(np.float32) * shade[None, :, None]).astype(np.uint8)

    W, H = size
    rng = np.random.default_rng(seed)
    bg = np.full((H, W, 3), (55, 70, 95), np.uint8)
    noise = cv2.resize(rng.normal(0, 10, (H // 8, W // 8, 3)), (W, H))
    bg = np.clip(bg + noise, 0, 255).astype(np.uint8)
    scale = min((W * 0.9) / w, (H * 0.85) / out_h)
    cw, ch = int(w * scale), int(out_h * scale)
    curled = cv2.resize(curled, (cw, ch), interpolation=cv2.INTER_AREA)
    valid = cv2.resize(valid, (cw, ch), interpolation=cv2.INTER_NEAREST)
    ox, oy = (W - cw) // 2, (H - ch) // 2
    region = bg[oy:oy + ch, ox:ox + cw]
    bg[oy:oy + ch, ox:ox + cw] = np.where(valid[..., None] > 0, curled, region)
    ok, buf = cv2.imencode(".jpg", bg, [cv2.IMWRITE_JPEG_QUALITY, 90])
    spine_x = ox + mid * scale
    corners = [[ox, oy], [ox + cw - 1, oy], [ox + cw - 1, oy + int((h - 1) * scale)], [ox, oy + int((h - 1) * scale)]]
    return buf.tobytes(), spine_x, corners
