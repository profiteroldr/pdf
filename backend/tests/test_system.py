import uuid

from rq import SimpleWorker

from app.bootstrap import ensure_initial_admin
from app.config import get_settings
from app.models import Job, JobStatus, Role, User
from app.queue import get_queue, get_redis
from app.worker import jobs
from tests.conftest import auth, login, make_user


def test_saglik_kontrolu(client):
    r = client.get("/api/v1/health")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"
    assert r.json()["database"] and r.json()["queue"]


def test_test_isi_uctan_uca(client, db, admin_headers):
    r = client.post("/api/v1/system/test-job", headers=admin_headers)
    assert r.status_code == 202
    job_id = r.json()["id"]
    assert r.json()["status"] == "queued"

    # Kuyruktaki işi gerçek bir RQ worker'ı ile işle
    SimpleWorker([get_queue()], connection=get_redis()).work(burst=True)

    r = client.get(f"/api/v1/jobs/{job_id}", headers=admin_headers)
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "done"
    assert body["progress"] == 100
    assert body["result"] == {"message": "pong"}
    assert body["started_at"] and body["finished_at"]


def test_hatali_is_kaydedilir(client, db, admin, monkeypatch):
    def patlar(db, job):
        raise RuntimeError("bilerek hata")

    monkeypatch.setitem(jobs.HANDLERS, "ping", patlar)
    job = jobs.enqueue(db, "ping", created_by_id=admin.id)
    try:
        jobs.run_job(str(job.id))
    except RuntimeError:
        pass
    db.expire_all()
    job = db.get(Job, job.id)
    assert job.status == JobStatus.FAILED
    assert "bilerek hata" in job.error


def test_test_isi_yalnizca_yonetici(client, db):
    make_user(db, "uye@example.com")
    r = client.post("/api/v1/system/test-job", headers=auth(login(client, "uye@example.com")))
    assert r.status_code == 403


def test_olmayan_is(client, admin_headers):
    r = client.get(f"/api/v1/jobs/{uuid.uuid4()}", headers=admin_headers)
    assert r.status_code == 404


def test_ilk_yonetici_olusturma(db, monkeypatch):
    monkeypatch.setenv("INITIAL_ADMIN_EMAIL", "Ilk@Example.com")
    monkeypatch.setenv("INITIAL_ADMIN_PASSWORD", "ilk-yonetici-sifre")
    get_settings.cache_clear()
    try:
        ensure_initial_admin(db)
        ensure_initial_admin(db)  # ikinci çağrı yeni kullanıcı eklememeli
    finally:
        get_settings.cache_clear()
    users = db.query(User).all()
    assert len(users) == 1
    assert users[0].email == "ilk@example.com"
    assert users[0].role == Role.ADMIN


def test_postgres_adresi_normallestirilir(monkeypatch):
    from app.config import Settings

    s = Settings(database_url="postgres://a:b@h:5432/d", secret_key="x" * 40)
    assert s.database_url == "postgresql+psycopg://a:b@h:5432/d"


def test_ilk_yonetici_eszamanli_baslangic(db, monkeypatch):
    """İki API süreci aynı anda açıldığında ikincisi çökmemeli."""
    from app import bootstrap

    monkeypatch.setenv("INITIAL_ADMIN_EMAIL", "ilk@example.com")
    monkeypatch.setenv("INITIAL_ADMIN_PASSWORD", "ilk-yonetici-sifre")
    get_settings.cache_clear()
    make_user(db, "ilk@example.com", Role.ADMIN)
    # Diğer süreç kullanıcı sayısını 0 görmüş gibi davran
    monkeypatch.setattr(bootstrap, "select", lambda *a: __import__("sqlalchemy").select(*a).where(False))
    try:
        bootstrap.ensure_initial_admin(db)  # hata fırlatmamalı
    finally:
        get_settings.cache_clear()
    assert db.query(User).count() == 1


def test_web_paneli_ve_spa_yonlendirmesi(tmp_path):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app.main import mount_web

    (tmp_path / "assets").mkdir()
    (tmp_path / "index.html").write_text("<html>panel</html>")
    (tmp_path / "assets" / "app.js").write_text("console.log(1)")
    (tmp_path / "sw.js").write_text("//sw")
    app = FastAPI()

    @app.get("/api/v1/health")
    def h():
        return {"ok": True}

    mount_web(app, tmp_path)
    c = TestClient(app)
    assert c.get("/api/v1/health").json() == {"ok": True}
    assert c.get("/belge/123").text == "<html>panel</html>"  # uygulama içi adres
    assert c.get("/").text == "<html>panel</html>"
    assert c.get("/assets/app.js").text == "console.log(1)"
    assert c.get("/sw.js").headers["cache-control"] == "no-cache"
    assert c.get("/api/v1/yok").status_code == 404
    assert c.get("/../../etc/passwd").text == "<html>panel</html>"


def test_android_uygulamasi_cors(client):
    r = client.options(
        "/api/v1/auth/login",
        headers={"Origin": "https://localhost", "Access-Control-Request-Method": "POST"},
    )
    assert r.headers.get("access-control-allow-origin") == "https://localhost"
    r = client.options(
        "/api/v1/auth/login",
        headers={"Origin": "https://kotu-site.com", "Access-Control-Request-Method": "POST"},
    )
    assert "access-control-allow-origin" not in r.headers
