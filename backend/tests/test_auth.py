from app.models import Role
from tests.conftest import PASSWORD, auth, login, make_user


def test_giris_basarili_ve_me(client, db):
    make_user(db, "uye@example.com")
    tokens = login(client, "UYE@example.com")  # e-posta büyük/küçük harf duyarsız
    assert tokens["token_type"] == "bearer"
    r = client.get("/api/v1/auth/me", headers=auth(tokens))
    assert r.status_code == 200
    body = r.json()
    assert body["email"] == "uye@example.com"
    assert body["role"] == "member"
    assert "password_hash" not in body
    assert body["last_login_at"] is not None


def test_hatali_sifre_ve_olmayan_kullanici_ayni_yanit(client, db):
    make_user(db, "uye@example.com")
    r1 = client.post("/api/v1/auth/login", json={"email": "uye@example.com", "password": "yanlis"})
    r2 = client.post("/api/v1/auth/login", json={"email": "yok@example.com", "password": "yanlis"})
    assert r1.status_code == r2.status_code == 401
    assert r1.json() == r2.json()


def test_pasif_kullanici_giremez(client, db):
    make_user(db, "pasif@example.com", active=False)
    r = client.post("/api/v1/auth/login", json={"email": "pasif@example.com", "password": PASSWORD})
    assert r.status_code == 401


def test_token_olmadan_erisim_yok(client):
    assert client.get("/api/v1/auth/me").status_code == 401
    r = client.get("/api/v1/auth/me", headers={"Authorization": "Bearer bozuk"})
    assert r.status_code == 401


def test_refresh_token_access_yerine_kullanilamaz(client, db):
    make_user(db, "uye@example.com")
    tokens = login(client, "uye@example.com")
    r = client.get(
        "/api/v1/auth/me", headers={"Authorization": f"Bearer {tokens['refresh_token']}"}
    )
    assert r.status_code == 401


def test_refresh_yeni_token_verir(client, db):
    make_user(db, "uye@example.com")
    tokens = login(client, "uye@example.com")
    r = client.post("/api/v1/auth/refresh", json={"refresh_token": tokens["refresh_token"]})
    assert r.status_code == 200
    assert client.get("/api/v1/auth/me", headers=auth(r.json())).status_code == 200
    # access token refresh olarak kullanılamaz
    r = client.post("/api/v1/auth/refresh", json={"refresh_token": tokens["access_token"]})
    assert r.status_code == 401


def test_sifre_degisince_eski_oturumlar_kapanir(client, db):
    make_user(db, "uye@example.com")
    old = login(client, "uye@example.com")
    r = client.post(
        "/api/v1/auth/change-password",
        headers=auth(old),
        json={"current_password": PASSWORD, "new_password": "yeni-sifre-456"},
    )
    assert r.status_code == 200
    new = r.json()
    assert client.get("/api/v1/auth/me", headers=auth(old)).status_code == 401
    r = client.post("/api/v1/auth/refresh", json={"refresh_token": old["refresh_token"]})
    assert r.status_code == 401
    assert client.get("/api/v1/auth/me", headers=auth(new)).status_code == 200
    login(client, "uye@example.com", "yeni-sifre-456")


def test_sifre_degistirme_mevcut_sifre_kontrolu(client, db):
    make_user(db, "uye@example.com")
    tokens = login(client, "uye@example.com")
    r = client.post(
        "/api/v1/auth/change-password",
        headers=auth(tokens),
        json={"current_password": "yanlis", "new_password": "yeni-sifre-456"},
    )
    assert r.status_code == 400
    r = client.post(
        "/api/v1/auth/change-password",
        headers=auth(tokens),
        json={"current_password": PASSWORD, "new_password": "kisa"},
    )
    assert r.status_code == 422


def test_cok_fazla_hatali_deneme_kilitler(client, db):
    make_user(db, "uye@example.com", Role.MEMBER)
    for _ in range(10):
        r = client.post(
            "/api/v1/auth/login", json={"email": "uye@example.com", "password": "yanlis"}
        )
        assert r.status_code == 401
    r = client.post("/api/v1/auth/login", json={"email": "uye@example.com", "password": PASSWORD})
    assert r.status_code == 429


def test_ilk_kurulum_yonetici_olusturur(client, db):
    assert client.get("/api/v1/auth/setup").json() == {"needed": True}
    r = client.post(
        "/api/v1/auth/setup",
        json={"email": "Yusuf@Example.com", "full_name": "Yusuf", "password": "kurulum-sifresi-1"},
    )
    assert r.status_code == 201, r.text
    me = client.get("/api/v1/auth/me", headers=auth(r.json())).json()
    assert me["email"] == "yusuf@example.com" and me["role"] == "admin"
    assert client.get("/api/v1/auth/setup").json() == {"needed": False}
    # İkinci kez çalışmaz: başkası yönetici olamaz
    r = client.post(
        "/api/v1/auth/setup",
        json={"email": "kotu@example.com", "full_name": "X", "password": "baska-sifre-123"},
    )
    assert r.status_code == 409
    login(client, "yusuf@example.com", "kurulum-sifresi-1")


def test_ilk_kurulum_kullanici_varken_kapali(client, db):
    make_user(db, "uye@example.com")
    assert client.get("/api/v1/auth/setup").json() == {"needed": False}
    r = client.post(
        "/api/v1/auth/setup",
        json={"email": "a@example.com", "full_name": "A", "password": "uzun-sifre-123"},
    )
    assert r.status_code == 409
    r = client.post("/api/v1/auth/setup", json={"email": "a@example.com", "full_name": "A", "password": "kisa"})
    assert r.status_code == 422
