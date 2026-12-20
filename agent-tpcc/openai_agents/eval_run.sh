#!/bin/bash
# The Section 7 runs of the TPC-C agent (cross.py at 1 warehouse, skewness 0),
# with every model call answered by a real gpt-4o call of the calibration
# replayed into the request (its answer with the request's own items and IDs,
# and its latency; --sampled-latency; CALIBRATION, by default
# results/eval-calibration-gpt-4o/tpcc-replay.json; a latency-only file such as
# tpcc.json gives the mock's answers held to a drawn latency). Each point is
# run 3 times (REP 1, 2, 3), each repetition with a seed of its own (41 + REP)
# that every line shares. Dory is dory-c2 (views and handles, early
# validation with repair, the open loop's settings); the other lines call the
# plain tools.
#
# The sets (SET) and the lines they give:
#
#   pg   PostgreSQL: Plain (nocc), Long-SSI (postgres), Dory (dory-c2)
#   2pl  SQL Server, disk-based tables: Long-2PL (long-2pl)
#   occ  SQL Server, memory-optimized tables: Long-OCC (long-occ) and
#        Long-OCC + Cache (long-occ-cache)
#
# The points (POINT):
#
#   e3           E3 (Figure 6 (a)(b), Table 3): the requests alone, open loop,
#                2, 4, 8, 16, 32 and 64 a minute, each for 2 minutes but with
#                at least 10 requests (max(2N, 10) at N a minute: 5 minutes at
#                2, 2.5 at 4), a 100 s deadline from the arrival, at most 48 in
#                flight
#   e10-A1, e10-A2, e10-A3, e10-T1, e10-T3
#                E10 (Figure 9): the requests and go-tpc's transactions
#                (its standard mix) together, both open loop, 5 minutes:
#                A1-A3 4 requests a minute beside 100, 200 and 300 OLTP
#                transactions a second, T1 and T3 2 and 6 a minute beside 200
#   e10-agents   the requests alone at E10's 2, 4 and 6 a minute
#   e10-oltp     go-tpc's transactions alone at 100, 200, 300 and 400 a second
#
# Run it from agent-tpcc/ with the environment of cross.py (its module text:
# PostgreSQL as psql reaches it, CROSS_MSSQL_URL for SQL Server, go-tpc-open,
# PY) and that of the agent's runs; the 1-warehouse templates must exist
# (CROSS_WAREHOUSES=1 python openai_agents/cross.py template --database SET).
# A set's directory, results/eval-<experiment>-<set>-r<REP>, takes its points
# one after the other, and a point started again leaves out the runs it has
# (--skip-done); <directory>.environment.json records the machine
# (VM_TYPE, processors, memory) and the database container's limits
# (DB_CONTAINER for pg, MSSQL_DB_CONTAINER for 2pl and occ).
#
# usage: openai_agents/eval_run.sh pg|2pl|occ POINT
PY=${PY:-python}
USAGE="usage: $0 pg|2pl|occ POINT"
SET=${1:?$USAGE}
POINT=${2:?$USAGE}
case "$SET" in
  pg) METHODS=${METHODS:-nocc postgres dory-c2} ;;
  2pl) METHODS=${METHODS:-long-2pl} ;;
  occ) METHODS=${METHODS:-long-occ long-occ-cache} ;;
  *) echo "$USAGE" >&2; exit 1 ;;
esac
export CROSS_WAREHOUSES=1
REP=${REP:-1}
SEED=$((41 + REP))
HERE=$(cd "$(dirname "$0")" && pwd)
CALIBRATION=${CALIBRATION:-$HERE/../results/eval-calibration-gpt-4o/tpcc-replay.json}
COMMON=(--skewness 0 --deadline 100 --max-inflight 48 --seed "$SEED"
        --sampled-latency "$CALIBRATION" --skip-done)
# E3's window at N a minute: max(2N, 10) requests, so 2 minutes but at least 10 requests (2026-12-20).
seconds_of() { local n=${1%/min} r; r=$(( 2 * n > 10 ? 2 * n : 10 )); echo $(( r * 60 / n )); }
note() { echo "$(date -u +%FT%TZ) $*"; }
case "$POINT" in
  e3) EXPERIMENT=e3 ;;
  e10-A1) EXPERIMENT=e10; RATES=("4/min" 100) ;;
  e10-A2) EXPERIMENT=e10; RATES=("4/min" 200) ;;
  e10-A3) EXPERIMENT=e10; RATES=("4/min" 300) ;;
  e10-T1) EXPERIMENT=e10; RATES=("2/min" 200) ;;
  e10-T3) EXPERIMENT=e10; RATES=("6/min" 200) ;;
  e10-agents) EXPERIMENT=e10-agents ;;
  e10-oltp) EXPERIMENT=e10-oltp ;;
  *) echo "$USAGE" >&2; exit 1 ;;
esac
OUT=${OUT:-$HERE/../results/eval-$EXPERIMENT-$SET-r$REP}
if [ "$SET" = pg ]; then CONTAINER=${DB_CONTAINER:-}; else CONTAINER=${MSSQL_DB_CONTAINER:-}; fi
"$HERE/../../tau-bench/results/eval-environment.sh" "$OUT.environment.json" "$CONTAINER"
start=$(date +%s)
case "$EXPERIMENT" in
  e3)
    # E3_RATES: some of the rates, for a check (default: all six); one invocation a rate, its own window.
    read -r -a RATES <<< "${E3_RATES:-2/min 4/min 8/min 16/min 32/min 64/min}"
    for method in $METHODS; do
      for rate in "${RATES[@]}"; do
        $PY "$HERE/cross.py" agents "$method" "$rate" --seconds "$(seconds_of "$rate")" "${COMMON[@]}" \
          --out "$OUT" || exit 1
      done
    done ;;
  e10-agents)
    for method in $METHODS; do
      $PY "$HERE/cross.py" agents "$method" 2/min 4/min 6/min --seconds 300 "${COMMON[@]}" --out "$OUT" || exit 1
    done ;;
  e10)
    # shellcheck disable=SC2086
    $PY "$HERE/cross.py" point "${RATES[@]}" $METHODS --seconds 300 "${COMMON[@]}" --out "$OUT" || exit 1 ;;
  e10-oltp)
    $PY "$HERE/cross.py" oltp 100 200 300 400 --database "$SET" --seconds 300 --skip-done --out "$OUT" || exit 1 ;;
esac
note "$SET $POINT r$REP seed $SEED: exit=$? seconds=$(( $(date +%s) - start ))"
