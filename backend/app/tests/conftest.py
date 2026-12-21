from __future__ import annotations

import os
import tempfile
from pathlib import Path

import pytest

# Configure an isolated database BEFORE importing the app so settings pick it up.
_TMP = Path(tempfile.mkdtemp(prefix="pulseline-tests-"))
os.environ.setdefault("DATABASE_URL", f"sqlite:///{_TMP / 'test.db'}")
os.environ.setdefault("ENVIRONMENT", "test")
os.environ.setdefault("JWT_SECRET", "test-secret-not-for-production")
os.environ.setdefault("RATE_LIMIT_PER_MINUTE", "100000")
os.environ.setdefault("AUTH_RATE_LIMIT_PER_MINUTE", "100000")
os.environ.setdefault("SEED_ADMIN_EMAIL", "admin@pulseline.in")
os.environ.setdefault("SEED_ADMIN_PASSWORD", "Admin@12345")
os.environ.setdefault("SEED_PATIENT_EMAIL", "patient@pulseline.in")
os.environ.setdefault("SEED_PATIENT_PASSWORD", "Patient@12345")
os.environ.setdefault("SEED_DEMO_ACCOUNTS", "true")
os.environ.pop("GEMINI_API_KEY", None)
os.environ.pop("SARVAM_API_KEY", None)
os.environ.pop("GOOGLE_MAPS_API_KEY", None)

from fastapi.testclient import TestClient  # noqa: E402

from app.core.database import SessionLocal, init_db  # noqa: E402
from app.main import app  # noqa: E402
from app.scripts.seed import seed_all  # noqa: E402


@pytest.fixture(scope="session")
def client():
    init_db()
    seed_all(verbose=False)
    from app.ml.train_cost_model import train

    train()
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture(scope="session")
def db():
    session = SessionLocal()
    yield session
    session.close()


def _login(client: TestClient, email: str, password: str) -> dict:
    response = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['tokens']['access_token']}"}


@pytest.fixture(scope="session")
def patient_headers(client):
    return _login(client, "patient@pulseline.in", "Patient@12345")


@pytest.fixture(scope="session")
def admin_headers(client):
    return _login(client, "admin@pulseline.in", "Admin@12345")
