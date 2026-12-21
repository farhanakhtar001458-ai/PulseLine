"""Cost-intelligence response contract.

Sits between the pricing engine and the estimator UI. It never invents a number:

* the **verified range** comes from attributable provider records, exactly like
  ``/costs/estimate``;
* the **model range** only exists when a fitted model bundle is *served* (dataset above the
  300-record / 25-procedure gate);
* the **baseline estimate** (median by procedure) is a statistic and is labelled as such;
* every payload states its sample count, unique procedures, freshness, provenance,
  confidence, limitations — and that a US benchmark is never served as INR.

No function here writes to the database.
"""
from __future__ import annotations

from datetime import date, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ml.engine import ENGINE_NAME, ENGINE_VERSION, UPSTREAM_REPOSITORY
from app.ml.engine import feature_spec, runtime, sparcs_benchmark, trainer
from app.ml.engine.feature_spec import typical_feature_row
from app.ml.engine.registry import availability
from app.models import PricingRecord, Provider, Service
from app.services import pricing_service

CURRENCY = "INR"
MODEL_LABEL = "model_estimate"

TRUST_TIERS = ("verified_official_web", "provider_published_indicative", "unverified_third_party")

BASE_LIMITATIONS = [
    "Model estimates describe published list prices for one procedure — not a hospital bill, "
    "and not a clinical or insurance decision.",
    "Protocols and variants (plain / contrast / screening) are never merged into one target.",
    "Only verified_official_web records may support a production evaluation; indicative and "
    "third-party listings are shown separately and never auto-promoted.",
]


def _parse_date(value: str | None) -> date | None:
    if not value:
        return None
    try:
        return datetime.strptime(str(value)[:10], "%Y-%m-%d").date()
    except (TypeError, ValueError):
        return None


def _range_from_prices(prices: list[float], source: str, method: str, *,
                       minimum_samples: int = 2, **extra) -> dict | None:
    """A range needs at least two independent prices; one price is a point, not a range."""
    values = [p for p in prices if p is not None]
    if len(values) < minimum_samples:
        return None
    ordered = sorted(values)
    median = ordered[len(ordered) // 2] if len(ordered) % 2 else \
        (ordered[len(ordered) // 2 - 1] + ordered[len(ordered) // 2]) / 2
    payload = {
        "minimum": round(ordered[0], 2),
        "expected": round(median, 2),
        "maximum": round(ordered[-1], 2),
        "currency": CURRENCY,
        "source": source,
        "method": method,
        "samples": len(ordered),
    }
    payload.update(extra)
    return payload


def _freshness(records: list[dict]) -> dict[str, Any]:
    dates = sorted(d for d in (_parse_date(r.get("last_verified_at")) for r in records) if d)
    if not dates:
        return {"records": len(records), "oldest_verified_at": None,
                "newest_verified_at": None, "days_since_newest": None}
    newest = dates[-1]
    return {
        "records": len(records),
        "oldest_verified_at": dates[0].isoformat(),
        "newest_verified_at": newest.isoformat(),
        "days_since_newest": (date.today() - newest).days,
    }


def _tier_counts(records: list[dict]) -> dict[str, int]:
    counts = {tier: 0 for tier in TRUST_TIERS}
    for record in records:
        status = record.get("verification_status")
        if status in counts:
            counts[status] += 1
    return counts


def _distinct_priced_services(db: Session) -> int:
    from sqlalchemy import func

    return int(db.scalar(select(func.count(func.distinct(PricingRecord.service_id)))) or 0)


def _confidence(observed: dict | None, records_count: int, verified_count: int) -> dict[str, Any]:
    if observed and observed.get("status") == "ok":
        return {
            "level": observed.get("confidence_level", "medium"),
            "label": observed.get("confidence", "Medium"),
            "score": observed.get("confidence_score"),
            "basis": list(observed.get("confidence_basis") or [])
            + [f"{verified_count} verified_official_web record(s) of {records_count}"],
        }
    return {
        "level": "insufficient",
        "label": "Insufficient verification",
        "score": None,
        "basis": [
            f"only {records_count} attributable record(s) for this procedure",
            "at least 3 provider records are required before a range is published",
        ],
    }


def _provenance(service_key: str, db: Session) -> dict[str, Any]:
    sources = pricing_service.sources_for(db, service_key) or []
    trimmed = [
        {
            "url": item.get("url") or item.get("source_url"),
            "publisher": item.get("publisher") or item.get("title"),
            "source_type": item.get("source_type"),
            "verification_status": item.get("verification_status"),
            "retrieved_at": item.get("retrieved_at") or item.get("last_verified_at"),
        }
        for item in sources[:12]
    ]
    return {
        "sources": trimmed,
        "notes": [
            "Every published price is traceable to one of these URLs.",
            "Model inputs are derived only from these records and their provider/service metadata.",
        ],
    }


def build(db: Session, *, service_key: str, city: str | None = None,
          state: str | None = None) -> dict:
    """Assemble the full intelligence payload for one procedure (+ optional city/state)."""
    service = db.scalar(select(Service).where(Service.key == service_key))
    if not service:
        return {
            "status": "unsupported_service",
            "currency": CURRENCY,
            "service": None,
            "service_key": service_key,
            "message": "Unknown service key; PulseLine never guesses a procedure.",
            "served_for_estimates": False,
            "engine": {"name": ENGINE_NAME, "version": ENGINE_VERSION},
        }

    bundle = runtime.load_bundle()
    status_block = runtime.bundle_status(bundle)
    report = trainer.load_report() or {}
    dataset_samples = status_block.get("samples") or report.get("samples")
    dataset_services = (status_block.get("unique_services")
                        or report.get("unique_services")
                        or _distinct_priced_services(db))
    records = pricing_service.load_records(db, service.id)
    providers = pricing_service.load_providers(db, {r["provider_id"] for r in records})

    # Everything below is city-scoped: a Nagpur tariff must never widen or lower a Bhopal range.
    requested_city = (city or "Bhopal").strip()
    city_key = pricing_service.normalize_text(requested_city)
    providers = {pid: p for pid, p in providers.items()
                 if pricing_service.normalize_text(p.get("city") or "") == city_key}
    records = [r for r in records if r["provider_id"] in providers]

    today = date.today()
    prices = pricing_service.build_provider_prices(records, providers, today, 180)
    verified_prices = [p.price for p in prices if p.verification_status == "verified_official_web"]
    all_prices = [p.price for p in prices]

    observed = pricing_service.estimate(
        db,
        {"service_key": service_key, "city": city or "Bhopal"},
        min_providers=3,
        freshness_days=180,
    )
    verified_range = _range_from_prices(
        verified_prices,
        source="verified_prices",
        method="min_median_max_of_verified_official_web",
        price_nature="published_price",
        minimum_samples=2,
    )
    observed_range = (observed or {}).get("estimate")
    observed_range_block = None
    if observed_range and all_prices and len(all_prices) >= 2:
        observed_range_block = {
            "minimum": observed_range["minimum"],
            "expected": observed_range["expected"],
            "maximum": observed_range["maximum"],
            "currency": CURRENCY,
            "source": "provider_prices_all_tiers",
            "method": observed_range["method"],
            "samples": len(all_prices),
            "note": ("No verified_official_web record (or only one) exists for this procedure, so this "
                     "range covers indicative and third-party listings and is labelled as such."),
        }

    tier_counts = _tier_counts(records)
    freshness = _freshness(records)
    serving = bool(bundle and bundle.get("served_for_estimates"))
    model_range = None
    explanation = None
    model_block: dict[str, Any] = {
        "name": ENGINE_NAME,
        "version": ENGINE_VERSION,
        "status": status_block.get("status", "not_trained"),
        "served_for_estimates": serving,
        "model_name": status_block.get("model_name") if serving else None,
        "candidate_model": status_block.get("model_name"),
        "model_version": f"{status_block.get('dataset_version')}@{status_block.get('trained_at')}"
        if status_block.get("dataset_version") else None,
        "sample_count": status_block.get("samples"),
        "unique_services": dataset_services,
        "feature_version": status_block.get("feature_version"),
        "metrics": status_block.get("metrics") or {},
    }

    if serving:
        row = typical_feature_row(service, providers, records)
        try:
            prediction = runtime.estimate_row(bundle, row)
            model_range = {
                "minimum": prediction["lower"],
                "expected": prediction["value"],
                "maximum": prediction["upper"],
                "currency": CURRENCY,
                "source": "fitted_model",
                "method": f"{prediction['model_name']}_quantile_interval",
                "interval_source": prediction["interval_source"],
                "samples": bundle.get("samples"),
            }
            explanation = prediction.get("explanation")
        except runtime.ModelNotServed:
            serving = False
    else:
        baseline = runtime.baseline_estimate(bundle, service.key) if bundle else None
        if baseline:
            model_block["baseline"] = {
                "value": baseline["value"],
                "source": baseline["source"],
                "basis": baseline["basis"],
                "note": "Transparent statistic, not a fitted model.",
            }

    # The published range: model when served, otherwise the verified range, never a mix.
    if serving and model_range:
        published_range = {**model_range, "label": MODEL_LABEL}
    elif verified_range:
        published_range = {**verified_range, "label": "published_price_range"}
    elif observed_range_block:
        published_range = {**observed_range_block, "label": "published_price_range"}
    else:
        published_range = None

    estimated_vs_observed = None
    reference = verified_range or observed_range_block
    if model_range and reference and reference["expected"]:
        delta = (model_range["expected"] - reference["expected"]) / reference["expected"] * 100
        estimated_vs_observed = {
            "delta_percent": round(delta, 2),
            "within_observed_band": reference["minimum"] <= model_range["expected"]
            <= reference["maximum"],
            "model_expected": model_range["expected"],
            "observed_expected": reference["expected"],
            "observed_samples": reference["samples"],
            "observed_source": reference["source"],
        }

    if not records:
        status = "no_data"
        message = ("No attributable price record exists for this procedure. PulseLine does not "
                   "invent a price; use the CGHS/PM-JAY modelled estimate instead.")
    elif not published_range:
        status = "insufficient_data"
        message = "Not enough attributable records to publish an INR range for this procedure."
    else:
        status = "ok"
        message = None

    limitations = list(status_block.get("limitations") or [])
    limitations.extend(BASE_LIMITATIONS)
    if not serving:
        limitations.insert(0, (
            "No fitted model is served: the attributable dataset is below 300 records / 25 "
            "procedures. The range above comes from published records, not from a model."
        ))

    return {
        "status": status,
        "message": message,
        "service": pricing_service.service_to_dict(service),
        "service_key": service.key,
        "city": requested_city,
        "state": state,
        "currency": CURRENCY,
        "label": published_range["label"] if published_range else None,
        "range_inr": published_range,
        "model_range": model_range,
        "verified_range": verified_range,
        "observed_range": observed_range_block,
        "model": model_block,
        "sample_count": dataset_samples,
        "service_record_count": len(records),
        "unique_services": dataset_services,
        "data_freshness": freshness,
        "confidence": _confidence(observed if observed.get("status") == "ok" else None,
                                  len(records), tier_counts["verified_official_web"]),
        "provenance": _provenance(service.key, db),
        "trust_tiers": tier_counts,
        "estimated_vs_observed": estimated_vs_observed,
        "explanation": explanation,
        "comparison": {
            "providers_compared": len(prices),
            "cheapest": min(all_prices) if all_prices else None,
            "costliest": max(all_prices) if all_prices else None,
            "spread_ratio": round(max(all_prices) / min(all_prices), 3)
            if all_prices and min(all_prices) > 0 else None,
        },
        "limitations": limitations,
        "engine": {"name": ENGINE_NAME, "version": ENGINE_VERSION,
                   "upstream": UPSTREAM_REPOSITORY, "upstream_license": "MIT"},
        "feature_schema": feature_spec.describe(),
        "research_benchmark": sparcs_benchmark.availability_note(),
        "served_for_estimates": serving,
    }


def comparison(db: Session) -> dict:
    """Model zoo availability, persisted comparison table and current data gate."""
    from app.ml.features import build_dataset

    rows, _targets, meta = build_dataset(db)
    unique_services = meta.get("unique_services", 0)
    report = trainer.load_report()
    meets = len(rows) >= trainer.MIN_SAMPLES and unique_services >= trainer.MIN_SERVICES
    return {
        "engine": {"name": ENGINE_NAME, "version": ENGINE_VERSION,
                   "upstream": UPSTREAM_REPOSITORY, "upstream_license": "MIT"},
        "models": availability(),
        "gate": {
            "min_samples": trainer.MIN_SAMPLES,
            "min_services": trainer.MIN_SERVICES,
            "samples": len(rows),
            "unique_services": unique_services,
            "meets_threshold": meets,
            "served_for_estimates": bool(report and report.get("served_for_estimates")),
        },
        "report": report,
        "message": ("No fitted model is served while the dataset is below the governance gate; "
                    "the median-by-procedure baseline and the published-price range remain the "
                    "only answers." if not meets else None),
        "research_benchmark": sparcs_benchmark.availability_note(),
    }


def status(db: Session) -> dict:
    bundle = runtime.load_bundle()
    block = runtime.bundle_status(bundle)
    block["gate"] = {"min_samples": trainer.MIN_SAMPLES, "min_services": trainer.MIN_SERVICES}
    block["currency"] = CURRENCY
    return block
