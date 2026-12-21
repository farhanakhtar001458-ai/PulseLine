"""Promote the national hospital directory into the curated provider registry.

Why
---
``hospitals`` is the ingest staging table (30,292 rows). ``providers`` is the table every
product surface reads: discovery, compare, quote requests, admin price entry. Until now it
held only the 19 curated Bhopal providers, so a facility found in another state could never
receive a price record.

This script copies the directory rows into ``providers`` with ``listing_status =
"directory_listing"``. **It never creates a price.** A directory row has no published price,
so importing one must not make it look priced: every price surface excludes
``directory_listing`` providers, and the estimator's modelled numbers come from a separate,
labelled model (``app.services.modelled_pricing_service``).

Usage
-----
    python -m app.scripts.import_directory_providers --dry-run
    python -m app.scripts.import_directory_providers
    python -m app.scripts.import_directory_providers --limit 500
    python -m app.scripts.import_directory_providers --undo

Idempotent: rows are keyed by slug ``dir-<external_id>``, so re-running updates in place.
"""
from __future__ import annotations

import argparse
import re

from sqlalchemy import delete, func, select

from app.core.database import SessionLocal, init_db
from app.models import Hospital, Provider

LISTING_STATUS = "directory_listing"
SLUG_PREFIX = "dir-"
BATCH_SIZE = 1000

DIRECTORY_NOTE = (
    "Imported from the AIKosh/NIHFW national hospital directory. No price list has been "
    "collected for this facility; any amount shown anywhere in PulseLine for it is a labelled "
    "model estimate, not this facility's price."
)


def _slug(external_id: str, hospital_id: str) -> str:
    raw = (external_id or hospital_id).strip().lower()
    slug = re.sub(r"[^a-z0-9]+", "-", raw).strip("-")
    return (SLUG_PREFIX + slug)[:80]


def _provider_type(row: Hospital) -> str:
    blob = " ".join(
        str(value or "").lower() for value in (row.hospital_category, row.care_type, row.name)
    )
    if "diagnostic" in blob or "imaging" in blob or "scan" in blob or "pathlab" in blob:
        return "diagnostic_centre"
    if "medical college" in blob or "district hospital" in blob or "civil hospital" in blob:
        return "government_hospital"
    if "clinic" in blob:
        return "clinic"
    return "hospital"


def _payload(row: Hospital) -> dict:
    return {
        "slug": _slug(row.external_id, row.id),
        "name": (row.name or "Unnamed facility")[:200],
        "provider_type": _provider_type(row),
        "category": "directory_listing",
        "branch": None,
        "address": row.address,
        "locality": row.district,
        "city": (row.city or "")[:80] or "Unknown",
        "state": (row.state or "")[:80] or "Unknown",
        "phone": row.phone,
        "website": row.website,
        "lat": row.lat,
        "lon": row.lon,
        "geo_precision": row.geo_precision or "unknown",
        "listing_status": LISTING_STATUS,
        "services_summary": ", ".join((row.specialties or [])[:6]) or None,
        "notes": DIRECTORY_NOTE,
        "source_url": row.source_url,
        "retrieved_at": row.source_retrieved_at,
        "emergency_capability": "unknown",
    }


def run(*, limit: int = 0, dry_run: bool = False, batch_size: int = BATCH_SIZE) -> dict:
    init_db()
    db = SessionLocal()
    summary = {
        "scanned": 0,
        "created": 0,
        "updated": 0,
        "skipped": 0,
        "directory_providers": 0,
        "curated_providers": 0,
        "dry_run": dry_run,
    }
    try:
        query = select(Hospital).order_by(Hospital.external_id.asc())
        if limit:
            query = query.limit(limit)
        existing = {
            provider.slug: provider
            for provider in db.scalars(
                select(Provider).where(Provider.slug.like(f"{SLUG_PREFIX}%"))
            ).all()
        }
        rows = db.scalars(query).all()
        pending = 0
        for row in rows:
            summary["scanned"] += 1
            data = _payload(row)
            provider = existing.get(data["slug"])
            if provider is None:
                if not dry_run:
                    db.add(Provider(**data))
                summary["created"] += 1
            else:
                changed = False
                for key, value in data.items():
                    if getattr(provider, key) != value:
                        setattr(provider, key, value)
                        changed = True
                if changed:
                    summary["updated"] += 1
                    summary["skipped"] += 0 if dry_run else 0
                else:
                    summary["skipped"] += 1
            pending += 1
            if not dry_run and pending >= batch_size:
                db.commit()
                pending = 0
        if not dry_run:
            db.commit()
        summary["directory_providers"] = db.scalar(
            select(func.count()).select_from(Provider).where(Provider.listing_status == LISTING_STATUS)
        ) or 0
        summary["curated_providers"] = db.scalar(
            select(func.count()).select_from(Provider).where(Provider.listing_status != LISTING_STATUS)
        ) or 0
    finally:
        db.close()
    return summary


def undo() -> dict:
    init_db()
    db = SessionLocal()
    try:
        result = db.execute(delete(Provider).where(Provider.listing_status == LISTING_STATUS))
        db.commit()
        return {"deleted": result.rowcount or 0}
    finally:
        db.close()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--limit", type=int, default=0, help="Import only the first N rows")
    parser.add_argument("--batch-size", type=int, default=BATCH_SIZE)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--undo", action="store_true", help="Delete the imported rows")
    args = parser.parse_args(argv)

    if args.undo:
        print(f"Deleted {undo()['deleted']:,} directory providers")
        return 0

    summary = run(limit=args.limit, dry_run=args.dry_run, batch_size=args.batch_size)
    print(
        f"scanned {summary['scanned']:,} · created {summary['created']:,} · "
        f"updated {summary['updated']:,} · unchanged {summary['skipped']:,}"
        + (" (dry run)" if args.dry_run else "")
    )
    print(
        f"providers table now: {summary['directory_providers']:,} directory listings + "
        f"{summary['curated_providers']:,} curated providers"
    )
    print("No price records were created: directory rows have no published price.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
