#!/bin/bash
# Task 8 on SQL Server under lock-based SERIALIZABLE with the seat rows read
# under update locks: the runs of task8-mssql-2pl-d5-run.sh again (long-ssi,
# dory and dory-facts at d = 5 s, 3 requests per worker, seed 0; the
# concurrency sweep, the skew sweep and two more points; 39 runs). Run it from
# tau-bench/ with the environment of the README's "Run on SQL Server" section;
# TASK8_MSSQL_UPDATE_LOCKS=1, which this script sets, puts flight_dates behind
# a view that reads with UPDLOCK.
#
# The three methods run at the same time, each in a business database and a
# result directory of its own (results/task8-mssql-2pl-ulock-d5-<method>), so
# they share no table and no lock, only the server; summarize then writes
# their one summary to results/task8-mssql-2pl-ulock-d5. --resume keeps the
# complete runs of a directory, so a stopped script goes on where it was.
#
# usage: results/task8-mssql-2pl-ulock-d5-run.sh [OUT]   (default: results/task8-mssql-2pl-ulock-d5)
export TASK8_MSSQL_UPDATE_LOCKS=1
PY=${PY:-uv run python}
OUT=${1:-results/task8-mssql-2pl-ulock-d5}

method() {
  name=$1
  export TASK8_DATABASE=$2
  group() {
    start=$(date +%s)
    $PY -m premise_bench.task8_compare run "$@" --methods $name --reasoning-seconds 5 \
      --requests-per-worker 3 --seeds 0 --deadline 5400 --resume --output $OUT-$name >> $OUT-$name.runner.log 2>&1
    echo "$name exit=$? seconds=$(( $(date +%s) - start )) $* $(date -u +%FT%TZ)"
  }
  group --workers 1,8,16,32,48 --policies hotspot:0.9
  group --workers 30 --policies hotspot:0,hotspot:0.25,hotspot:0.5,hotspot:0.75,hotspot:0.9,hotspot:1
  group --workers 16 --policies hotspot:0,hotspot:0.5
}

method long-ssi tau2_task8_ulock_long &
method dory tau2_task8_ulock_dory &
method dory-facts tau2_task8_ulock_facts &
wait
$PY -m premise_bench.task8_compare summarize $OUT-long-ssi $OUT-dory $OUT-dory-facts --output $OUT > /dev/null
echo "all done $(date -u +%FT%TZ)"
