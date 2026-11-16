#!/bin/bash
# Task 8 on SQL Server, whose SERIALIZABLE is lock-based: long-ssi, dory and
# dory-facts at d = 5 s, 3 requests per worker, seed 0, into
# results/task8-mssql-2pl-d5. Three groups in one directory: the concurrency
# sweep (h = 0.9, 1-48 workers), the skew sweep (30 workers, h = 0-1) and two
# more points at 16 workers (h = 0 and 0.5); 39 runs. Run it from tau-bench/
# with the environment of the README's "Run on SQL Server" section
# (TASK8_DATABASE_URL names the server). --resume keeps the complete runs of
# the directory, so a stopped script goes on where it was.
#
# usage: results/task8-mssql-2pl-d5-run.sh [OUT]   (default: results/task8-mssql-2pl-d5)
PY=${PY:-uv run python}
OUT=${1:-results/task8-mssql-2pl-d5}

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
