from __future__ import annotations

import gzip
import json
from pathlib import Path

import pytest
from sqlalchemy import delete, select

from app.models import Hospital, MedicalRate

ROOT = Path(__file__).resolve().parents[3]
PROCESSED = ROOT / "data" / "processed"

import importlib.util

_SPEC = importlib.util.spec_from_file_location(
    "load_processed_directory", ROOT / "scripts" / "load_processed_directory.py"
)
loader = importlib.util.module_from_spec(_SPEC)
assert _SPEC and _SPEC.loader
_SPEC.loader.exec_module(loader)


def test_normalize_hospital_keeps_attribution_and_drops_unattributed_rows():
    row = {
        "id": "59d0e2f0d8b147b5ae39e9db0f0f5c8d",
        "external_id": "aikosh_hospitals:1",
        "name": "  Chakraborty   Multi Speciality Hospital ",
        "city": "South Andaman",
        "state": "Andaman and Nicobar Islands",
        "lat": "11.6357989",
        "lon": None,
        "specialties": "not-a-list",
        "beds": "120",
        "source_name": "AIKosh National Hospital Directory (geo-coded)",
        "source_url": "https://example.test/directory",
        "source_retrieved_at": "2026-12-20",
        "unknown_column": "must not reach the database",
    }
    cleaned = loader.normalize_hospital(row)
    assert cleaned is not None
    assert cleaned["name"] == "Chakraborty Multi Speciality Hospital"
    assert cleaned["lat"] == pytest.approx(11.6357989)
    assert cleaned["lon"] is None
    assert cleaned["specialties"] == []
    assert cleaned["beds"] == 120
    assert "unknown_column" not in cleaned
    assert "id" not in cleaned  # the loader lets the model assign its own id

    missing_source = dict(row, source_url=None)
    assert loader.normalize_hospital(missing_source) is None


def test_normalize_rate_rejects_unpriceable_rows():
    ok = {
        "source_name": "CGHS Revised Rates (effective 13 Oct 2025, 2,584 procedures)",
        "source_url": "https://example.test/cghs.pdf",
        "code": "CN001",
        "procedure_name": "Consultation OPD",
        "category": "consultation",
        "base_amount": "350.0",
        "amount": "315.0",
        "currency": "INR",
    }
    cleaned = loader.normalize_rate(ok)
    assert cleaned is not None
    assert cleaned["base_amount"] == pytest.approx(350.0)

    assert loader.normalize_rate(dict(ok, base_amount="0")) is None
    assert loader.normalize_rate(dict(ok, amount=None)) is None
    assert loader.normalize_rate(dict(ok, code=None)) is None


def test_processed_backups_are_present_and_complete():
    """The committed backups must keep the documented 30,292 directory rows."""
    hospital_path = PROCESSED / "hospitals.jsonl.gz"
    assert hospital_path.exists(), "data/processed/hospitals.jsonl.gz is missing"

    total = 0
    with gzip.open(hospital_path, "rt", encoding="utf-8") as handle:
        for line in handle:
            if json.loads(line):
                total += 1
    assert total == 30292, f"expected the 30,292-row national directory, found {total}"


def test_loader_roundtrip_is_idempotent(client, db):
    """Loading the same rows twice must not duplicate them, and the API must see them."""
    hospital_path = PROCESSED / "hospitals.jsonl.gz"
    rows = []
    for index, row in enumerate(loader.read_jsonl_gz(hospital_path, limit=25)):
        cleaned = loader.normalize_hospital(row)
        if cleaned is not None:
            rows.append(cleaned)
    assert rows, "no rows parsed from the processed backup"

    external_ids = [row["external_id"] for row in rows]
    try:
        first = loader.upsert(db, Hospital, rows, loader.HOSPITAL_KEY)
        second = loader.upsert(db, Hospital, rows, loader.HOSPITAL_KEY)
        assert first == len(rows) and second == len(rows)
        stored = db.scalars(select(Hospital).where(Hospital.external_id.in_(external_ids))).all()
        assert len(stored) == len(rows), "upsert duplicated rows instead of updating them"

        sample = stored[0]
        response = client.get("/api/v1/hospitals/search",
                              params={"q": sample.city or sample.name, "limit": 5})
        assert response.status_code == 200, response.text
        assert response.json()["total"] >= 1
    finally:
        db.execute(delete(Hospital).where(Hospital.external_id.in_(external_ids)))
        db.execute(delete(MedicalRate).where(MedicalRate.source_name == "__pytest_loader__"))
        db.commit()
