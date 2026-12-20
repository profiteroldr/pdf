import io
import uuid

import cv2
import numpy as np
import pytest
from PIL import Image
from rq import SimpleWorker

from app import storage
from app.queue import get_queue, get_redis
from tests.conftest import auth, login, make_user
from tests.synthetic import corner_error, make_photo

CORNERS = [[300, 350], [1700, 300], [1750, 2300], [250, 2250]]


def run_worker():
    SimpleWorker([get_queue()], connection=get_redis()).work(burst=True)


@pytest.fixture(scope="module")
def photo():
    data, expected = make_photo(CORNERS, size=(2000, 2600), seed=7)
    return data, expected


@pytest.fixture
def member_headers(client, db):
    make_user(db, "uye@example.com")
    return auth(login(client, "uye@example.com"))


def new_doc(client, headers, title="Sözleşme"):
    r = client.post("/api/v1/documents", headers=headers, json={"title": title})
    assert r.status_code == 201, r.text
    return r.json()


def upload(client, headers, doc_id, data, client_id=None):
    form = {"client_id": str(client_id)} if client_id else {}
    return client.post(
        f"/api/v1/documents/{doc_id}/pages",
        headers=headers,
        files={"file": ("sayfa.jpg", data, "image/jpeg")},
        data=form,
    )


def test_tam_akis_yukle_isle_indir(client, member_headers, photo):
    data, expected = photo
    doc = new_doc(client, member_headers)
    assert doc["status"] == "draft"

    r = upload(client, member_headers, doc["id"], data)
    assert r.status_code == 201, r.text
    page, job_id = r.json()["page"], r.json()["job_id"]
    assert page["status"] == "processing" and page["position"] == 1
    assert (page["original_width"], page["original_height"]) == (2000, 2600)

    run_worker()

    job = client.get(f"/api/v1/jobs/{job_id}", headers=member_headers).json()
    assert job["status"] == "done", job
    assert job["result"]["edge_found"] is True

    detail = client.get(f"/api/v1/documents/{doc['id']}", headers=member_headers).json()
    assert detail["status"] == "ready" and detail["page_count"] == 1
    p = detail["pages"][0]
    assert p["status"] == "ready"
    assert corner_error(p["corners"], expected) < 6

    for variant, ctype in [("original", "image/jpeg"), ("processed", "image/jpeg"), ("thumbnail", "image/jpeg")]:
        r = client.get(f"/api/v1/pages/{p['id']}/image/{variant}", headers=member_headers)
        assert r.status_code == 200 and r.headers["content-type"] == ctype
        img = cv2.imdecode(np.frombuffer(r.content, np.uint8), cv2.IMREAD_COLOR)
        assert img is not None
    assert img.shape[:2] != (2600, 2000)  # küçük görsel


def test_gorsel_giris_gerektirir(client, member_headers, photo):
    doc = new_doc(client, member_headers)
    page = upload(client, member_headers, doc["id"], photo[0]).json()["page"]
    assert client.get(f"/api/v1/pages/{page['id']}/image/original").status_code == 401


def test_ayni_client_id_ile_tekrar_yukleme(client, member_headers, photo):
    doc = new_doc(client, member_headers)
    cid = uuid.uuid4()
    r1 = upload(client, member_headers, doc["id"], photo[0], cid)
    r2 = upload(client, member_headers, doc["id"], photo[0], cid)
    assert r1.status_code == 201 and r2.status_code == 200
    assert r2.json()["duplicate"] is True and r2.json()["job_id"] is None
    assert r1.json()["page"]["id"] == r2.json()["page"]["id"]
    detail = client.get(f"/api/v1/documents/{doc['id']}", headers=member_headers).json()
    assert detail["page_count"] == 1


def test_gecersiz_dosya_ve_boyut_siniri(client, member_headers, monkeypatch):
    doc = new_doc(client, member_headers)
    r = upload(client, member_headers, doc["id"], b"resim degil")
    assert r.status_code == 400
    assert "okunamadı" in r.json()["detail"]

    from app.config import get_settings

    monkeypatch.setattr(get_settings(), "max_upload_mb", 1)
    big = np.random.default_rng(0).integers(0, 255, (1500, 1500, 3), dtype=np.uint8)
    ok, buf = cv2.imencode(".png", big)
    r = upload(client, member_headers, doc["id"], buf.tobytes())
    assert r.status_code == 413
    assert client.get(f"/api/v1/documents/{doc['id']}", headers=member_headers).json()["page_count"] == 0


def test_kenar_bulunamazsa_inceleme_bekler(client, member_headers):
    noise = cv2.GaussianBlur(
        np.random.default_rng(2).integers(0, 255, (1200, 900, 3), dtype=np.uint8), (0, 0), 25
    )
    ok, buf = cv2.imencode(".jpg", noise)
    doc = new_doc(client, member_headers)
    upload(client, member_headers, doc["id"], buf.tobytes())
    run_worker()
    detail = client.get(f"/api/v1/documents/{doc['id']}", headers=member_headers).json()
    assert detail["pages"][0]["status"] == "needs_review"
    assert detail["status"] == "ready"  # işlem bitti, kullanıcı isterse düzeltir


def test_elle_kose_filtre_dondurme(client, member_headers, photo):
    doc = new_doc(client, member_headers)
    page = upload(client, member_headers, doc["id"], photo[0]).json()["page"]
    run_worker()

    corners = [[200, 200], [1800, 200], [1800, 2400], [200, 2400]]
    r = client.patch(
        f"/api/v1/pages/{page['id']}",
        headers=member_headers,
        json={"corners": corners, "filter": "bw", "rotation": 90},
    )
    assert r.status_code == 200, r.text
    assert r.json()["page"]["revision"] == 1 and r.json()["page"]["status"] == "processing"
    run_worker()

    p = client.get(f"/api/v1/pages/{page['id']}", headers=member_headers).json()
    assert p["status"] == "ready" and p["filter"] == "bw" and p["corners"] == corners
    assert p["width"] > p["height"]  # 90° döndü: yatay
    r = client.get(f"/api/v1/pages/{page['id']}/image/processed", headers=member_headers)
    assert r.headers["content-type"] == "image/png"

    # Eski revizyonun dosyaları silinmiş olmalı
    files = sorted(f.name for f in storage.absolute(storage.page_dir(doc["id"], page["id"])).iterdir())
    assert files == ["ocr_r1.pdf", "processed_r1.png", "thumb_r1.jpg"]

    # Otomatik algılamaya geri dön
    client.patch(f"/api/v1/pages/{page['id']}", headers=member_headers, json={"auto_detect": True})
    run_worker()
    p = client.get(f"/api/v1/pages/{page['id']}", headers=member_headers).json()
    assert corner_error(p["corners"], photo[1]) < 6


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"rotation": 45},
        {"corners": [[0, 0], [10, 0], [10, 10]]},
        {"corners": [[0, 0], [10, 0], [10, 10], [0, 10]], "auto_detect": True},
    ],
)
def test_gecersiz_sayfa_duzenlemeleri(client, member_headers, photo, body):
    doc = new_doc(client, member_headers)
    page = upload(client, member_headers, doc["id"], photo[0]).json()["page"]
    r = client.patch(f"/api/v1/pages/{page['id']}", headers=member_headers, json=body)
    assert r.status_code in (400, 422)


def test_eski_is_yeni_ayarin_uzerine_yazmaz(client, db, member_headers, photo):
    """Kuyruktaki eski iş, sonradan yapılan düzenlemeyi ezmemeli."""
    doc = new_doc(client, member_headers)
    r = upload(client, member_headers, doc["id"], photo[0])
    first_job = r.json()["job_id"]
    page_id = r.json()["page"]["id"]
    client.patch(f"/api/v1/pages/{page_id}", headers=member_headers, json={"filter": "gray"})
    run_worker()  # iki iş de çalışır

    first = client.get(f"/api/v1/jobs/{first_job}", headers=member_headers).json()
    assert first["status"] == "done" and "skipped" in first["result"]
    p = client.get(f"/api/v1/pages/{page_id}", headers=member_headers).json()
    assert p["filter"] == "gray" and p["status"] == "ready"


def test_hatali_isleme_sayfayi_basarisiz_yapar(client, db, member_headers, photo, monkeypatch):
    from app import imaging

    def patla(*a, **k):
        raise RuntimeError("işleme hatası")

    doc = new_doc(client, member_headers)
    cid = uuid.uuid4()
    page_id = upload(client, member_headers, doc["id"], photo[0], cid).json()["page"]["id"]
    monkeypatch.setattr(imaging, "process", patla)
    run_worker()
    detail = client.get(f"/api/v1/documents/{doc['id']}", headers=member_headers).json()
    assert detail["status"] == "failed" and detail["pages"][0]["status"] == "failed"

    # Aynı sayfa tekrar gönderilirse yeniden işlenir
    monkeypatch.undo()
    r = upload(client, member_headers, doc["id"], photo[0], cid)
    assert r.status_code == 200 and r.json()["job_id"] is not None
    run_worker()
    assert client.get(f"/api/v1/pages/{page_id}", headers=member_headers).json()["status"] == "ready"


def test_siralama_ve_sayfa_silme(client, member_headers, photo):
    doc = new_doc(client, member_headers)
    ids = [upload(client, member_headers, doc["id"], photo[0]).json()["page"]["id"] for _ in range(3)]
    run_worker()

    new_order = [ids[2], ids[0], ids[1]]
    r = client.put(
        f"/api/v1/documents/{doc['id']}/pages/order", headers=member_headers, json={"page_ids": new_order}
    )
    assert r.status_code == 200
    assert [p["id"] for p in r.json()] == new_order

    bad = client.put(
        f"/api/v1/documents/{doc['id']}/pages/order", headers=member_headers, json={"page_ids": ids[:2]}
    )
    assert bad.status_code == 400

    assert client.delete(f"/api/v1/pages/{ids[0]}", headers=member_headers).status_code == 204
    detail = client.get(f"/api/v1/documents/{doc['id']}", headers=member_headers).json()
    assert [p["id"] for p in detail["pages"]] == [ids[2], ids[1]]
    assert [p["position"] for p in detail["pages"]] == [1, 2]
    assert detail["page_count"] == 2
    assert not storage.absolute(storage.page_dir(doc["id"], ids[0])).exists()


def test_islenirken_silinen_sayfa(client, db, member_headers, photo):
    doc = new_doc(client, member_headers)
    r = upload(client, member_headers, doc["id"], photo[0])
    client.delete(f"/api/v1/pages/{r.json()['page']['id']}", headers=member_headers)
    run_worker()
    job = client.get(f"/api/v1/jobs/{r.json()['job_id']}", headers=member_headers).json()
    assert job["status"] == "done" and "skipped" in job["result"]
    assert client.get(f"/api/v1/documents/{doc['id']}", headers=member_headers).json()["status"] == "draft"


def test_belge_listeleme_arama_ve_guncelleme(client, member_headers):
    for t in ("Tapu belgesi", "Kira sözleşmesi", "Fatura %50"):
        new_doc(client, member_headers, t)
    r = client.get("/api/v1/documents", headers=member_headers, params={"q": "sözleşme"})
    assert r.json()["total"] == 1
    r = client.get("/api/v1/documents", headers=member_headers, params={"q": "%"})
    assert [d["title"] for d in r.json()["items"]] == ["Fatura %50"]
    r = client.get("/api/v1/documents", headers=member_headers, params={"limit": 2})
    assert r.json()["total"] == 3 and len(r.json()["items"]) == 2

    doc_id = r.json()["items"][0]["id"]
    r = client.patch(
        f"/api/v1/documents/{doc_id}", headers=member_headers, json={"title": "Yeni ad", "kind": "book"}
    )
    assert r.json()["title"] == "Yeni ad" and r.json()["kind"] == "book"
    r = client.patch(
        f"/api/v1/documents/{doc_id}", headers=member_headers, json={"folder_id": str(uuid.uuid4())}
    )
    assert r.status_code == 400


def test_silme_yetkisi(client, db, member_headers, admin_headers, photo):
    doc = new_doc(client, member_headers)
    upload(client, member_headers, doc["id"], photo[0])
    make_user(db, "baska@example.com")
    other = auth(login(client, "baska@example.com"))
    assert client.delete(f"/api/v1/documents/{doc['id']}", headers=other).status_code == 403
    # Başka üye görebilir ama silemez; yönetici silebilir
    assert client.get(f"/api/v1/documents/{doc['id']}", headers=other).status_code == 200
    assert client.delete(f"/api/v1/documents/{doc['id']}", headers=admin_headers).status_code == 204
    assert client.get(f"/api/v1/documents/{doc['id']}", headers=member_headers).status_code == 404
    assert not storage.absolute(storage.document_dir(doc["id"])).exists()


def test_heic_benzeri_dikey_exif_yukleme(client, member_headers):
    img = Image.new("RGB", (800, 600), "white")
    exif = img.getexif()
    exif[0x0112] = 6
    buf = io.BytesIO()
    img.save(buf, "JPEG", exif=exif)
    doc = new_doc(client, member_headers)
    page = upload(client, member_headers, doc["id"], buf.getvalue()).json()["page"]
    assert (page["original_width"], page["original_height"]) == (600, 800)
