"""Train the cost engine on the database **plus** a reviewed document staging file.

Training-only. Nothing is written to `pricing_records`, no bundle is persisted over the deployed
artifact, and the run can never be served: it exists to answer "what would this document change?"
with measured numbers.

    python -m app.scripts.train_with_documents --staging ../data/processed/pricing_documents.json
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from app.core.database import SessionLocal, init_db
from app.ml.engine import trainer
from app.ml.engine.document_rows import rows_from_staging
from app.ml.features import build_dataset


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Train on DB rows + reviewed document rows")
    parser.add_argument("--staging", required=True, help="staging JSON from ingest_pricing_documents")
    parser.add_argument("--models", default="", help="comma separated subset of the model zoo")
    args = parser.parse_args(argv)

    staging_path = Path(args.staging)
    report = json.loads(staging_path.read_text())

    init_db()
    db = SessionLocal()
    try:
        base_rows, base_targets, base_meta = build_dataset(db)
        doc_rows, doc_targets, doc_meta = rows_from_staging(db, report)
        rows = base_rows + doc_rows
        targets = base_targets + doc_targets
        models = [m.strip() for m in args.models.split(",") if m.strip()] or None
        result = trainer.train(
            rows, targets,
            dataset_version=f"pulse-inr+docs-{trainer.date.today().isoformat()}-n{len(rows)}",
            models=models, persist=False,
        )
    finally:
        db.close()

    result["inputs"] = {
        "database_rows": len(base_rows),
        "document_rows": len(doc_rows),
        "database_meta": base_meta,
        "document_meta": doc_meta,
        "staging_file": str(staging_path),
    }
    result["served_for_estimates"] = False
    result["note"] = (
        "Training-only comparison run: the document rows are not in pricing_records, no bundle "
        "was written, and nothing from this run can serve an estimate."
    )
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
