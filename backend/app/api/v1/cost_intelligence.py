"""Cost-intelligence routes.

Additive surface next to the existing ``/costs`` router. Nothing here replaces
``/costs/estimate`` or ``/costs/modelled``: those keep answering in their current shape. These
routes expose the reused ML engine's contract — range, verified range, model status, sample
count, freshness, confidence, provenance, explanation and limitations.

* ``GET /costs/intelligence?service_key=&city=&state=`` — one procedure, fully attributed.
* ``GET /costs/model-comparison`` — model zoo availability + governance gate + persisted report.
* ``GET /costs/engine-status`` — lightweight status block for dashboards/health.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.errors import NotFound
from app.services import cost_intelligence_service

router = APIRouter(prefix="/costs", tags=["cost-intelligence"])


@router.get("/intelligence")
def intelligence(
    service_key: str = Query(..., max_length=80),
    city: str | None = Query(default=None, max_length=120),
    state: str | None = Query(default=None, max_length=80),
    db: Session = Depends(get_db),
):
    """INR range + verified range + confidence + provenance for one procedure.

    When the governed dataset is below 300 records / 25 procedures the response says so and
    carries no fitted-model number — the published-price range is returned instead.
    """
    payload = cost_intelligence_service.build(
        db, service_key=service_key,
        city=(city or "").strip() or None,
        state=(state or "").strip() or None,
    )
    if payload.get("status") == "unsupported_service":
        raise NotFound("Unknown service")
    return payload


@router.get("/model-comparison")
def model_comparison(db: Session = Depends(get_db)):
    """Model zoo availability, the last persisted comparison table and the data gate."""
    return cost_intelligence_service.comparison(db)


@router.get("/engine-status")
def engine_status(db: Session = Depends(get_db)):
    return cost_intelligence_service.status(db)
