#!/bin/bash
# Task 8 on SQL Server's memory-optimized tables, which run under its
# optimistic protocol: the runs of task8-mssql-2pl-d5-run.sh again (long-ssi,
# dory and dory-facts at d = 5 s, 3 requests per worker, seed 0; the
# concurrency sweep, the skew sweep and two more points; 39 runs), into
# results/task8-mssql-occ-d5. Run it from tau-bench/ with the environment of
# the README's "Run on SQL Server" section; TASK8_MSSQL_TABLES=memory, which
# this script sets, puts the tables in memory in a database of their own
# (tau2_task8_occ). --resume keeps the complete runs of the directory, so a
# stopped script goes on where it was.
#
# usage: results/task8-mssql-occ-d5-run.sh [OUT]   (default: results/task8-mssql-occ-d5)
export TASK8_MSSQL_TABLES=memory
PY=${PY:-uv run python}
OUT=${1:-results/task8-mssql-occ-d5}

group() {
  name=$1; shift
  start=$(date +%s)
  echo "$name start $(date -u +%FT%TZ)"
  $PY -m premise_bench.task8_compare run "$@" --methods long-ssi,dory,dory-facts --reasoning-seconds 5 \
    --requests-per-worker 3 --seeds 0 --deadline 5400 --resume --output $OUT >> $OUT.runner.log 2>&1
  echo "$name exit=$? seconds=$(( $(date +%s) - start )) $(date -u +%FT%TZ)"
}

group concurrency --workers 1,8,16,32,48 --policies hotspot:0.9
group skew --workers 30 --policies hotspot:0,hotspot:0.25,hotspot:0.5,hotspot:0.75,hotspot:0.9,hotspot:1
group points --workers 16 --policies hotspot:0,hotspot:0.5
echo "all done $(date -u +%FT%TZ)"
