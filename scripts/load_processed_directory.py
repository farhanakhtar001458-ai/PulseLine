#!/usr/bin/env python3
"""Load the committed national-directory backups into the database.

Why this exists
---------------
``scripts/ingest_healthcare_data.py`` parses the government sources from ``data/raw`` and then
writes both the cleaned backups (``data/processed/*.jsonl.gz``) **and** the database rows. The
processed backups are committed, so a fresh checkout, a CI runner or a sandbox without access to
``aikosh.indiaai.gov.in`` has the 30,292 directory rows on disk but an empty ``hospitals`` table.

Result: the product surfaces that read the directory ("National directory") render as empty while
the data appears to exist. This script closes that gap without touching the ETL's rules:

* it reads only ``data/processed/*.jsonl.gz``, it never downloads anything;
* it writes only ``hospitals`` and ``medical_rates``, the same two tables the ETL owns;
* it never deletes a row and never touches the curated ``providers`` / ``pricing_records`` tables;
* rows are upserted on the same keys the ETL uses (``external_id``; then
  ``source_name`` + ``code`` + ``procedure_name``), so running it twice changes nothing;
* a directory row still carries no price — promoting them into ``providers`` stays a separate,
  explicit step (``python -m app.scripts.import_directory_providers``).

Usage
-----
    python scripts/load_processed_directory.py --dry-run      # validate + count, no writes
    python scripts/load_processed_directory.py                # upsert hospitals + rates
    python scripts/load_processed_directory.py --limit 500    # debug
    python scripts/load_processed_directory.py --skip-rates   # hospitals only

The script prints the processed-file hashes, the row counts it wrote and the resulting table
totals. It never prints the database URL.
"""
from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import re
import sys
from pathlib import Path
from typing import Any, Iterable

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from sqlalchemy import func, select  # noqa: E402
from sqlalchemy.dialects.postgresql import insert as pg_insert  # noqa: E402
from sqlalchemy.dialects.sqlite import insert as sqlite_insert  # noqa: E402

from app.core.database import SessionLocal, engine, init_db  # noqa: E402
from app.models import Hospital, MedicalRate  # noqa: E402

HOSPITAL_KEY = ("external_id",)
RATE_KEY = ("source_name", "code", "procedure_name")
BATCH_SIZE = 1000
MAX_TEXT = 240

HOSPITAL_REQUIRED = ("external_id", "name", "source_name", "source_url", "source_retrieved_at")
RATE_REQUIRED = ("source_name", "source_url", "code", "procedure_name", "category", "base_amount")

HOSPITAL_COLUMNS = {column.name for column in Hospital.__table__.columns}
RATE_COLUMNS = {column.name for column in MedicalRate.__table__.columns}


def file_digest(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def read_jsonl_gz(path: Path, limit: int = 0) -> Iterable[dict[str, Any]]:
    """Yield parsed rows from a gzip JSONL backup, skipping lines that are not JSON objects."""
    with gzip.open(path, "rt", encoding="utf-8") as handle:
        for index, line in enumerate(handle):
            if limit and index >= limit:
                return
            line = line.strip()
            if not line:
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(row, dict):
                yield row


def _clean_str(value: Any) -> str | None:
    if value is None:
        return None
    text = re.sub(r"\s+", " ", str(value)).strip()
    return text or None


def _clean_float(value: Any) -> float | None:
    try:
        if value is None or value == "":
            return None
        number = float(value)
    except (TypeError, ValueError):
        return None
    if number != number:  # NaN
        return None
    return number


def normalize_hospital(row: dict[str, Any]) -> dict[str, Any] | None:
    """Map one backup row onto the ``hospitals`` columns.

    Returns ``None`` when the row cannot be attributed: the directory is evidence, so a row with
    no external id, no name or no source is dropped instead of being stored half-attributed.
    """
    cleaned: dict[str, Any] = {}
    for key, value in row.items():
        if key not in HOSPITAL_COLUMNS:
            continue
        if key in {"lat", "lon"}:
            cleaned[key] = _clean_float(value)
        elif key in {"specialties", "facilities"}:
            cleaned[key] = value if isinstance(value, list) else []
        elif key == "raw_payload":
            cleaned[key] = value if isinstance(value, dict) else {}
        elif key == "beds":
            try:
                cleaned[key] = int(value) if value not in (None, "") else None
            except (TypeError, ValueError):
                cleaned[key] = None
        elif key == "established_year":
            try:
                cleaned[key] = int(value) if value not in (None, "") else None
            except (TypeError, ValueError):
                cleaned[key] = None
        elif key in {"id", "created_at", "updated_at"}:
            continue
        elif key == "address" or key == "source_url" or key == "website":
            cleaned[key] = _clean_str(value)
        else:
            text = _clean_str(value)
            cleaned[key] = text[:MAX_TEXT] if text and len(text) > MAX_TEXT and key != "name" else text

    if not all(cleaned.get(field) for field in HOSPITAL_REQUIRED):
        return None
    return cleaned


def normalize_rate(row: dict[str, Any]) -> dict[str, Any] | None:
    """Map one backup row onto the ``medical_rates`` columns, or drop it when it is not priceable."""
    cleaned: dict[str, Any] = {}
    for key, value in row.items():
        if key not in RATE_COLUMNS or key in {"id", "created_at", "updated_at"}:
            continue
        if key in {"base_amount", "amount", "tier_multiplier", "accreditation_multiplier",
                   "ward_multiplier"}:
            cleaned[key] = _clean_float(value)
        elif key == "is_indicative":
            cleaned[key] = bool(value) if value is not None else True
        elif key in {"source_amounts"}:
            cleaned[key] = value if isinstance(value, dict) else {}
        else:
            text = _clean_str(value)
            cleaned[key] = text

    if not all(cleaned.get(field) for field in RATE_REQUIRED):
        return None
    if cleaned.get("base_amount", 0) <= 0 or cleaned.get("amount") is None:
        return None
    cleaned.setdefault("currency", "INR")
    return cleaned


def upsert(db, model, rows: list[dict[str, Any]], key_fields: tuple[str, ...]) -> int:
    """Insert-or-update in batches on a fixed key. Never deletes."""
    if not rows:
        return 0
    dialect = engine.dialect.name
    insert_fn = sqlite_insert if dialect == "sqlite" else pg_insert
    update_fields = [column.name for column in model.__table__.columns
                     if column.name not in key_fields and column.name not in {"id", "created_at"}]
    written = 0
    for start in range(0, len(rows), BATCH_SIZE):
        chunk = rows[start:start + BATCH_SIZE]
        statement = insert_fn(model).values(chunk)
        statement = statement.on_conflict_do_update(
            index_elements=list(key_fields),
            set_={field: getattr(statement.excluded, field) for field in update_fields},
        )
        db.execute(statement)
        written += len(chunk)
    db.commit()
    return written


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--processed-dir", type=Path, default=ROOT / "data" / "processed")
    parser.add_argument("--dry-run", action="store_true", help="Validate and count only")
    parser.add_argument("--limit", type=int, default=0, help="Debug: read at most N rows per file")
    parser.add_argument("--skip-rates", action="store_true", help="Load hospitals only")
    args = parser.parse_args()

    processed = args.processed_dir.resolve()
    hospital_path = processed / "hospitals.jsonl.gz"
    rate_path = processed / "medical_rates.jsonl.gz"
    if not hospital_path.exists():
        print(f"Missing processed backup: {hospital_path}")
        print("Run scripts/ingest_healthcare_data.py first, or pass --processed-dir.")
        return 2

    hospitals: list[dict[str, Any]] = []
    dropped_hospitals = 0
    for row in read_jsonl_gz(hospital_path, args.limit):
        cleaned = normalize_hospital(row)
        if cleaned is None:
            dropped_hospitals += 1
            continue
        hospitals.append(cleaned)

    rates: list[dict[str, Any]] = []
    dropped_rates = 0
    if rate_path.exists() and not args.skip_rates:
        for row in read_jsonl_gz(rate_path, args.limit):
            cleaned = normalize_rate(row)
            if cleaned is None:
                dropped_rates += 1
                continue
            rates.append(cleaned)

    print(f"processed dir: {processed}")
    print(f"hospitals.jsonl.gz sha256 {file_digest(hospital_path)[:16]}…  parsed {len(hospitals)}"
          f"  dropped {dropped_hospitals}")
    if rate_path.exists() and not args.skip_rates:
        print(f"medical_rates.jsonl.gz sha256 {file_digest(rate_path)[:16]}…  parsed {len(rates)}"
              f"  dropped {dropped_rates}")

    bhopal = sum(1 for row in hospitals
                 if "bhopal" in f"{row.get('city') or ''} {row.get('district') or ''}".lower())
    states = len({row.get("state") for row in hospitals if row.get("state")})
    print(f"bhopal rows: {bhopal} · states/UTs: {states}")

    if args.dry_run:
        print("dry run: nothing written")
        return 0

    init_db()
    with SessionLocal() as db:
        written_hospitals = upsert(db, Hospital, hospitals, HOSPITAL_KEY)
        written_rates = upsert(db, MedicalRate, rates, RATE_KEY) if rates else 0
        totals = {
            "hospitals": db.scalar(select(func.count()).select_from(Hospital)) or 0,
            "medical_rates": db.scalar(select(func.count()).select_from(MedicalRate)) or 0,
        }

    print(f"upserted hospitals: {written_hospitals} · medical rates: {written_rates}")
    print(f"table totals: hospitals={totals['hospitals']} medical_rates={totals['medical_rates']}")
    print("No price was created. Curated providers were not touched.")
    print("Next (optional): python -m app.scripts.import_directory_providers")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
