import io
import os
import time
import zipfile

from rq import SimpleWorker

from app import backup, storage
from app.queue import get_queue, get_redis
from app.worker import run as worker_run
from tests.conftest import auth, login, make_user
from tests.synthetic import make_photo

CORNERS = [[300, 350], [1700, 300], [1750, 2300], [250, 2250]]


def run_worker():
    SimpleWorker([get_queue()], connection=get_redis()).work(burst=True)


def _job(client, headers, job_id):
    return client.get(f"/api/v1/jobs/{job_id}", headers=headers).json()


def test_yedek_al_ve_geri_yukle(client, admin_headers):
    data, _ = make_photo(CORNERS, size=(2000, 2600), seed=3)
    doc = client.post("/api/v1/documents", headers=admin_headers, json={"title": "Önemli sözleşme"}).json()
    tag = client.post("/api/v1/tags", headers=admin_headers, json={"name": "Hukuk", "color": "#112233"}).json()
    client.put(f"/api/v1/documents/{doc['id']}/tags", headers=admin_headers, json={"tag_ids": [tag["id"]]})
    page = client.post(
        f"/api/v1/documents/{doc['id']}/pages", headers=admin_headers,
        files={"file": ("a.jpg", data, "image/jpeg")},
    ).json()["page"]
    run_worker()

    r = client.post("/api/v1/backups", headers=admin_headers)
    assert r.status_code == 202
    run_worker()
    job = _job(client, admin_headers, r.json()["id"])
    assert job["status"] == "done", job
    name = job["result"]["name"]
    assert job["result"]["counts"]["documents"] == 1 and job["result"]["files"] >= 4

    backups = client.get("/api/v1/backups", headers=admin_headers).json()
    assert [b["name"] for b in backups] == [name] and backups[0]["automatic"] is False
    zbytes = client.get(f"/api/v1/backups/{name}/download", headers=admin_headers).content
    with zipfile.ZipFile(io.BytesIO(zbytes)) as zf:
        names = zf.namelist()
        assert "manifest.json" in names and "data/pages.jsonl" in names
        assert any(n.endswith("/original.jpg") or "/originals/" in n for n in names)
        assert not any(n.startswith("files/backups") for n in names)

    # Veriyi boz: belgeyi sil, yeni belge ekle
    client.delete(f"/api/v1/documents/{doc['id']}", headers=admin_headers)
    client.post("/api/v1/documents", headers=admin_headers, json={"title": "Sonradan eklenen"})

    bad = client.post("/api/v1/backups/restore", headers=admin_headers, json={"name": name, "confirm": "evet"})
    assert bad.status_code == 400
    r = client.post("/api/v1/backups/restore", headers=admin_headers, json={"name": name, "confirm": "GERİ YÜKLE"})
    assert r.status_code == 202
    run_worker()
    job = _job(client, admin_headers, r.json()["id"])  # yönetici yedekte de var: oturum sürer
    assert job["status"] == "done", job

    docs = client.get("/api/v1/documents", headers=admin_headers).json()["items"]
    assert [d["title"] for d in docs] == ["Önemli sözleşme"]
    assert docs[0]["tags"][0]["color"] == "#112233"
    assert client.get(f"/api/v1/pages/{page['id']}/image/processed", headers=admin_headers).status_code == 200
    r = client.get("/api/v1/search", headers=admin_headers, params={"q": "sözleşme"})
    assert r.json()["total"] == 1
    # Yedek dosyası geri yüklemeden sonra hâlâ yerinde
    assert backup.backup_path(name).exists()


def test_yedek_yetki_ve_guvenlik(client, db, admin_headers):
    make_user(db, "uye@example.com")
    member = auth(login(client, "uye@example.com"))
    assert client.get("/api/v1/backups", headers=member).status_code == 403
    assert client.post("/api/v1/backups", headers=member).status_code == 403
    for name in ("../../etc/passwd", "yedek-x.zip", "..%2F..%2Fapp.db"):
        r = client.get(f"/api/v1/backups/{name}/download", headers=admin_headers)
        assert r.status_code in (400, 404)
    r = client.post(
        "/api/v1/backups/upload", headers=admin_headers,
        files={"file": ("yedek.zip", b"zip degil", "application/zip")},
    )
    assert r.status_code == 400


def test_yabanci_zip_geri_yuklenemez(client, admin_headers):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("manifest.json", '{"app": "baska"}')
        zf.writestr("files/../../kotu.txt", "x")
    r = client.post(
        "/api/v1/backups/upload", headers=admin_headers,
        files={"file": ("yedek-20260101-000000.zip", buf.getvalue(), "application/zip")},
    )
    assert r.status_code == 201
    r = client.post(
        "/api/v1/backups/restore", headers=admin_headers,
        json={"name": "yedek-20260101-000000.zip", "confirm": "GERI YUKLE"},
    )
    run_worker()
    job = _job(client, admin_headers, r.json()["id"])
    assert job["status"] == "failed" and "yedeği değil" in job["error"]


def test_otomatik_yedek_zamanlayici_ve_eskileri_silme(client, admin_headers, monkeypatch):
    from app.config import get_settings

    get_redis().delete(worker_run.LAST_BACKUP_KEY, "tarama:yedek_kilidi")
    assert worker_run.maybe_backup() is True
    assert worker_run.maybe_backup() is False  # süre dolmadı
    run_worker()
    autos = [b for b in backup.list_backups() if b["automatic"]]
    assert len(autos) == 1

    # Eski otomatik yedekler budanır
    monkeypatch.setattr(get_settings(), "backup_keep", 2)
    for i in range(3):
        (backup.backup_dir() / f"yedek-2025010{i}-000000-oto.zip").write_bytes(b"x")
        os.utime(backup.backup_dir() / f"yedek-2025010{i}-000000-oto.zip", (1, 1))
    removed = backup.prune(2)
    assert len(removed) == 2 and len([b for b in backup.list_backups() if b["automatic"]]) == 2
    for b in backup.list_backups():
        backup.backup_path(b["name"]).unlink()


def test_eski_disa_aktarmalar_silinir():
    old = storage.absolute("documents/x/exports/eski.pdf")
    new = storage.absolute("documents/x/exports/yeni.pdf")
    for f in (old, new):
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_bytes(b"%PDF")
    os.utime(old, (time.time() - 30 * 86400,) * 2)
    assert worker_run.cleanup_exports() == 1
    assert not old.exists() and new.exists()
    storage.delete_tree("documents/x")


def test_zamanlayici_ayri_surecte_ve_ana_surec_kapaninca_kapanir():
    import inspect

    src = inspect.getsource(worker_run)
    assert "threading" not in src  # fork + iş parçacığı kilitlenmesine karşı
    t = time.monotonic()
    worker_run.scheduler_main(parent_pid=-1)  # ana süreç yok → hemen çıkar
    assert time.monotonic() - t < 5
