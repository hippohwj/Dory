#!/bin/bash
# Reset TiDB's crmarena_b2b database to the pristine post-migration state.
# Called by scripts/08b_concurrency_experiment.py between datapoints in
# write-workload experiments where trial 0's merge_branch (COMMIT) persists
# the agent's UPDATE to canonical state. Without the reset, subsequent
# datapoints would start from drifted state.
#
# DROP DATABASE; re-migrate. The migration's --target tidb path recreates
# the database and reloads all 27 tables (~29K rows).
set -e

REPO_ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
cd "$REPO_ROOT"

.venv/bin/python3 - <<'PY'
import pymysql
c = pymysql.connect(host="127.0.0.1", port=4000, user="root", password="",
                    autocommit=True)
c.cursor().execute("DROP DATABASE IF EXISTS crmarena_b2b")
c.close()
PY

.venv/bin/python3 scripts/pg-control/migrate_sqlite_to_postgres.py \
    --target tidb --org b2b
