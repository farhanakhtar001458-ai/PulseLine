"""Boot a disposable PostgreSQL 16 + pgvector for local development.

`pgserver` ships a PostgreSQL build with the `vector` extension inside the Python wheel,
so the real vector path can be exercised without Docker or system packages:

    python -m app.scripts.dev_postgres --data-dir /tmp/pulseline_pgdata

It prints the SQLAlchemy URL and then stays in the foreground. In another shell:

    export DATABASE_URL='postgresql+psycopg://postgres:@/postgres?host=/tmp/pulseline_pgdata'
    python -m app.scripts.seed
    python -m app.scripts.index_vectors
    uvicorn app.main:app --port 8000

PostGIS is *not* included in this build. The application only needs PostGIS for optional
geometry columns; distances use haversine in Python. See infra/db/postgres_init.sql for
the SQL to run on Neon/Supabase where PostGIS is available.
"""
from __future__ import annotations

import argparse
import json
import time

import pgserver


def main() -> None:
    parser = argparse.ArgumentParser(description="Start local PostgreSQL 16 + pgvector")
    parser.add_argument("--data-dir", default="/tmp/pulseline_pgdata")
    parser.add_argument("--once", action="store_true",
                        help="Print the URL and exit, leaving the server running")
    args = parser.parse_args()

    server = pgserver.get_server(args.data_dir)
    uri = server.get_uri()
    sqlalchemy_uri = uri.replace("postgresql://", "postgresql+psycopg://", 1)
    print(json.dumps({
        "pg_uri": uri,
        "database_url": sqlalchemy_uri,
        "hint": "export DATABASE_URL='%s'" % sqlalchemy_uri,
    }, indent=2), flush=True)

    try:
        print(server.psql("select version();"), flush=True)
    except Exception as exc:  # pragma: no cover - diagnostic only
        print("psql unavailable:", exc, flush=True)

    if args.once:
        return
    try:
        while True:
            time.sleep(3600)
    except KeyboardInterrupt:
        print("Stopping local PostgreSQL…", flush=True)
        server.cleanup()


if __name__ == "__main__":
    main()
