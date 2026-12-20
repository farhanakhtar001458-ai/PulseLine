"""Cost model training pipeline.

Honest status policy:
* ``insufficient_data`` — fewer than MIN_SAMPLES attributable records. The pipeline still
  runs end-to-end (so it can be verified), but the artifact is a transparent statistical
  baseline (per-service median) and the model is NOT used for predictions.
* ``trained`` — enough data; GradientBoostingRegressor (sklearn) is fitted and evaluated,
  with XGBoost/CatBoost used automatically if installed.

Run: python -m app.ml.train_cost_model
"""
from __future__ import annotations

import json
import statistics
from datetime import datetime
from pathlib import Path

import joblib

from app.core.database import SessionLocal, init_db
from app.ml.features import CATEGORICAL, NUMERIC, build_dataset
from app.models import ModelVersion

ARTIFACT_DIR = Path(__file__).resolve().parent / "artifacts"
MIN_SAMPLES = 300
MIN_SERVICES = 25
# ColumnTransformer treats strings as column names and therefore needs a DataFrame.
# We pass plain lists of values, so select columns by position instead.
CAT_IDX = list(range(len(CATEGORICAL)))
NUM_IDX = list(range(len(CATEGORICAL), len(CATEGORICAL) + len(NUMERIC)))


def _baseline(train: list[tuple[str, float]]) -> dict:
    by_service: dict[str, list[float]] = {}
    for service_key, price in train:
        by_service.setdefault(service_key, []).append(price)
    return {key: statistics.median(values) for key, values in by_service.items()}


def _evaluate_baseline(baseline: dict, test_rows: list[dict], test_targets: list[float],
                        all_values: list[float]) -> dict:
    import numpy as np

    predictions, fallback_global = [], statistics.median(all_values) if all_values else 0.0
    for row in test_rows:
        predictions.append(baseline.get(row["service_key"], fallback_global))
    pred = np.array(predictions)
    actual = np.array(test_targets)
    mae = float(np.mean(np.abs(pred - actual))) if len(actual) else None
    rmse = float(np.sqrt(np.mean((pred - actual) ** 2))) if len(actual) else None
    ss_res = float(np.sum((actual - pred) ** 2))
    ss_tot = float(np.sum((actual - np.mean(actual)) ** 2)) if len(actual) else 0.0
    r2 = float(1 - ss_res / ss_tot) if ss_tot else None
    return {"mae": round(mae, 2) if mae is not None else None,
            "rmse": round(rmse, 2) if rmse is not None else None,
            "r2": round(r2, 4) if r2 is not None else None,
            "n_test": len(test_targets)}


def train() -> dict:
    import numpy as np
    from sklearn.compose import ColumnTransformer
    from sklearn.ensemble import GradientBoostingRegressor
    from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score
    from sklearn.model_selection import train_test_split
    from sklearn.pipeline import Pipeline
    from sklearn.preprocessing import OneHotEncoder

    ARTIFACT_DIR.mkdir(parents=True, exist_ok=True)
    init_db()
    db = SessionLocal()
    try:
        rows, targets, meta = build_dataset(db)
        dataset_version = f"bhopal-{datetime.now().strftime('%Y-%m-%d')}-n{len(rows)}"
        status = "trained" if (len(rows) >= MIN_SAMPLES and meta["unique_services"] >= MIN_SERVICES) else "insufficient_data"

        if len(rows) < 8:
            artifact = {"baseline": {}, "status": "insufficient_data"}
            metrics = {}
        else:
            indices = list(range(len(rows)))
            train_idx, test_idx = train_test_split(indices, test_size=0.25, random_state=42)
            train_rows = [rows[i] for i in train_idx]
            test_rows = [rows[i] for i in test_idx]
            train_targets = [targets[i] for i in train_idx]
            test_targets = [targets[i] for i in test_idx]

            baseline = _baseline([(r["service_key"], t) for r, t in zip(train_rows, train_targets)])
            metrics = {"baseline_median": _evaluate_baseline(baseline, test_rows, test_targets, targets)}
            artifact = {"baseline": baseline, "status": status, "meta": meta,
                        "dataset_version": dataset_version}

            if status == "trained":
                try:
                    from xgboost import XGBRegressor  # type: ignore

                    regressor = XGBRegressor(n_estimators=300, max_depth=4, learning_rate=0.08,
                                             subsample=0.9, colsample_bytree=0.9, random_state=42)
                    algorithm = "xgboost"
                except Exception:
                    regressor = GradientBoostingRegressor(random_state=42, n_estimators=250,
                                                         max_depth=3, learning_rate=0.06)
                    algorithm = "sklearn_gradient_boosting"

                pre = ColumnTransformer([
                    ("cat", OneHotEncoder(handle_unknown="ignore"), CAT_IDX),
                    ("num", "passthrough", NUM_IDX),
                ])
                pipeline = Pipeline([("pre", pre), ("model", regressor)])
                pipeline.fit([[_row_value(r, c) for c in CATEGORICAL + NUMERIC] for r in train_rows],
                             train_targets)
                preds = pipeline.predict([[_row_value(r, c) for c in CATEGORICAL + NUMERIC] for r in test_rows])
                metrics["model"] = {
                    "mae": round(float(mean_absolute_error(test_targets, preds)), 2),
                    "rmse": round(float(np.sqrt(mean_squared_error(test_targets, preds))), 2),
                    "r2": round(float(r2_score(test_targets, preds)), 4),
                    "n_test": len(test_targets),
                }
                joblib.dump(pipeline, ARTIFACT_DIR / "cost_model.joblib")
                artifact.update({"algorithm": algorithm, "feature_columns": CATEGORICAL + NUMERIC})
            else:
                artifact["status"] = "insufficient_data"
                # XGBoost is fitted anyway, purely to prove the pipeline works end to end and to
                # record honest benchmark metrics. It is explicitly NOT used for patient estimates
                # while the dataset is below the threshold.
                try:
                    from xgboost import XGBRegressor

                    pre = ColumnTransformer([
                        ("cat", OneHotEncoder(handle_unknown="ignore"), CAT_IDX),
                        ("num", "passthrough", NUM_IDX),
                    ])
                    benchmark = Pipeline([("pre", pre), ("model", XGBRegressor(
                        n_estimators=200, max_depth=3, learning_rate=0.08,
                        subsample=0.9, colsample_bytree=0.9, random_state=42,
                    ))])
                    benchmark.fit(
                        [[_row_value(r, c) for c in CATEGORICAL + NUMERIC] for r in train_rows],
                        train_targets,
                    )
                    preds = benchmark.predict(
                        [[_row_value(r, c) for c in CATEGORICAL + NUMERIC] for r in test_rows]
                    )
                    benchmark_metrics = {
                        "mae": round(float(mean_absolute_error(test_targets, preds)), 2),
                        "rmse": round(float(np.sqrt(mean_squared_error(test_targets, preds))), 2),
                        "r2": round(float(r2_score(test_targets, preds)), 4),
                        "n_test": len(test_targets),
                    }
                    joblib.dump(benchmark, ARTIFACT_DIR / "cost_model_benchmark.joblib")
                    artifact["benchmark"] = {
                        "algorithm": "xgboost",
                        "used_for_predictions": False,
                        "metrics": benchmark_metrics,
                        "note": ("Benchmark only: the pipeline is exercised with XGBoost, but the model is "
                                 "not served while attributable records are below the 300-row threshold."),
                    }
                    metrics["xgboost_benchmark"] = benchmark_metrics
                except Exception as exc:  # pragma: no cover - optional dependency
                    artifact["benchmark"] = {"status": "not_available",
                                             "detail": f"{type(exc).__name__}"}
        joblib.dump(artifact, ARTIFACT_DIR / "cost_baseline.joblib")

        record = ModelVersion(
            name="cost_predictor",
            version=datetime.now().strftime("%Y%m%d.%H%M"),
            algorithm=artifact.get("algorithm", "median_by_service_baseline"),
            status=status,
            dataset_version=dataset_version,
            sample_count=len(rows),
            metrics=metrics,
            artifact_path=str(ARTIFACT_DIR / "cost_baseline.joblib"),
            notes=("Too few attributable records to fit a market model; the pricing engine uses the "
                   "transparent median baseline and reports 'insufficient verification' per service."
                   if status == "insufficient_data" else
                   "Model trained on attributable provider price records. Not a clinical cost model."),
        )
        db.add(record)
        db.commit()
        result = {"status": status, "samples": len(rows), "metrics": metrics,
                  "dataset_version": dataset_version, "model_version": record.version,
                  "min_samples_required": MIN_SAMPLES}
        (ARTIFACT_DIR / "training_report.json").write_text(json.dumps(result, indent=2))
        return result
    finally:
        db.close()


def _row_value(row: dict, column: str):
    value = row.get(column)
    return value if value is not None else "unknown"


if __name__ == "__main__":
    print(json.dumps(train(), indent=2))
