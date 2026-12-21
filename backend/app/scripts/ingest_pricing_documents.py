"""Triage pricing PDFs into a reviewable staging file. Never writes to the database.

Usage
-----
    python -m app.scripts.ingest_pricing_documents \
        --pdf ../../data/uploads/guide.pdf [--pdf ...] \
        --out ../data/processed/pricing_documents.json [--dry-run]

The script prints the JSON report: per-document findings, every candidate row, the trust tier it
would carry, and the reason each rejected row was rejected. ``--dry-run`` skips writing the file.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from app.services.pricing_document_service import build_report, write_staging

DEFAULT_OUT = Path(__file__).resolve().parents[3] / "data" / "processed" / "pricing_documents.json"


def read_pdf_text(path: Path) -> str:
    import pymupdf  # imported lazily so the API image does not need it at import time

    with pymupdf.open(path) as document:
        return "\n".join(page.get_text() for page in document)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Triage pricing PDFs into staging (no DB writes)")
    parser.add_argument("--pdf", action="append", default=[], help="path to a pricing PDF")
    parser.add_argument("--out", default=str(DEFAULT_OUT), help="staging JSON path")
    parser.add_argument("--dry-run", action="store_true", help="report only, write nothing")
    args = parser.parse_args(argv)

    if not args.pdf:
        parser.error("at least one --pdf is required")

    documents: list[tuple[str, str]] = []
    for raw in args.pdf:
        path = Path(raw)
        if not path.exists():
            print(json.dumps({"error": f"missing file: {path}"}), file=sys.stderr)
            return 2
        documents.append((path.name, read_pdf_text(path)))

    report = build_report(documents)
    if not args.dry_run:
        write_staging(report, args.out)
        report["staging_path"] = str(args.out)
    print(json.dumps(report, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
