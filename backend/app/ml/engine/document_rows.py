"""Turn reviewed document rows into *training-only* feature rows.

This never touches ``pricing_records``. A staged row is a claim from a document that a human has
reviewed; using it to *train* is different from publishing it. The rules here:

* only rows with ``decision == "staged"`` and a catalogue ``service_key`` are used;
* the trust tier carried by the row is preserved, so the model can see that it came from an
  unverified compilation rather than an official page;
* the row never appears in an API estimate, because nothing is written to the database;
* the bundle produced from such a run is marked ``served_for_estimates = False`` by the caller.

Why bother at all: it answers "what would change if this document were promoted?" with a measured
number instead of an opinion.
"""
from __future__ import annotations

from datetime import date, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Provider, Service
from app.services import pricing_service


def rows_from_staging(db: Session, report: dict) -> tuple[list[dict], list[float], dict]:
    """Feature rows for staged document lines, using the same schema as the model."""
    staged = [row for row in report.get("rows", [])
              if row.get("decision") == "staged" and row.get("service_key")]
    services = {s.key: s for s in db.scalars(select(Service)).all()}
    providers = {p.name: p for p in db.scalars(select(Provider)).all()}

    rows: list[dict] = []
    targets: list[float] = []
    skipped: list[dict] = []

    for row in staged:
        service = services.get(row["service_key"])
        amount = row.get("amount_inr")
        if service is None:
            skipped.append({"label": row.get("label"), "reason": "service missing from catalogue"})
            continue
        if not amount or amount <= 0:
            skipped.append({"label": row.get("label"), "reason": "no positive amount"})
            continue
        provider = providers.get(row.get("provider_name") or "")
        verified_at = (row.get("verified_at") or date.today().isoformat())[:10]
        try:
            days = (date.today() - datetime.strptime(verified_at, "%Y-%m-%d").date()).days
        except ValueError:
            days = 0

        rows.append({
            "service_key": service.key,
            "service_category": service.category,
            "body_part": service.body_part,
            "protocol": service.protocol,
            "contrast": int(bool(service.contrast)),
            "provider_type": (provider.provider_type if provider else "hospital"),
            "provider_category": (provider.category if provider else "government_tertiary"),
            "source_type": row.get("source_type") or "third_party_compilation",
            "verification_status": row.get("verification_status") or "unverified_third_party",
            "is_official": 0,
            "days_since_verified": days,
            "price_discount_ratio": 1.0,
        })
        targets.append(float(amount))

    meta = {
        "staged_rows": len(staged),
        "used_rows": len(rows),
        "skipped": skipped,
        "verification_statuses": sorted({row["verification_status"] for row in rows}),
        "note": "Training-only overlay: these rows are not in pricing_records and never served.",
    }
    return rows, targets, meta


def quoting_provider(db: Session, report: dict) -> dict | None:
    """The provider the staged rows are attributed to, if it already exists in the directory."""
    names = {row.get("provider_name") for row in report.get("rows", [])
             if row.get("decision") == "staged" and row.get("provider_name")}
    for name in names:
        provider = db.scalar(select(Provider).where(Provider.name == name))
        if provider:
            return pricing_service.provider_to_dict(provider)
    return None
