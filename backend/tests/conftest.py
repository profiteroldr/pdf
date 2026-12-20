"""Test ortamı.

Testler gerçek PostgreSQL ve Redis ile çalışır (SQLite kullanılmaz, çünkü canlı
ortamla birebir aynı davranış istenir). Adresler ortam değişkenlerinden alınır:

    TEST_DATABASE_URL  (varsayılan: postgresql+psycopg://tarama:tarama@localhost:5432/tarama_test)
    TEST_REDIS_URL     (varsayılan: redis://localhost:6379/15)

Docker ile çalıştırmak için: docs/kurulum.md → "Testler".
"""

import os
import tempfile

os.environ["STORAGE_DIR"] = tempfile.mkdtemp(prefix="tarama-test-")
os.environ["DATABASE_URL"] = os.getenv(
    "TEST_DATABASE_URL", "postgresql+psycopg://tarama:tarama@localhost:5432/tarama_test"
)
os.environ["REDIS_URL"] = os.getenv("TEST_REDIS_URL", "redis://localhost:6379/15")
os.environ["SECRET_KEY"] = "test-" + "x" * 40
os.environ["ENVIRONMENT"] = "test"
os.environ["QUEUE_NAME"] = "tarama-test"
os.environ.pop("INITIAL_ADMIN_EMAIL", None)
os.environ.pop("INITIAL_ADMIN_PASSWORD", None)

import pytest  # noqa: E402
from alembic.config import Config  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import text  # noqa: E402

from alembic import command  # noqa: E402
from app.db import Base, SessionLocal, engine  # noqa: E402
from app.models import Role, User  # noqa: E402
from app.queue import get_redis  # noqa: E402
from app.security import hash_password  # noqa: E402

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PASSWORD = "dogru-sifre-123"


@pytest.fixture(scope="session", autouse=True)
def _schema():
    with engine.begin() as conn:
        conn.execute(text("DROP SCHEMA public CASCADE; CREATE SCHEMA public;"))
    cfg = Config(os.path.join(BACKEND_DIR, "alembic.ini"))
    cfg.set_main_option("script_location", os.path.join(BACKEND_DIR, "alembic"))
    command.upgrade(cfg, "head")  # şema migration ile kurulur, migration da test edilmiş olur
    yield


@pytest.fixture(autouse=True)
def _clean():
    yield
    tables = ", ".join(t.name for t in Base.metadata.sorted_tables)
    with engine.begin() as conn:
        conn.execute(text(f"TRUNCATE {tables} CASCADE"))
    get_redis().flushdb()


@pytest.fixture
def db():
    with SessionLocal() as session:
        yield session


@pytest.fixture
def client():
    from app.main import app

    with TestClient(app) as c:
        yield c


def make_user(db, email: str, role: Role = Role.MEMBER, active: bool = True) -> User:
    user = User(
        email=email,
        full_name=email.split("@")[0],
        password_hash=hash_password(PASSWORD),
        role=role,
        is_active=active,
    )
    db.add(user)
    db.commit()
    return user


def login(client, email: str, password: str = PASSWORD) -> dict:
    r = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    return r.json()


def auth(tokens: dict) -> dict:
    return {"Authorization": f"Bearer {tokens['access_token']}"}


@pytest.fixture
def admin(db):
    return make_user(db, "yonetici@example.com", Role.ADMIN)


@pytest.fixture
def admin_headers(client, admin):
    return auth(login(client, admin.email))
