"""Operate the unified healthcare RAG index (safe by default).

Examples:
    python -m app.scripts.index_rag migrate
    python -m app.scripts.index_rag dry-run
    python -m app.scripts.index_rag dry-run --record-types hospital,medical_rate
    python -m app.scripts.index_rag index --execute --provider gemini --batch-size 100
    python -m app.scripts.index_rag index --execute --record-types knowledge_document,provider --provider local
    python -m app.scripts.index_rag index --execute --resume <run-id>
    python -m app.scripts.index_rag status
    python -m app.scripts.index_rag retrieve "CGHS MRI brain plain" --limit 5

``index`` without ``--execute`` is a dry run. No production write occurs unless the operator
explicitly passes ``--execute``. The indexer is a separate process, so it never blocks API
requests.
"""
from __future__ import annotations

import argparse
import json
import sys

from app.core.database import SessionLocal, init_db
from app.services import unified_rag_service


def _types(value: str | None) -> list[str] | None:
    if not value:
        return None
    return [item.strip() for item in value.split(",") if item.strip()]


def _print(data: object) -> None:
    print(json.dumps(data, indent=2, ensure_ascii=False, default=str))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="PulseLine unified RAG index operations")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("migrate", help="apply the additive rag_records migration")

    dry = sub.add_parser("dry-run", help="measure an index run without writes or API calls")
    dry.add_argument("--record-types")
    dry.add_argument("--limit", type=int)
    dry.add_argument("--usd-per-1k-chars", type=float, default=0.000025)

    index = sub.add_parser("index", help="index source rows (dry run unless --execute)")
    index.add_argument("--execute", action="store_true")
    index.add_argument("--record-types")
    index.add_argument("--provider", choices=["auto", "gemini", "local"], default="auto")
    index.add_argument("--batch-size", type=int, default=100)
    index.add_argument("--limit", type=int)
    index.add_argument("--resume", metavar="RUN_ID")
    index.add_argument("--max-retries", type=int, default=2)

    status = sub.add_parser("status", help="index coverage and last run")
    status.add_argument("--json", action="store_true")

    retrieve = sub.add_parser("retrieve", help="bounded hybrid retrieval test")
    retrieve.add_argument("query")
    retrieve.add_argument("--limit", type=int, default=8)
    retrieve.add_argument("--record-types")
    retrieve.add_argument("--city")
    retrieve.add_argument("--state")
    retrieve.add_argument("--category")
    retrieve.add_argument("--service")
    retrieve.add_argument("--verification-status")
    retrieve.add_argument("--json", action="store_true")

    args = parser.parse_args(argv)
    init_db()
    db = SessionLocal()
    try:
        if args.command == "migrate":
            _print(unified_rag_service.migrate(db))
        elif args.command == "dry-run":
            _print(unified_rag_service.dry_run(
                db, record_types=_types(args.record_types), limit=args.limit,
                usd_per_1k_chars=args.usd_per_1k_chars,
            ))
        elif args.command == "index":
            if not args.execute:
                _print(unified_rag_service.dry_run(
                    db, record_types=_types(args.record_types), limit=args.limit,
                ))
                return 0
            result = unified_rag_service.index_records(
                db, record_types=_types(args.record_types), execute=True,
                provider=args.provider, batch_size=args.batch_size, limit=args.limit,
                resume_run_id=args.resume, max_retries=args.max_retries,
            )
            _print(result)
        elif args.command == "status":
            _print(unified_rag_service.health(db))
        elif args.command == "retrieve":
            result = unified_rag_service.retrieve(
                db, args.query, record_types=_types(args.record_types), limit=args.limit,
                city=args.city, state=args.state, category=args.category,
                service=args.service, verification_status=args.verification_status,
            )
            if args.json:
                _print(result)
            else:
                for record in result["records"]:
                    print(f"[{record['record_type']}] {record['score']:.3f} "
                          f"{record['title']} — {record['source_url'] or 'no source URL'}")
                print(f"\nbackend={result['backend']} vector_used={result['vector_used']} "
                      f"latency_ms={result['latency_ms']} records={len(result['records'])}")
        return 0
    except Exception as exc:
        print(f"error: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1
    finally:
        db.close()


if __name__ == "__main__":
    raise SystemExit(main())
