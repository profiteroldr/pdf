import io
import uuid

import pytest
from docx import Document as Docx
from pypdf import PdfReader
from rq import SimpleWorker

from app import ocr, storage
from app.queue import get_queue, get_redis
from app.textsearch import search_text, tr_lower
from tests.conftest import auth, login, make_user
from tests.synthetic import make_book_photo, make_photo, make_text_page

CORNERS = [[300, 350], [1700, 300], [1750, 2300], [250, 2250]]


def run_worker():
    SimpleWorker([get_queue()], connection=get_redis()).work(burst=True)


@pytest.fixture(scope="module")
def text_photo():
    page = make_text_page(title="Şehrin Işıkları")
    data, _ = make_photo(CORNERS, size=(2000, 2600), page=page, seed=11)
    return data


@pytest.fixture
def headers(client, db):
    make_user(db, "uye@example.com")
    return auth(login(client, "uye@example.com"))


def new_doc(client, headers, **body):
    body.setdefault("title", "Deneme")
    r = client.post("/api/v1/documents", headers=headers, json=body)
    assert r.status_code in (200, 201), r.text
    return r.json()


def upload(client, headers, doc_id, data, **form):
    return client.post(
        f"/api/v1/documents/{doc_id}/pages",
        headers=headers,
        files={"file": ("sayfa.jpg", data, "image/jpeg")},
        data={k: str(v) for k, v in form.items()},
    )


# ---------------------------------------------------------------- metin yardımcıları


def test_turkce_kucuk_harf_ve_arama_metni():
    from app.routers.documents import content_disposition
    from app.textsearch import prefix_query

    assert tr_lower("IŞIK İSTANBUL") == "ışık istanbul"
    assert tr_lower("Dükkân") == "dükkan"
    assert prefix_query("şehir") == "(şehir:* | şehr:*)"
    assert prefix_query('"tam ifade"') is None and prefix_query("kedi -köpek") is None
    assert prefix_query("a; drop table") == "(drop:* | drp:*) & (table:*)"  # yalnızca harfler
    from app.textsearch import highlight

    assert highlight("Yaşadığı şehri ancak tanır.", "sehir") == "Yaşadığı «şehri» ancak tanır."
    assert highlight("Hiçbir şey yok", "kitap") is None
    assert content_disposition("Şehir Işıkları.pdf").startswith('attachment; filename="Sehir Isiklari.pdf"')
    assert search_text("Şehir") == "şehir\nsehir"
    assert search_text("kitap") == "kitap"
    assert search_text(None) is None


def test_ocr_dil_dogrulama():
    assert ocr.validate_language("tur+eng") == "tur+eng"
    for bad in ("tur;rm -rf", "../x", "", "TUR"):
        with pytest.raises(ValueError):
            ocr.validate_language(bad)
    assert "tur" in ocr.available_languages()


# ---------------------------------------------------------------- OCR akışı


def test_yukleme_sonrasi_otomatik_ocr_ve_arama(client, headers, text_photo):
    doc = new_doc(client, headers, title="Roman taslağı")
    page = upload(client, headers, doc["id"], text_photo).json()["page"]
    run_worker()  # işleme + ardından OCR

    p = client.get(f"/api/v1/pages/{page['id']}", headers=headers).json()
    assert p["status"] == "ready" and p["ocr_status"] == "done"
    assert p["ocr_confidence"] > 80
    text = client.get(f"/api/v1/pages/{page['id']}/text", headers=headers).json()["text"]
    assert "Şehrin Işıkları" in text
    assert "çarşının" in text and "öğrenciler" in text

    def found(q):
        r = client.get("/api/v1/search", headers=headers, params={"q": q})
        assert r.status_code == 200, r.text
        return r.json()

    r = found("dükkânlar")
    assert r["total"] == 1 and r["items"][0]["hits"][0]["position"] == 1
    assert "«" in r["items"][0]["hits"][0]["snippet"]
    assert found("ŞEHRİN")["total"] == 1  # Türkçe büyük harf
    assert found("sehrin")["total"] == 1  # Türkçe karaktersiz yazım
    assert found("bardak")["total"] == 1  # kök: "bardakları"
    assert found("şehir")["total"] == 1  # ses düşmesi: metinde "şehri"
    r = found("sehir")
    assert r["total"] == 1 and "«Şehrin»" in r["items"][0]["hits"][0]["snippet"]  # Türkçe karaktersiz sorgu vurgulanır
    assert found("dükkan")["total"] == 1  # metinde "dükkânlar"
    assert found("öğrenci gökyüzü")["total"] == 1  # iki kelime birlikte
    assert found("öğrenci bilgisayar")["total"] == 0
    assert found("bilgisayar")["total"] == 0
    assert found('"yaşlı adam"')["total"] == 1  # kelime öbeği
    assert found("taslağı")["items"][0]["title_match"] is True

    # Belge listesinde metin araması
    r = client.get("/api/v1/documents", headers=headers, params={"q": "gökyüzüne"})
    assert r.json()["total"] == 1


def test_disa_aktarma_pdf_docx_txt(client, headers, text_photo):
    doc = new_doc(client, headers, title="Rapor: 2026/1")
    for _ in range(2):
        upload(client, headers, doc["id"], text_photo)
    run_worker()

    results = {}
    for fmt, extra in [("pdf", {}), ("docx", {"include_images": True}), ("txt", {})]:
        r = client.post(f"/api/v1/documents/{doc['id']}/export", headers=headers, json={"format": fmt, **extra})
        assert r.status_code == 202, r.text
        job_id = r.json()["id"]
        run_worker()
        job = client.get(f"/api/v1/jobs/{job_id}", headers=headers).json()
        assert job["status"] == "done", job
        assert job["result"]["pages"] == 2
        assert job["result"]["filename"] == f"Rapor 20261.{fmt}"
        dl = client.get(f"/api/v1/jobs/{job_id}/download", headers=headers)
        assert dl.status_code == 200
        assert f'filename="Rapor 20261.{fmt}"' in dl.headers["content-disposition"]
        results[fmt] = dl.content

    pdf = PdfReader(io.BytesIO(results["pdf"]))
    assert len(pdf.pages) == 2
    assert "Şehrin" in pdf.pages[1].extract_text()  # aranabilir metin katmanı
    assert pdf.metadata.title == "Rapor: 2026/1"
    assert abs(float(pdf.pages[0].mediabox.height) / float(pdf.pages[0].mediabox.width) - 1.414) < 0.1

    d = Docx(io.BytesIO(results["docx"]))
    body = "\n".join(p.text for p in d.paragraphs)
    assert "Rapor: 2026/1" in body and "öğrenciler" in body
    assert len(d.inline_shapes) == 2

    txt = results["txt"].decode("utf-8")
    assert txt.count("=== Sayfa") == 2 and "çarşının" in txt

    # Medya anahtarıyla (tarayıcı indirme bağlantısı) indirilebilir, anahtarsız indirilemez
    mt = client.post("/api/v1/auth/media-token", headers=headers).json()["token"]
    assert client.get(f"/api/v1/jobs/{job_id}/download", params={"t": mt}).status_code == 200
    assert client.get(f"/api/v1/jobs/{job_id}/download").status_code == 401
    # Erişim anahtarı (access token) ?t= olarak kullanılamaz
    access = headers["Authorization"].split()[1]
    assert client.get(f"/api/v1/jobs/{job_id}/download", params={"t": access}).status_code == 401


def test_bos_belge_disa_aktarilamaz(client, headers):
    doc = new_doc(client, headers)
    r = client.post(f"/api/v1/documents/{doc['id']}/export", headers=headers, json={"format": "pdf"})
    assert r.status_code == 400
    r = client.post(f"/api/v1/documents/{doc['id']}/export", headers=headers, json={"format": "exe"})
    assert r.status_code == 422


def test_ocr_dili_degisince_yeniden_tanima(client, headers, text_photo):
    doc = new_doc(client, headers, ocr_language="eng")
    page = upload(client, headers, doc["id"], text_photo).json()["page"]
    run_worker()
    eng_text = client.get(f"/api/v1/pages/{page['id']}/text", headers=headers).json()["text"]
    assert "çarşının" not in eng_text  # İngilizce model Türkçe harfleri tanımaz

    client.patch(f"/api/v1/documents/{doc['id']}", headers=headers, json={"ocr_language": "tur"})
    r = client.post(f"/api/v1/documents/{doc['id']}/reocr", headers=headers)
    assert r.status_code == 202 and len(r.json()) == 1
    run_worker()
    assert "çarşının" in client.get(f"/api/v1/pages/{page['id']}/text", headers=headers).json()["text"]


def test_gorsel_medya_anahtariyla(client, headers, text_photo):
    doc = new_doc(client, headers)
    page = upload(client, headers, doc["id"], text_photo).json()["page"]
    run_worker()
    mt = client.post("/api/v1/auth/media-token", headers=headers).json()
    assert mt["expires_in"] == 8 * 3600
    r = client.get(f"/api/v1/pages/{page['id']}/image/thumbnail", params={"t": mt["token"]})
    assert r.status_code == 200
    # Medya anahtarı API'de kullanılamaz
    r = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {mt['token']}"})
    assert r.status_code == 401


# ---------------------------------------------------------------- kitap modu


def test_kitap_cift_sayfa_yukleme(client, headers):
    data, _, _ = make_book_photo(curl=120)
    doc = new_doc(client, headers, title="Kitap", kind="book")
    cid = uuid.uuid4()
    r = upload(client, headers, doc["id"], data, client_id=cid)
    assert r.status_code == 201, r.text
    pages = r.json()["pages"]
    assert [p["split"] for p in pages] == ["left", "right"]
    assert [p["position"] for p in pages] == [1, 2] and all(p["dewarp"] for p in pages)

    # Tekrar gönderim iki sayfayı da tekrar oluşturmaz
    r = upload(client, headers, doc["id"], data, client_id=cid)
    assert r.status_code == 200 and len(r.json()["pages"]) == 2

    run_worker()
    detail = client.get(f"/api/v1/documents/{doc['id']}", headers=headers).json()
    assert detail["page_count"] == 2 and detail["status"] == "ready"
    left, right = detail["pages"]
    assert left["status"] == "ready" and 0.45 < left["split_at"] < 0.55
    lt = client.get(f"/api/v1/pages/{left['id']}/text", headers=headers).json()
    rt = client.get(f"/api/v1/pages/{right['id']}/text", headers=headers).json()
    assert lt["text"].startswith("Birinci Bölüm") and rt["text"].startswith("İkinci Bölüm")
    assert lt["confidence"] > 85 and rt["confidence"] > 85

    # Cilt çizgisi ve köşeler iki yarı için ortaktır; filtre her sayfaya özeldir
    r = client.patch(f"/api/v1/pages/{left['id']}", headers=headers, json={"split_at": 0.48, "filter": "gray"})
    assert r.status_code == 200
    run_worker()
    lp = client.get(f"/api/v1/pages/{left['id']}", headers=headers).json()
    rp = client.get(f"/api/v1/pages/{right['id']}", headers=headers).json()
    assert lp["split_at"] == rp["split_at"] == 0.48
    assert lp["filter"] == "gray" and rp["filter"] == "color"
    assert rp["revision"] == 1 and rp["status"] == "ready"
    corners = [[100, 100], [2900, 100], [2900, 2100], [100, 2100]]
    client.patch(f"/api/v1/pages/{right['id']}", headers=headers, json={"corners": corners})
    run_worker()
    assert client.get(f"/api/v1/pages/{left['id']}", headers=headers).json()["corners"] == corners

    # Bir yarıyı silmek ortak orijinal fotoğrafı silmez; ikisini silmek siler
    original = storage.absolute(f"documents/{doc['id']}/originals/{left['id']}.jpg")
    assert original.exists()
    client.delete(f"/api/v1/pages/{left['id']}", headers=headers)
    assert original.exists()
    assert client.get(f"/api/v1/pages/{right['id']}/image/original", headers=headers).status_code == 200
    client.delete(f"/api/v1/pages/{right['id']}", headers=headers)
    assert not original.exists()


def test_kitapta_tek_sayfa_yukleme(client, headers, text_photo):
    doc = new_doc(client, headers, kind="book")
    r = upload(client, headers, doc["id"], text_photo, spread="false")
    assert len(r.json()["pages"]) == 1 and r.json()["page"]["split"] == "none"
    single = r.json()["page"]
    r = client.patch(f"/api/v1/pages/{single['id']}", headers=headers, json={"split_at": 0.5})
    assert r.status_code == 400


# ---------------------------------------------------------------- belge kimliği (çevrim dışı)


def test_istemci_belge_kimligi_tekrar_gonderim(client, db, headers):
    did = str(uuid.uuid4())
    r1 = client.post("/api/v1/documents", headers=headers, json={"id": did, "title": "Çevrim dışı"})
    r2 = client.post("/api/v1/documents", headers=headers, json={"id": did, "title": "Çevrim dışı"})
    assert r1.status_code == 201 and r2.status_code == 200 and r2.json()["id"] == did
    make_user(db, "baska@example.com")
    other = auth(login(client, "baska@example.com"))
    r3 = client.post("/api/v1/documents", headers=other, json={"id": did, "title": "x"})
    assert r3.status_code == 409


# ---------------------------------------------------------------- klasör, etiket, ayarlar


def test_klasorler(client, headers):
    a = client.post("/api/v1/folders", headers=headers, json={"name": "Arşiv"}).json()
    b = client.post("/api/v1/folders", headers=headers, json={"name": "2026", "parent_id": a["id"]}).json()
    c = client.post("/api/v1/folders", headers=headers, json={"name": "Ocak", "parent_id": b["id"]}).json()
    # Döngü engellenir
    r = client.patch(f"/api/v1/folders/{a['id']}", headers=headers, json={"parent_id": c["id"]})
    assert r.status_code == 400
    r = client.patch(f"/api/v1/folders/{a['id']}", headers=headers, json={"parent_id": a["id"]})
    assert r.status_code == 400

    doc = new_doc(client, headers, folder_id=c["id"])
    folders = {f["name"]: f for f in client.get("/api/v1/folders", headers=headers).json()}
    assert folders["Ocak"]["document_count"] == 1
    r = client.get("/api/v1/documents", headers=headers, params={"folder_id": c["id"]})
    assert r.json()["total"] == 1
    # Üst klasör silinince alt klasörler silinir, belge kalır ve klasörsüz olur
    assert client.delete(f"/api/v1/folders/{a['id']}", headers=headers).status_code == 204
    assert client.get("/api/v1/folders", headers=headers).json() == []
    d = client.get(f"/api/v1/documents/{doc['id']}", headers=headers).json()
    assert d["folder_id"] is None
    assert client.get("/api/v1/documents", headers=headers, params={"unfiled": True}).json()["total"] == 1


def test_etiketler(client, headers):
    t1 = client.post("/api/v1/tags", headers=headers, json={"name": "Fatura", "color": "#ff0000"}).json()
    assert t1["color"] == "#FF0000"
    assert client.post("/api/v1/tags", headers=headers, json={"name": "fatura"}).status_code == 409
    assert client.post("/api/v1/tags", headers=headers, json={"name": "x", "color": "kirmizi"}).status_code == 422
    t2 = client.post("/api/v1/tags", headers=headers, json={"name": "Önemli"}).json()

    doc = new_doc(client, headers)
    new_doc(client, headers, title="Diğer")
    r = client.put(f"/api/v1/documents/{doc['id']}/tags", headers=headers, json={"tag_ids": [t1["id"], t2["id"]]})
    assert {t["name"] for t in r.json()["tags"]} == {"Fatura", "Önemli"}
    r = client.get("/api/v1/documents", headers=headers, params={"tag_id": t1["id"]})
    assert r.json()["total"] == 1 and r.json()["items"][0]["tags"]
    r = client.put(f"/api/v1/documents/{doc['id']}/tags", headers=headers, json={"tag_ids": [str(uuid.uuid4())]})
    assert r.status_code == 400
    client.patch(f"/api/v1/tags/{t1['id']}", headers=headers, json={"name": "Faturalar", "color": "#00aa00"})
    client.delete(f"/api/v1/tags/{t2['id']}", headers=headers)
    tags = client.get(f"/api/v1/documents/{doc['id']}", headers=headers).json()["tags"]
    assert [(t["name"], t["color"]) for t in tags] == [("Faturalar", "#00AA00")]


def test_ayarlar(client, headers, admin_headers):
    r = client.get("/api/v1/settings")  # oturumsuz
    assert r.status_code == 200 and r.json()["app_name"] == "Kitap Tarama"
    assert "tur" in r.json()["ocr_languages"]
    assert client.put("/api/v1/settings", headers=headers, json={"app_name": "X"}).status_code == 403
    r = client.put("/api/v1/settings", headers=admin_headers, json={"app_name": "Arşivim", "primary_color": "#0f766e"})
    assert r.json()["app_name"] == "Arşivim" and r.json()["primary_color"] == "#0F766E"
    assert client.put("/api/v1/settings", headers=admin_headers, json={"primary_color": "mavi"}).status_code == 422
    assert client.get("/api/v1/settings").json()["primary_color"] == "#0F766E"
