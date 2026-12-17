"""Test setup: a separate `haricot_test` database in the compose Postgres.

Run from backend/ with the dev compose file active (db exposed on 127.0.0.1:5433):
    uv run pytest
The schema is created with the real Alembic migrations, so they are tested too.
"""

import os
from pathlib import Path

from dotenv import dotenv_values

BACKEND = Path(__file__).resolve().parents[1]
_env = dotenv_values(BACKEND.parent / ".env")

# Must be set before anything imports app.config / app.db.
os.environ["POSTGRES_USER"] = _env.get("POSTGRES_USER") or "haricot"
os.environ["POSTGRES_PASSWORD"] = _env.get("POSTGRES_PASSWORD") or ""
# 127.0.0.1, not localhost: on Windows localhost tries ::1 first and hangs.
os.environ["POSTGRES_HOST"] = os.environ.get("TEST_POSTGRES_HOST", "127.0.0.1")
os.environ["POSTGRES_PORT"] = os.environ.get("TEST_POSTGRES_PORT", "5433")
os.environ["POSTGRES_DB"] = "haricot_test"
os.environ["NS_API_SECRET"] = "test-secret"
os.environ["CF_ACCESS_TEAM_DOMAIN"] = "test.cloudflareaccess.com"
os.environ["CF_ACCESS_AUD"] = "test-aud"
os.environ["ALLOWED_EMAIL"] = "me@example.com"
# Strava: test values only; tests/test_strava.py fakes the Strava API (no real requests).
os.environ["STRAVA_CLIENT_ID"] = "4242"
os.environ["STRAVA_CLIENT_SECRET"] = "test-client-secret"
os.environ["STRAVA_VERIFY_TOKEN"] = "test-verify-token"
os.environ["APP_ENCRYPTION_KEY"] = "test-encryption-key"
os.environ["FITNESS_BASE_URL"] = "https://fitness.example.test"
# Requests without a CF-Ray header pass, as on the dev PC; test_auth.py sends CF-Ray.
os.environ["ALLOW_LOCAL_WITHOUT_ACCESS"] = "true"

import pytest  # noqa: E402
from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import create_engine, text  # noqa: E402

from app.config import get_settings  # noqa: E402
from app.db import SessionLocal, engine  # noqa: E402
from app.main import app  # noqa: E402
from app.models import Base  # noqa: E402


@pytest.fixture(scope="session", autouse=True)
def database():
    admin_url = get_settings().database_url.set(database="postgres")
    admin = create_engine(admin_url, isolation_level="AUTOCOMMIT")
    with admin.connect() as conn:
        conn.execute(text("DROP DATABASE IF EXISTS haricot_test WITH (FORCE)"))
        conn.execute(text("CREATE DATABASE haricot_test"))
    admin.dispose()

    command.upgrade(Config(str(BACKEND / "alembic.ini")), "head")
    yield
    engine.dispose()


@pytest.fixture(autouse=True)
def clean_tables():
    yield
    tables = ", ".join(t.name for t in Base.metadata.sorted_tables)
    with engine.begin() as conn:
        conn.execute(text(f"TRUNCATE {tables} RESTART IDENTITY CASCADE"))


@pytest.fixture
def session():
    with SessionLocal() as s:
        yield s


@pytest.fixture
def client():
    return TestClient(app)
