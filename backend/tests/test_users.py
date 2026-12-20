from app.models import Role
from tests.conftest import PASSWORD, auth, login, make_user

URL = "/api/v1/users"


def test_uye_kullanici_listesini_goremez(client, db):
    make_user(db, "uye@example.com")
    r = client.get(URL, headers=auth(login(client, "uye@example.com")))
    assert r.status_code == 403


def test_yonetici_kullanici_olusturur(client, admin_headers):
    r = client.post(
        URL,
        headers=admin_headers,
        json={"email": "Yeni@Example.com", "full_name": "Yeni Üye", "password": "uzun-sifre-1"},
    )
    assert r.status_code == 201, r.text
    assert r.json()["email"] == "yeni@example.com"
    assert r.json()["role"] == "member"
    login(client, "yeni@example.com", "uzun-sifre-1")

    r = client.post(
        URL,
        headers=admin_headers,
        json={"email": "yeni@example.com", "full_name": "Tekrar", "password": "uzun-sifre-1"},
    )
    assert r.status_code == 409
    assert len(client.get(URL, headers=admin_headers).json()) == 2


def test_kisa_sifre_reddedilir(client, admin_headers):
    r = client.post(
        URL,
        headers=admin_headers,
        json={"email": "a@example.com", "full_name": "A", "password": "kisa"},
    )
    assert r.status_code == 422


def test_hesap_kapatilinca_oturum_duser(client, db, admin_headers):
    user = make_user(db, "uye@example.com")
    tokens = login(client, user.email)
    r = client.patch(f"{URL}/{user.id}", headers=admin_headers, json={"is_active": False})
    assert r.status_code == 200
    assert client.get("/api/v1/auth/me", headers=auth(tokens)).status_code == 401
    r = client.post("/api/v1/auth/login", json={"email": user.email, "password": PASSWORD})
    assert r.status_code == 401


def test_yonetici_sifre_sifirlar_ve_rol_verir(client, db, admin_headers):
    user = make_user(db, "uye@example.com")
    r = client.patch(
        f"{URL}/{user.id}",
        headers=admin_headers,
        json={"password": "sifirlanan-sifre", "role": "admin", "full_name": "Ad Soyad"},
    )
    assert r.status_code == 200
    assert r.json()["role"] == "admin"
    assert r.json()["full_name"] == "Ad Soyad"
    login(client, user.email, "sifirlanan-sifre")


def test_son_yonetici_korunur(client, admin, admin_headers):
    r = client.patch(f"{URL}/{admin.id}", headers=admin_headers, json={"role": "member"})
    assert r.status_code == 400
    r = client.patch(f"{URL}/{admin.id}", headers=admin_headers, json={"is_active": False})
    assert r.status_code == 400


def test_ikinci_yonetici_varsa_rol_dusurulebilir(client, db, admin, admin_headers):
    make_user(db, "ikinci@example.com", Role.ADMIN)
    r = client.patch(f"{URL}/{admin.id}", headers=admin_headers, json={"role": "member"})
    assert r.status_code == 200


def test_olmayan_kullanici(client, admin_headers):
    r = client.patch(
        f"{URL}/00000000-0000-0000-0000-000000000000", headers=admin_headers, json={}
    )
    assert r.status_code == 404
