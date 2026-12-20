#!/usr/bin/env python3
r"""Guard-railed production ingestion workflow for the all-India hospital directory.

This is deliberately separate from ``ingest_healthcare_data.py``. It refuses to touch a database
until the operator has (a) identified a Neon production target, (b) recorded a verified Neon
branch/PITR snapshot, and (c) placed the exact source files in a local raw directory.

It never prints the database URL, password, API key, or connection exception text. The only
target identifier it prints is a SHA-256 fingerprint of host + database + role. The host itself is
not printed.

Usage
-----
    export DATABASE_URL='postgresql://...neon.tech/...?sslmode=require'
    python scripts/production_ingest.py --preflight
    python scripts/production_ingest.py --execute \
      --expected-fingerprint sha256:... \
      --backup-kind neon_branch --backup-ref br-... --backup-verified-at 2026-12-20T18:00:00Z \
      --raw-dir data/raw --processed-dir data/processed-prod-2026-12-20

``--preflight`` is read-only. ``--execute`` re-runs the same read-only checks, then performs the
ETL's idempotent upserts, then re-runs the checks and queries the live production API. There is no
force flag and no way to skip backup verification.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Any

import httpx
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import Engine, URL, make_url
from sqlalchemy.exc import SQLAlchemyError

ROOT = Path(__file__).resolve().parents[1]
ETL = ROOT / "scripts" / "ingest_healthcare_data.py"

# Exact bytes validated in the staging run. A missing or altered file stops the deployment.
EXPECTED_RAW = {
    "hospital_directory.csv": "1136ffe3f85a2d16d455dc8d6ed8587d5868edf4eb11174237420584a8942f97",
    "cghs_rate_2025.pdf": "7ced56e4a0c970e4d108e3df4f239c006abc714fdd536dfe8a53ca6bfc933b14",
    "hbp_package_rates.csv": "05c8f44e8599133ca751239655a50bf0061901f3f65519f8fde6212ee90fd399",
}

SEARCHES = ("Bhopal", "Indore", "Mumbai", "462001")
FORBIDDEN_PAYLOAD_KEYS = {
    "price", "amount", "rating", "quality", "quality_score", "doctors", "doctor_availability",
    "availability", "accreditation_rating", "star_rating",
}
CURATED_HASH_TABLES = ("providers", "pricing_records", "services", "pricing_sources",
                       "knowledge_documents")
COUNT_ONLY_TABLES = ("users", "appointments", "healthcare_plans", "healthcare_plan_items",
                     "medical_reports", "consent_records")
REQUIRED_TABLES = ("hospitals", "medical_rates")
REQUIRED_COLUMNS = {
    "hospitals": {"external_id", "name", "city", "district", "state", "pincode",
                  "verification_status", "source_url", "source_name"},
    "medical_rates": {"source_name", "code", "procedure_name", "is_indicative"},
}
LOCK_KEY = "pulseline:all_india_hospital_directory"


class GuardError(RuntimeError):
    """A deliberate refusal, not a database error."""


def _fail(message: str) -> None:
    raise GuardError(message)


def validate_database_url(raw: str | None = None) -> URL:
    """Return a psycopg URL for a Neon endpoint, or refuse.

    This is intentionally strict: production credentials must point at a Neon TLS endpoint. There
    is no "allow local" switch, so this script cannot be used accidentally against SQLite or a
    developer database.
    """
    raw = (raw if raw is not None else os.environ.get("DATABASE_URL", "")).strip()
    if not raw:
        _fail("DATABASE_URL is not set. Refusing to continue without an explicit production URL.")
    try:
        url = make_url(raw)
    except Exception as exc:  # noqa: BLE001 - do not echo the URL
        _fail(f"DATABASE_URL is not a valid SQLAlchemy URL ({type(exc).__name__}).")

    if url.drivername in {"postgres", "postgresql"}:
        url = url.set(drivername="postgresql+psycopg")
    if not url.drivername.startswith("postgresql"):
        _fail("Refusing a non-PostgreSQL DATABASE_URL.")
    host = (url.host or "").lower()
    if not host.endswith(".neon.tech"):
        _fail("Refusing a non-Neon host. The target must end in .neon.tech.")
    if host in {"localhost", "127.0.0.1", "::1"} or host.startswith("127."):
        _fail("Refusing a local database host.")
    if not url.database:
        _fail("DATABASE_URL has no database name.")
    sslmode = (url.query.get("sslmode") or "").lower()
    if sslmode not in {"require", "verify-ca", "verify-full"}:
        _fail("Refusing a Neon URL without sslmode=require (or stricter).")
    return url


def target_fingerprint(url: URL, database: str, role: str) -> str:
    """Stable, non-reversible identifier for the exact target; never includes the host in output."""
    material = f"{(url.host or '').lower()}|{database}|{role}".encode()
    return "sha256:" + hashlib.sha256(material).hexdigest()[:32]


def scrub(text: str, url: URL | None = None) -> str:
    """Remove a URL/password from text before it reaches a terminal or report."""
    if url is not None:
        candidates = [url.password, url.render_as_string(hide_password=False)]
        for value in candidates:
            if value:
                text = text.replace(value, "***")
    return text


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def raw_status(raw_dir: Path) -> dict[str, Any]:
    """Check the exact three source bytes without treating absence as an identity failure."""
    found: dict[str, str] = {}
    missing: list[str] = []
    mismatched: list[str] = []
    for name, expected in EXPECTED_RAW.items():
        path = raw_dir / name
        if not path.is_file():
            missing.append(name)
            continue
        actual = sha256_file(path)
        found[name] = actual
        if actual != expected:
            mismatched.append(f"{name} (expected {expected[:12]}…, got {actual[:12]}…)")
    return {"dir": str(raw_dir.resolve()), "found": found, "missing": missing,
            "mismatched": mismatched, "ok": not missing and not mismatched}


def verify_raw_inputs(raw_dir: Path) -> dict[str, str]:
    """Require the exact three source bytes used to validate the import; refuse a silent partial."""
    status = raw_status(raw_dir)
    if status["missing"]:
        _fail("Missing required raw input(s): " + ", ".join(status["missing"]) +
              ". The ETL will not be run on a partial input set.")
    if status["mismatched"]:
        _fail("Raw input hash mismatch: " + "; ".join(status["mismatched"]))
    return status["found"]


def make_engine(url: URL) -> Engine:
    # One connection holds the advisory lock while preflight needs a second short-lived one.
    # connect_timeout is supported by psycopg.
    return create_engine(url, pool_pre_ping=True, pool_size=2, max_overflow=1,
                         connect_args={"connect_timeout": 20})


def scalar(conn, sql: str, params: dict[str, Any] | None = None):
    return conn.execute(text(sql), params or {}).scalar()


def table_counts(conn, tables: tuple[str, ...]) -> dict[str, int]:
    return {table: int(scalar(conn, f'SELECT count(*) FROM "{table}"') or 0)
            for table in tables}


def row_fingerprint(conn, table: str) -> dict[str, Any]:
    """Count + md5 of canonical row text. The hash is reported; row contents are not."""
    row = conn.execute(text(
        f'SELECT count(*) AS n, '
        f"coalesce(md5(string_agg(t::text, '|' ORDER BY t::text)), md5('')) AS digest "
        f'FROM "{table}" t'
    )).one()
    return {"rows": int(row.n), "md5": row.digest}


def inspect_schema(conn) -> dict[str, Any]:
    tables = set(inspect(conn).get_table_names())
    missing = [table for table in REQUIRED_TABLES if table not in tables]
    if missing:
        _fail("Required ingestion table(s) missing: " + ", ".join(missing) +
              ". Refusing to create schema in production; apply the reviewed schema separately.")
    tracked = sorted(set(CURATED_HASH_TABLES + COUNT_ONLY_TABLES))
    missing_tracked = [table for table in tracked if table not in tables]
    if missing_tracked:
        _fail("Cannot prove curated data is untouched because table(s) are missing: " +
              ", ".join(missing_tracked) + ".")
    columns = {table: sorted(col["name"] for col in inspect(conn).get_columns(table))
               for table in REQUIRED_TABLES}
    for table, required in REQUIRED_COLUMNS.items():
        absent = sorted(required - set(columns[table]))
        if absent:
            _fail(f"{table} is missing required column(s): {', '.join(absent)}")

    indexes = {
        table: [row[0] for row in conn.execute(text(
            "SELECT indexdef FROM pg_indexes "
            "WHERE schemaname = current_schema() AND tablename = :table"
        ), {"table": table})]
        for table in REQUIRED_TABLES
    }
    if not any("UNIQUE" in ddl and "external_id" in ddl for ddl in indexes["hospitals"]):
        _fail("hospitals has no UNIQUE index on external_id; upsert would be unsafe.")
    rate_ddl = " ".join(indexes["medical_rates"])
    if not ("UNIQUE" in rate_ddl and "source_name" in rate_ddl
            and "code" in rate_ddl and "procedure_name" in rate_ddl):
        _fail("medical_rates has no UNIQUE index on (source_name, code, procedure_name).")
    return {"columns": columns, "indexes": indexes}


def duplicate_counts(conn) -> dict[str, int]:
    hospital_dupes = int(scalar(conn, (
        "SELECT count(*) FROM (SELECT external_id FROM hospitals "
        "GROUP BY external_id HAVING count(*) > 1) d"
    )) or 0)
    rate_dupes = int(scalar(conn, (
        "SELECT count(*) FROM (SELECT source_name, code, procedure_name FROM medical_rates "
        "GROUP BY source_name, code, procedure_name HAVING count(*) > 1) d"
    )) or 0)
    return {"hospitals_external_id": hospital_dupes, "medical_rates_key": rate_dupes}


def coverage(conn) -> dict[str, Any]:
    searches = {}
    for term in SEARCHES:
        pattern = f"%{term}%"
        searches[term] = int(scalar(conn, (
            "SELECT count(*) FROM hospitals WHERE "
            "name ILIKE :q OR city ILIKE :q OR district ILIKE :q OR state ILIKE :q "
            "OR pincode ILIKE :q"
        ), {"q": pattern}) or 0)
    return {
        "states": int(scalar(conn, "SELECT count(DISTINCT state) FROM hospitals "
                                    "WHERE state IS NOT NULL AND state <> ''") or 0),
        "cities": int(scalar(conn, "SELECT count(DISTINCT city) FROM hospitals "
                                    "WHERE city IS NOT NULL AND city <> ''") or 0),
        "searches": searches,
    }


def curated_snapshot(conn) -> dict[str, Any]:
    counts = table_counts(conn, CURATED_HASH_TABLES + COUNT_ONLY_TABLES)
    hashes = {table: row_fingerprint(conn, table) for table in CURATED_HASH_TABLES}
    return {"counts": counts, "hashes": hashes}


def read_target(conn) -> dict[str, Any]:
    row = conn.execute(text(
        "SELECT current_database() AS database, current_user AS role, "
        "current_setting('server_version') AS version"
    )).one()
    return {"database": row.database, "role": row.role, "server_version": row.version}


def preflight(engine: Engine, url: URL, include_raw: bool = True) -> dict[str, Any]:
    with engine.connect() as conn:
        target = read_target(conn)
        fingerprint = target_fingerprint(url, target["database"], target["role"])
        schema = inspect_schema(conn)
        report = {
            "mode": "preflight",
            "target_fingerprint": fingerprint,
            "database": target["database"],
            "role": target["role"],
            "server_version": target["server_version"],
            "schema": schema,
            "counts": table_counts(conn, REQUIRED_TABLES + CURATED_HASH_TABLES + COUNT_ONLY_TABLES),
            "duplicates": duplicate_counts(conn),
            "coverage": coverage(conn),
            "curated": curated_snapshot(conn),
        }
    if include_raw:
        report["raw"] = raw_status(Path(os.environ.get("RAW_DIR", "data/raw")))
    return report


def _forbidden_keys(value: Any, path: str = "") -> list[str]:
    found: list[str] = []
    if isinstance(value, dict):
        for key, child in value.items():
            child_path = f"{path}.{key}" if path else str(key)
            if str(key).lower() in FORBIDDEN_PAYLOAD_KEYS:
                found.append(child_path)
            found.extend(_forbidden_keys(child, child_path))
    elif isinstance(value, list):
        for index, child in enumerate(value):
            found.extend(_forbidden_keys(child, f"{path}[{index}]"))
    return found


def validate_api_payload(total: int, body: dict[str, Any]) -> dict[str, Any]:
    """Reject a live response that claims manufactured values or loses the unverified label."""
    if total <= 0:
        _fail("Live API reports zero hospital rows after the ETL.")
    results = body.get("results") or []
    if not results:
        _fail("Live API returned no Bhopal result after the ETL.")
    for row in results:
        if row.get("is_verified") is not False:
            _fail("Live API result is missing is_verified=false. Is the backend code deployed?")
        if row.get("verification_label") != "Unverified directory listing":
            _fail("Live API result is missing the 'Unverified directory listing' label.")
    present = _forbidden_keys(body)
    if present:
        _fail("Live API result exposes a forbidden value field: " + ", ".join(present))
    return {
        "total_hospitals": total,
        "bhopal_total": int(body.get("total", 0)),
        "first_name": results[0].get("name"),
        "is_verified": results[0].get("is_verified"),
        "verification_label": results[0].get("verification_label"),
    }


def check_api(api_base: str) -> dict[str, Any]:
    """Verify the live API returns unverified listings and no fabricated value fields."""
    base = api_base.rstrip("/")
    if not base.startswith("https://"):
        _fail("Production API base must use https://.")
    last_error: str | None = None
    for attempt in range(3):
        try:
            search_totals: dict[str, int] = {}
            primary_body: dict[str, Any] | None = None
            with httpx.Client(timeout=90.0, follow_redirects=True) as client:
                cities = client.get(f"{base}/api/v1/hospitals/search/cities", params={"limit": 1})
                cities.raise_for_status()
                total = int(cities.json().get("total_hospitals", 0))
                for term in SEARCHES:
                    search = client.get(f"{base}/api/v1/hospitals/search",
                                        params={"q": term, "limit": 2})
                    search.raise_for_status()
                    body = search.json()
                    found = int(body.get("total", 0))
                    if found <= 0:
                        _fail(f"Live API returned no result for the required search {term!r}.")
                    validate_api_payload(total, body)
                    search_totals[term] = found
                    if term == "Bhopal":
                        primary_body = body
            if primary_body is None:
                _fail("Live API check did not produce a Bhopal payload.")
            result = validate_api_payload(total, primary_body)
            result["search_totals"] = search_totals
            return result
        except GuardError:
            raise
        except Exception as exc:  # noqa: BLE001 - retry network/cold start; never print URL
            last_error = type(exc).__name__
            if attempt < 2:
                time.sleep(5)
    _fail(f"Live API verification failed ({last_error or 'unknown error'}).")


def parse_verified_at(value: str) -> str:
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        _fail("--backup-verified-at must be an ISO-8601 timestamp.")
    if parsed.tzinfo is None:
        _fail("--backup-verified-at must include a timezone.")
    return parsed.isoformat()


def execute(args: argparse.Namespace, engine: Engine, url: URL) -> dict[str, Any]:
    if args.backup_kind not in {"neon_branch", "neon_pitr", "managed_snapshot", "pg_dump"}:
        _fail("--backup-kind must be neon_branch, neon_pitr, managed_snapshot or pg_dump.")
    if not args.backup_ref.strip():
        _fail("--backup-ref is required; no production write without a verified backup.")
    verified_at = parse_verified_at(args.backup_verified_at)
    raw = verify_raw_inputs(Path(args.raw_dir))
    before = preflight(engine, url, include_raw=False)
    if args.expected_fingerprint != before["target_fingerprint"]:
        _fail("Target fingerprint does not match --expected-fingerprint. Refusing to write.")

    guard = engine.connect()
    try:
        locked = guard.execute(text("SELECT pg_try_advisory_lock(hashtext(:key))"),
                               {"key": LOCK_KEY}).scalar()
        if not locked:
            _fail("Another production ingestion appears to hold the advisory lock.")
        # Re-check after acquiring the lock, so a concurrent schema change is visible.
        after_lock = preflight(engine, url, include_raw=False)
        if after_lock["target_fingerprint"] != before["target_fingerprint"]:
            _fail("Target changed between preflight and execution.")

        env = os.environ.copy()
        env["DATABASE_URL"] = url.render_as_string(hide_password=False)
        command = [
            sys.executable, str(ETL), "--skip-download",
            "--raw-dir", str(Path(args.raw_dir).resolve()),
            "--processed-dir", str(Path(args.processed_dir).resolve()),
        ]
        try:
            process = subprocess.run(command, cwd=str(ROOT), env=env, capture_output=True,
                                     text=True, timeout=1800)
        except subprocess.TimeoutExpired:
            _fail(f"ETL exceeded 1800 seconds. Backup remains "
                  f"{args.backup_kind}:{args.backup_ref}; no retry was attempted.")
        except OSError as exc:
            _fail(f"Could not start the ETL ({type(exc).__name__}). No database write was made.")
        if process.returncode != 0:
            tail = "\n".join((process.stdout + "\n" + process.stderr).splitlines()[-40:])
            _fail("ETL failed with exit code "
                  f"{process.returncode}. Backup remains {args.backup_kind}:{args.backup_ref}. "
                  "No retry was attempted.\n" + scrub(tail, url))

        after = preflight(engine, url, include_raw=False)
    finally:
        try:
            guard.execute(text("SELECT pg_advisory_unlock(hashtext(:key))"), {"key": LOCK_KEY})
        except Exception:  # noqa: BLE001 - release is best effort; do not mask the real failure
            pass
        finally:
            guard.close()

    changed = [table for table, snapshot in before["curated"]["hashes"].items()
               if snapshot != after["curated"]["hashes"].get(table)]
    changed += [table for table, count in before["curated"]["counts"].items()
                if count != after["curated"]["counts"].get(table)]
    if changed:
        _fail("Curated data changed during ingestion: " + ", ".join(sorted(set(changed))) +
              f". Backup {args.backup_kind}:{args.backup_ref} must be retained for review.")

    api = check_api(args.api_base)
    return {
        "mode": "execute",
        "backup": {"kind": args.backup_kind, "ref": args.backup_ref,
                   "verified_at": verified_at},
        "target_fingerprint": before["target_fingerprint"],
        "raw": raw,
        "before": before,
        "after": after,
        "curated_changed": [],
        "api": api,
        "etl": {
            "returncode": process.returncode,
            "tail": "\n".join((process.stdout + "\n" + process.stderr).splitlines()[-20:]),
        },
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--preflight", action="store_true", help="read-only identity and count check")
    mode.add_argument("--execute", action="store_true", help="run guarded ETL after backup proof")
    parser.add_argument("--raw-dir", default="data/raw")
    parser.add_argument("--processed-dir", default="data/processed")
    parser.add_argument("--api-base", default="https://pulseline-api.onrender.com")
    parser.add_argument("--expected-fingerprint")
    parser.add_argument("--backup-kind")
    parser.add_argument("--backup-ref")
    parser.add_argument("--backup-verified-at")
    parser.add_argument("--report-file")
    args = parser.parse_args(argv)

    url = None
    engine = None
    try:
        url = validate_database_url()
        engine = make_engine(url)
        os.environ["RAW_DIR"] = str(Path(args.raw_dir).resolve())
        if args.preflight:
            report = preflight(engine, url)
        else:
            missing = [name for name in ("expected_fingerprint", "backup_kind", "backup_ref",
                                         "backup_verified_at") if not getattr(args, name)]
            if missing:
                _fail("--execute requires: " + ", ".join("--" + m.replace("_", "-")
                                                          for m in missing))
            report = execute(args, engine, url)
        rendered = json.dumps(report, indent=2, default=str)
        if args.report_file:
            Path(args.report_file).write_text(rendered + "\n", encoding="utf-8")
            print(f"Report written to {args.report_file}")
        else:
            print(rendered)
        return 0
    except GuardError as exc:
        print(f"REFUSED: {exc}", file=sys.stderr)
        return 2
    except SQLAlchemyError as exc:
        print("REFUSED: database connection/query failed "
              f"({type(exc).__name__}); credentials and URL were not printed.", file=sys.stderr)
        return 2
    finally:
        if engine is not None:
            engine.dispose()


if __name__ == "__main__":
    raise SystemExit(main())
