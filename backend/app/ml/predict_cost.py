"""Prediction entry point.

The *published* estimate always comes from the deterministic pricing engine, which can be
audited down to individual source URLs. A fitted ML model is used only if a
``trained`` model version exists (i.e. enough validated records), and even then it is
returned as a secondary signal. When the model status is ``insufficient_data`` the caller
is told that explicitly instead of receiving model output.
"""
from __future__ import annotations

from datetime import date
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import ModelVersion
from app.services.pricing_service import estimate

ARTIFACT_DIR = Path(__file__).resolve().parent / "artifacts"


def model_status(db: Session) -> dict:
    latest = db.scalar(select(ModelVersion).order_by(ModelVersion.trained_at.desc()))
    if not latest:
        return {"status": "not_trained", "note": "No training run has been recorded yet."}
    return {
        "name": latest.name,
        "version": latest.version,
        "algorithm": latest.algorithm,
        "status": latest.status,
        "dataset_version": latest.dataset_version,
        "sample_count": latest.sample_count,
        "metrics": latest.metrics,
        "trained_at": latest.trained_at.isoformat() if latest.trained_at else None,
        "note": ("The ML model is not used for estimates until it is trained on enough validated "
                 "records; the statistical pricing engine is used instead."
                 if latest.status != "trained" else
                 "Model trained on validated records; shown as a secondary signal only."),
    }


def predict(db: Session, request: dict, *, today: date | None = None) -> dict:
    base = estimate(db, request, today=today)
    status = model_status(db)
    base["model"] = status
    base["engine"] = "pricing_engine_statistical"
    if status.get("status") == "trained" and base.get("estimate"):
        try:  # pragma: no cover - requires a trained artifact
            import joblib

            bundle = joblib.load(ARTIFACT_DIR / "cost_model.joblib")
            service = base["service"]
            feature_row = {
                "service_category": service["category"],
                "body_part": service["body_part"],
                "protocol": service["protocol"],
                "provider_type": "diagnostic_centre",
                "provider_category": "private",
                "source_type": "official_website",
                "verification_status": "verified_official_web",
                "contrast": int(bool(service["contrast"])),
                "is_official": 1,
                "days_since_verified": 0,
                "price_discount_ratio": 0.6,
            }
            columns = ["service_category", "body_part", "protocol", "provider_type",
                       "provider_category", "source_type", "verification_status",
                       "contrast", "is_official", "days_since_verified", "price_discount_ratio"]
            prediction = float(bundle.predict([[feature_row[c] for c in columns]])[0])
            base["ml_prediction"] = {
                "value": round(prediction, 2),
                "model_version": status["version"],
                "note": "Secondary model output; the published range comes from attributable records.",
            }
        except Exception:
            base["ml_prediction"] = None
    return base
