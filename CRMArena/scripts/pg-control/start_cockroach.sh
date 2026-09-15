#!/bin/bash
# Start a single-node CockroachDB container for the Phase 5d concurrency
# experiment (OCC+MVCC baseline). CockroachDB speaks the Postgres wire
# protocol, so psycopg2 + SQLAlchemy work identically.
#
# Ports:
#   26257 - SQL (Postgres wire)
#   8081  - Admin UI (we use 8081 to avoid colliding with anything on 8080)
#
# Mode: --insecure (no auth). Only safe for local benchmarks.
#
# After start, wait ~5s for it to accept connections, then run migration:
#   .venv/bin/python3 scripts/pg-control/migrate_sqlite_to_postgres.py \
#       --target cockroach --org b2b
set -e

if docker ps -a --format '{{.Names}}' | grep -q '^crmarena-cr$'; then
    echo "Container crmarena-cr already exists. Stop and remove it with:"
    echo "  ./scripts/pg-control/stop_cockroach.sh"
    exit 1
fi

docker run -d --name crmarena-cr \
    -p 26257:26257 -p 8081:8080 \
    cockroachdb/cockroach:latest \
    start-single-node --insecure --advertise-addr=localhost \
    --store=type=mem,size=2GiB

echo "CockroachDB started:"
echo "  SQL endpoint: localhost:26257 (user=root, no password)"
echo "  Admin UI:     http://localhost:8081"
echo
echo "Wait ~5s for it to accept connections, then run migration:"
echo "  .venv/bin/python3 scripts/pg-control/migrate_sqlite_to_postgres.py \\"
echo "      --target cockroach --org b2b"
