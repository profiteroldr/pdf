"""Türkçe metin normalleştirme (arama için).

Python'un lower() fonksiyonu Türkçe "I/İ" kuralını bilmez ("I".lower() == "i").
Arama metni ve sorgu aynı şekilde normalleştirilir; ayrıca Türkçe karakterleri
olmayan hâli de eklenir, böylece "sehir" yazan kişi "şehir"i bulur.
"""

import re

_TR_LOWER = str.maketrans({"I": "ı", "İ": "i"})
# Şapkalı harfler (dükkân, hâlâ) aramada şapkasız hâliyle aynı kabul edilir.
_CIRCUMFLEX = str.maketrans("âîû", "aiu")
_ASCII = str.maketrans("çğıöşü", "cgiosu")
_VOWELS = "aeıioöuü"
_WORD = re.compile(r"\w+", re.UNICODE)


def tr_lower(text: str) -> str:
    return text.translate(_TR_LOWER).lower().translate(_CIRCUMFLEX)


def ascii_fold(text: str) -> str:
    return text.translate(_ASCII)


def search_text(text: str | None) -> str | None:
    if not text:
        return None
    low = tr_lower(text)
    folded = ascii_fold(low)
    return low if folded == low else f"{low}\n{folded}"


def _vowel_drop(word: str) -> str | None:
    """Türkçe ses düşmesi: şehir → şehr(i), ağız → ağz(ı), oğul → oğl(u)."""
    if len(word) >= 4 and word[-1] not in _VOWELS and word[-2] in _VOWELS and word[-3] not in _VOWELS:
        return word[:-2] + word[-1]
    return None


def prefix_query(text: str) -> str | None:
    """Kelime başlangıcına göre arama ifadesi (to_tsquery biçiminde).

    Türkçe eklemeli bir dil olduğu için "kitap" araması "kitaplarımızdan"ı,
    "şehir" araması "şehri"ni de bulmalıdır. Tırnak veya eksi gibi özel arama
    işaretleri varsa kullanılmaz (o zaman yalnızca tam kelime araması yapılır).
    """
    if '"' in text or re.search(r"(^|\s)-", text):
        return None
    words = [w for w in _WORD.findall(text) if len(w) >= 3][:8]
    if not words:
        return None
    parts = []
    for w in words:
        alts = {w}
        dropped = _vowel_drop(w)
        if dropped:
            alts.add(dropped)
        parts.append("(" + " | ".join(f"{a}:*" for a in sorted(alts)) + ")")
    return " & ".join(parts)


def highlight(text: str, query: str, max_words: int = 22) -> str | None:
    """Veritabanı vurgulaması eşleşme bulamadığında (ör. Türkçe karaktersiz arama)
    yedek vurgulama: sorgu kelimeleriyle başlayan kelimeleri «» içine alır."""
    q_words = [ascii_fold(tr_lower(w)) for w in _WORD.findall(query) if len(w) >= 2]
    if not q_words:
        return None
    stems = set(q_words)
    for w in q_words:
        dropped = _vowel_drop(w)
        if dropped:
            stems.add(dropped)
    tokens = re.split(r"(\s+)", text)
    words = [t for t in tokens if t and not t.isspace()]
    def hit(word: str) -> bool:
        core = ascii_fold(tr_lower(re.sub(r"^\W+|\W+$", "", word)))
        return any(core.startswith(s) for s in stems)
    first = next((i for i, w in enumerate(words) if hit(w)), None)
    if first is None:
        return None
    start = max(0, first - max_words // 3)
    window = words[start:start + max_words]
    out = " ".join(f"«{w}»" if hit(w) else w for w in window)
    return ("… " if start else "") + out + (" …" if start + max_words < len(words) else "")
