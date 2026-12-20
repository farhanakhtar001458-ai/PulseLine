from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.config import get_settings
from app.core.database import get_db
from app.core.deps import get_optional_user
from app.core.errors import NotFound
from app.ml.predict_cost import model_status, predict
from app.models import CostPrediction, User
from app.schemas.api import CostEstimateRequest

router = APIRouter(prefix="/predictions", tags=["predictions"])
settings = get_settings()


@router.post("/cost")
def predict_cost(payload: CostEstimateRequest, db: Session = Depends(get_db),
                 user: User | None = Depends(get_optional_user)):
    result = predict(db, payload.model_dump(exclude_none=True))
    record = CostPrediction(
        user_id=user.id if user else None,
        service_key=(result.get("service") or {}).get("key", "unknown"),
        request=payload.model_dump(exclude_none=True),
        response={k: v for k, v in result.items() if k != "providers"},
        engine=result.get("engine", "pricing_engine_statistical"),
        model_version=(result.get("model") or {}).get("version"),
    )
    db.add(record)
    db.commit()
    result["prediction_id"] = record.id
    return result


@router.get("/model/status")
def get_model_status(db: Session = Depends(get_db)):
    return model_status(db)


@router.get("/{prediction_id}")
def get_prediction(prediction_id: str, db: Session = Depends(get_db),
                   user: User | None = Depends(get_optional_user)):
    record = db.get(CostPrediction, prediction_id)
    if not record:
        raise NotFound("Prediction not found")
    if record.user_id and (not user or user.id != record.user_id):
        raise NotFound("Prediction not found")
    return {
        "id": record.id,
        "service_key": record.service_key,
        "request": record.request,
        "response": record.response,
        "engine": record.engine,
        "model_version": record.model_version,
        "created_at": record.created_at.isoformat() if record.created_at else None,
    }
