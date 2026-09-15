#!/bin/bash
# Reset Doltgres's crmarena_b2b database to the pristine post-migration
# state. Called by scripts/08b_concurrency_experiment.py between
# (backend=doltgres, N=...) datapoints in write-workload experiments
# where trial 0's merge_branch actually applies changes to main.
#
# Without this, main accumulates writes from each datapoint, and
# subsequent datapoints' merges become no-op (empty diff) - making
# the merge cost measurement artificially low after the first round.
#
# Approach: DROP DATABASE; CREATE DATABASE; re-run migration. Takes
# ~20-30s per call. The migration script's --target doltgres path
# automatically issues dolt_add('-A') + dolt_commit at the end, so
# main has the data in committed history for new branches to inherit.
set -e

REPO_ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
cd "$REPO_ROOT"

docker exec -e PGPASSWORD=crmarena crmarena-dg psql -U postgres -h localhost -c \
    "DROP DATABASE IF EXISTS crmarena_b2b;" > /dev/null
docker exec -e PGPASSWORD=crmarena crmarena-dg psql -U postgres -h localhost -c \
    "CREATE DATABASE crmarena_b2b;" > /dev/null

.venv/bin/python3 scripts/pg-control/migrate_sqlite_to_postgres.py \
    --target doltgres --org b2b
