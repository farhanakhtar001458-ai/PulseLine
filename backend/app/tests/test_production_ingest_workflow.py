"""Safety tests for the production ingestion guard (no database connection is made)."""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
SCRIPT = ROOT / "scripts" / "production_ingest.py"

spec = importlib.util.spec_from_file_location("production_ingest_guard", SCRIPT)
guard = importlib.util.module_from_spec(spec)
assert spec.loader is not None
sys.modules[spec.name] = guard
spec.loader.exec_module(guard)


@pytest.mark.parametrize("database_url", [
    "",
    "sqlite:///production.db",
    "postgresql://user:pass@localhost/production",
    "postgresql://user:pass@db.example.com/production?sslmode=require",
    "postgresql://user:pass@ep-example.ap-southeast-1.aws.neon.tech/production",
])
def test_refuses_anything_but_tls_neon_postgres(database_url):
    with pytest.raises(guard.GuardError):
        guard.validate_database_url(database_url)


def test_accepts_neon_tls_and_uses_psycopg_driver():
    url = guard.validate_database_url(
        "postgresql://user:pass@ep-example.ap-southeast-1.aws.neon.tech/neondb?sslmode=require"
    )
    assert url.drivername == "postgresql+psycopg"
    assert url.database == "neondb"


def test_fingerprint_is_stable_and_does_not_reveal_host_or_password():
    url = guard.validate_database_url(
        "postgresql://owner:very-secret@ep-example.ap-southeast-1.aws.neon.tech/neondb?sslmode=require"
    )
    fingerprint = guard.target_fingerprint(url, "neondb", "neondb_owner")
    assert fingerprint == guard.target_fingerprint(url, "neondb", "neondb_owner")
    assert "neon.tech" not in fingerprint
    assert "very-secret" not in fingerprint
    assert fingerprint.startswith("sha256:")


def test_scrub_removes_password_and_rendered_url():
    url = guard.validate_database_url(
        "postgresql://owner:very-secret@ep-example.ap-southeast-1.aws.neon.tech/neondb?sslmode=require"
    )
    rendered = guard.scrub(
        "connect postgresql://owner:very-secret@ep-example.ap-southeast-1.aws.neon.tech/neondb"
        " password=very-secret",
        url,
    )
    assert "very-secret" not in rendered


def test_raw_status_reports_partial_input_without_crashing(tmp_path):
    status = guard.raw_status(tmp_path)
    assert status["ok"] is False
    assert set(status["missing"]) == set(guard.EXPECTED_RAW)
    assert status["found"] == {}


def test_verified_at_requires_timezone():
    with pytest.raises(guard.GuardError):
        guard.parse_verified_at("2026-12-20T18:00:00")
    assert guard.parse_verified_at("2026-12-20T18:00:00Z").endswith("+00:00")


def test_api_payload_accepts_explicitly_unverified_listing():
    payload = {
        "total": 168,
        "results": [{"name": "Example Hospital", "is_verified": False,
                     "verification_label": "Unverified directory listing"}],
    }
    checked = guard.validate_api_payload(30292, payload)
    assert checked["total_hospitals"] == 30292
    assert checked["bhopal_total"] == 168
    assert checked["is_verified"] is False


def test_api_payload_rejects_verified_or_valued_listing():
    missing = {"total": 1, "results": [{"name": "Example Hospital"}]}
    with pytest.raises(guard.GuardError):
        guard.validate_api_payload(1, missing)

    valued = {"total": 1, "results": [{
        "name": "Example Hospital", "is_verified": False,
        "verification_label": "Unverified directory listing", "cost": {"price": 500},
    }]}
    with pytest.raises(guard.GuardError):
        guard.validate_api_payload(1, valued)

    empty = {"total": 0, "results": []}
    with pytest.raises(guard.GuardError):
        guard.validate_api_payload(0, empty)
