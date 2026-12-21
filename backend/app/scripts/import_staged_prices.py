"""Promote reviewed staged document rows into ``pricing_records``.

Only rows the intake marked ``staged`` are considered. Rules enforced here:

* the row is inserted, never updated — an existing ``(provider, service, source)`` row is skipped,
  so a re-run cannot overwrite a price somebody else verified;
* the tier travels with the row: a document-derived row may never be written as
  ``verified_official_web`` (the script refuses and reports it);
* a source row is created with ``source_type = "third_party_compilation"`` and the URL the
  document itself cites, so provenance stays inspectable;
* ``--apply`` is required to write; the default is a dry run that prints the plan.

    python -m app.scripts.import_staged_prices --staging ../data/processed/pricing_documents_2026-12-21.json
    python -m app.scripts.import_staged_prices --staging … --apply
"""
from __future__ import annotations

import argparse
import json
from datetime import date
from pathlib import Path

from sqlalchemy import select

from app.core.database import SessionLocal, init_db
from app.models import PricingRecord, PricingSource, Provider, Service

SOURCE_ID = "gmcnagpur-patient-charges-2026-12"
DEFAULT_PROVIDER = {
    "slug": "gmc-nagpur",
    "name": "Government Medical College & Hospital, Nagpur",
    "provider_type": "hospital",
    "category": "government_tertiary",
    "city": "Nagpur",
    "state": "Maharashtra",
    "website": "https://gmcnagpur.org/",
}
ALLOWED_TIERS = {"unverified_third_party", "provider_published_indicative"}


def _staged(report: dict) -> list[dict]:
    return [row for row in report.get("rows", []) if row.get("decision") == "staged"]


def plan(report: dict, db) -> dict:
    staged = _staged(report)
    services = {s.key: s for s in db.scalars(select(Service)).all()}
    providers = {p.slug: p for p in db.scalars(select(Provider)).all()}

    items = []
    for row in staged:
        tier = row.get("verification_status")
        item = {
            "label": row.get("label"),
            "service_key": row.get("service_key"),
            "provider_slug": DEFAULT_PROVIDER["slug"],
            "amount_inr": row.get("amount_inr"),
            "unit": row.get("unit"),
            "verification_status": tier,
            "source_url": row.get("source_url"),
        }
        if tier not in ALLOWED_TIERS:
            item["action"] = "refused"
            item["reason"] = "document rows can never claim a verified tier"
        elif row.get("service_key") not in services:
            item["action"] = "refused"
            item["reason"] = "service is not in the catalogue (run the seed first)"
        elif not item["amount_inr"] or item["amount_inr"] <= 0:
            item["action"] = "refused"
            item["reason"] = "no positive amount"
        else:
            item["action"] = "insert"
        items.append(item)

    existing = 0
    provider = providers.get(DEFAULT_PROVIDER["slug"])
    if provider:
        for item in items:
            if item["action"] != "insert":
                continue
            already = db.scalar(select(PricingRecord).where(
                PricingRecord.provider_id == provider.id,
                PricingRecord.service_id == services[item["service_key"]].id,
                PricingRecord.source_id == SOURCE_ID,
            ))
            if already:
                item["action"] = "skip_existing"
                existing += 1

    return {
        "provider": DEFAULT_PROVIDER["slug"],
        "provider_exists": bool(provider),
        "items": items,
        "to_insert": sum(1 for item in items if item["action"] == "insert"),
        "skipped_existing": existing,
        "refused": sum(1 for item in items if item["action"] == "refused"),
    }


def apply_plan(plan_result: dict, report: dict, db) -> dict:
    provider = db.scalar(select(Provider).where(Provider.slug == DEFAULT_PROVIDER["slug"]))
    created_provider = False
    if provider is None:
        provider = Provider(
            **DEFAULT_PROVIDER,
            listing_status="active",
            geo_precision="city_centroid",
            source_url="https://gmcnagpur.org/page/hospital/patient-charges",
            retrieved_at=date.today().isoformat(),
            notes="Added from a compiled Maharashtra tariff guide; PulseLine has not surveyed it.",
        )
        db.add(provider)
        db.flush()
        created_provider = True

    source = db.get(PricingSource, SOURCE_ID)
    if source is None:
        source = PricingSource(
            id=SOURCE_ID,
            publisher="Government Medical College & Hospital, Nagpur (via compiled guide)",
            title="GMC Nagpur patient charges as quoted by the Maharashtra treatment price guide",
            url="https://gmcnagpur.org/page/hospital/patient-charges",
            source_type="third_party_compilation",
            retrieved_at=date.today().isoformat(),
            notes=("Quoted from a 21 Dec 2026 compiled guide that cites the hospital's own patient "
                   "charge page. PulseLine has not re-fetched that page; tier stays unverified."),
        )
        db.add(source)
        db.flush()

    services = {s.key: s for s in db.scalars(select(Service)).all()}
    rows_by_label = {row.get("label"): row for row in _staged(report)}
    inserted = 0
    for item in plan_result["items"]:
        if item["action"] != "insert":
            continue
        row = rows_by_label.get(item["label"], {})
        service = services[item["service_key"]]
        unit_note = f"unit: {item['unit']}." if item.get("unit") else ""
        db.add(PricingRecord(
            provider_id=provider.id,
            service_id=service.id,
            service_name_raw=str(item["label"])[:200],
            service_category=service.category,
            standard_price=float(item["amount_inr"]),
            currency="INR",
            price_nature="published_price_list",
            source_id=SOURCE_ID,
            source_url=item.get("source_url") or "",
            source_type="third_party_compilation",
            verification_status=item["verification_status"],
            confidence="low",
            collected_at=date.today().isoformat(),
            last_verified_at=date.today().isoformat(),
            match_method="document_intake",
            notes=(" ".join(filter(None, [
                f"Intake label: {item['label']}.",
                unit_note,
                row.get("evidence") and f"Guide line: {row['evidence'][:180]}",
                "Tier unverified_third_party: quoted second-hand, not re-fetched by PulseLine.",
            ])))[:1000],
        ))
        inserted += 1
    return {"inserted": inserted, "created_provider": created_provider}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Promote staged document rows into pricing_records")
    parser.add_argument("--staging", required=True)
    parser.add_argument("--apply", action="store_true", help="write; without it, dry run")
    args = parser.parse_args(argv)

    report = json.loads(Path(args.staging).read_text())
    init_db()
    db = SessionLocal()
    try:
        result = plan(report, db)
        if args.apply:
            result["applied"] = apply_plan(result, report, db)
            db.commit()
        else:
            result["applied"] = None
            result["note"] = "dry run — re-run with --apply to write"
        result["staged_file"] = args.staging
        print(json.dumps(result, indent=2, ensure_ascii=False))
    finally:
        db.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
