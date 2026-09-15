#!/bin/bash
# Reset CockroachDB's crmarena_b2b database to the pristine post-migration
# state. Called by scripts/08b_concurrency_experiment.py between
# (backend=cockroach, N=...) datapoints to undo trial 0's committed writes
# from the previous datapoint.
#
# Approach: DROP DATABASE; CREATE DATABASE; re-run migration. Takes ~20-30s
# per call. CockroachDB doesn't have Postgres's CREATE DATABASE ... TEMPLATE
# trick so this is the cleanest reset path.
set -e

REPO_ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
cd "$REPO_ROOT"

docker exec crmarena-cr ./cockroach sql --insecure -e \
    "DROP DATABASE IF EXISTS crmarena_b2b CASCADE; CREATE DATABASE crmarena_b2b;" \
    > /dev/null

.venv/bin/python3 scripts/pg-control/migrate_sqlite_to_postgres.py \
    --target cockroach --org b2b
