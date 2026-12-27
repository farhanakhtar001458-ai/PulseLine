from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.config import get_settings
from app.core.database import get_db
from app.models import ModelVersion, PricingRecord, Provider, Service
from app.services import (gemini_service, maps_service, notification_service, ocr_service,
                          sarvam_service, unified_rag_service, vector_store)
from app.services.embeddings import status as embedding_status

router = APIRouter(tags=["health"])
settings = get_settings()


@router.get("/health", include_in_schema=False)
def liveness():
    return {"status": "ok", "service": "pulseline-api", "time": datetime.now(timezone.utc).isoformat()}


@router.get("/api/v1/health")
def readiness(db: Session = Depends(get_db)):
    checks: dict[str, dict] = {}

    try:
        db.execute(text("SELECT 1"))
        checks["database"] = {"status": "ok", "detail": "connection established"}
    except Exception as exc:  # pragma: no cover
        checks["database"] = {"status": "error", "detail": type(exc).__name__}

    records = db.scalar(select(func.count()).select_from(PricingRecord)) or 0
    providers = db.scalar(select(func.count()).select_from(Provider)) or 0
    services = db.scalar(select(func.count()).select_from(Service)) or 0
    checks["pricing_dataset"] = {
        "status": "ok" if records else "empty",
        "detail": f"{records} price records, {providers} providers, {services} services",
    }

    latest_model = db.scalar(select(ModelVersion).order_by(ModelVersion.trained_at.desc()))
    checks["cost_model"] = {
        "status": "ok" if latest_model else "not_trained",
        "detail": (f"{latest_model.algorithm} · status={latest_model.status} · samples={latest_model.sample_count}"
                   if latest_model else "No training run recorded"),
    }

    ocr = ocr_service.ocr_status()
    checks["ocr"] = {
        "status": "ok" if ocr["engine"] else "not_configured",
        "engine": ocr["engine"],
        "detail": (f"{ocr['engine']} (PaddleOCR PP-OCR v4 via ONNX Runtime) · "
                   f"pdf_render={ocr['pdf_render']} · tesseract={ocr['tesseract_binary']}"
                   if ocr["engine"] else "No local OCR engine installed"),
    }
    embeddings = embedding_status()
    checks["embeddings"] = {
        "status": "ok" if embeddings["configured"] else "fallback",
        "provider": embeddings["provider"],
        "dimensions": embeddings["dimensions"],
        "detail": (f"{embeddings['dimensions']} dims · "
                   + ("Gemini multilingual embeddings" if embeddings["configured"]
                      else "offline multilingual hashing (not a neural model)")),
    }
    vectors = vector_store.stats(db)
    checks["vector_store"] = {
        "status": "ok" if vectors["backend"] == "pgvector" else "fallback",
        "backend": vectors["backend"],
        "detail": f"{vectors['embedded']}/{vectors['documents']} documents embedded · {vectors['dimensions']} dims",
    }
    unified = unified_rag_service.health(db)
    checks["unified_rag"] = {
        "status": unified["status"],
        "detail": unified.get("detail"),
        "documents": unified.get("documents", 0),
        "embedded": unified.get("embedded", 0),
        "missing_embeddings": unified.get("missing_embeddings", 0),
        "record_types": unified.get("record_types", {}),
        "last_run": unified.get("last_run"),
    }
    checks["gemini"] = gemini_service.health()
    checks["sarvam"] = sarvam_service.health()
    checks["maps"] = maps_service.health()
    checks["fcm"] = notification_service.push_status()

    storage_ok = settings.storage_dir.exists() and settings.storage_dir.is_dir()
    storage_backend = (
        "s3"
        if settings.storage_bucket
        else ("sqlite_blob" if settings.is_sqlite else "postgres_bytea")
    )
    checks["storage"] = {
        "status": "ok" if storage_ok else "error",
        "backend": storage_backend,
        "detail": (
            "S3-compatible bucket configured; verify credentials in deployment"
            if settings.storage_bucket
            else (
                "uploaded report bytes live in report_files table; "
                "legacy local files are migrated on first read"
            )
        ),
    }

    degraded = [name for name, check in checks.items()
                if check.get("status") in {"error", "empty", "not_trained", "partial"}]
    optional = [name for name, check in checks.items() if check.get("status") == "not_configured"]
    overall = "ok" if not degraded else ("degraded" if "database" not in degraded else "error")
    return {
        "status": overall,
        "environment": settings.environment,
        "checks": checks,
        "optional_not_configured": optional,
        "degraded": degraded,
        "note": ("'not_configured' means an optional external provider has no API key in this "
                 "environment; the product degrades explicitly rather than faking results."),
        "time": datetime.now(timezone.utc).isoformat(),
    }
