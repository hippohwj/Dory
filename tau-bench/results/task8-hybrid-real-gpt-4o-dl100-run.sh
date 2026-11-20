#!/bin/bash
# The hybrid Task 8 on a real model: task 8's agents with b_oltp beside them
# (16 workers and 16 b_oltp threads, think 15 s, 3 requests per worker, seed 0)
# over the skew points hotspot:0 to hotspot:1, at d = 0 and a request deadline
# of 100 s, one method at a time, each into a directory named by the database
# and the transaction protocol. The sets made with it, on gpt-4o:
#
#   results/task8-hybrid-real-gpt-4o-dl100-skew-pg-plain        PostgreSQL, plain
#   results/task8-hybrid-real-gpt-4o-dl100-skew-pg-long-ssi     PostgreSQL, long-ssi (Long-SSI)
#   results/task8-hybrid-real-gpt-4o-dl100-skew-mssql-long-2pl  SQL Server, long-ssi with the seat
#                                                               rows read under update locks (Long-2PL)
#   results/task8-hybrid-real-gpt-4o-dl100-skew-mssql-long-occ  SQL Server, long-ssi on
#                                                               memory-optimized tables (Long-OCC)
#
# Run it from tau-bench/ with the environment of the README's "Running Task 8"
# section and the model's (TASK8_LLM_MODEL, TASK8_LLM_BASE_URL and the key in
# TASK8_LLM_API_KEY); for a SQL Server set the environment of "Run on SQL
# Server" too, with TASK8_MSSQL_UPDATE_LOCKS=1 or TASK8_MSSQL_TABLES=memory.
#
# Each point is one task8_compare invocation (--resume keeps the complete runs
# of the directory), so config.json holds the last invocation's lists. Between
# two points task8-hybrid-real-gpt-4o-dl100-check.py counts the method's model
# calls and stops the script when the next point could pass CAP, or when the
# point's run is not valid, has more than 2 agent errors or had more than 5% of
# its calls retried. The sets ran with CAP 1200 for plain (PER_REQUEST=4,
# SPENT=4: the model check) and 18000, 8000 and 18000 for long-ssi, and made
# 1,152, 10,059, 1,351 and 9,930 calls.
#
# usage: results/task8-hybrid-real-gpt-4o-dl100-run.sh METHOD CAP [OUT]
#   CAP  the most model calls (HTTP retries included) METHOD may make in OUT
#   OUT  default results/task8-hybrid-real-gpt-4o-dl100-skew-<database>-<protocol>,
#        from METHOD and the environment
# environment:
#   POINTS       the hotspot shares, default "0 0.25 0.5 0.75 0.9 1"
#   PER_REQUEST  the most calls one request can make: 4 for plain; default 100,
#                which no request of the long transaction reached in 100 s (71)
#   SPENT        calls already made outside OUT, default 0
#   LLM          real (default); scripted or fake rehearse without the model
PY=${PY:-uv run python}
USAGE="usage: $0 METHOD CAP [OUT]"
METHOD=${1:?$USAGE}
CAP=${2:?$USAGE}
OUT=${3:-}
POINTS=${POINTS:-"0 0.25 0.5 0.75 0.9 1"}
PER_REQUEST=${PER_REQUEST:-100}
SPENT=${SPENT:-0}
LLM=${LLM:-real}
if [ -z "$OUT" ]; then
  [ "$LLM" = real ] || { echo "give OUT for a rehearsal" >&2; exit 1; }
  case "${TASK8_DATABASE_URL:-}" in
    mssql*)
      if [ "${TASK8_MSSQL_TABLES:-}" = memory ]; then KIND=occ
      elif [ "${TASK8_MSSQL_UPDATE_LOCKS:-}" = 1 ]; then KIND=2pl
      else KIND=2pl-noulock; fi
      if [ "$METHOD" = long-ssi ]; then NAME=mssql-long-$KIND; else NAME=mssql-$KIND-$METHOD; fi ;;
    *) NAME=pg-$METHOD ;;
  esac
  OUT=results/task8-hybrid-real-gpt-4o-dl100-skew-$NAME
fi
CHECK="$(dirname "$0")/task8-hybrid-real-gpt-4o-dl100-check.py"
MODEL=()
if [ "$LLM" = real ]; then
  MODEL=(--llm-model "${TASK8_LLM_MODEL:?set TASK8_LLM_MODEL}")
fi

note() { echo "$(date -u +%FT%TZ) $*"; }
note "begin: $METHOD, $LLM, points $POINTS, cap $CAP, spent $SPENT, output $OUT"
for h in $POINTS; do
  $PY "$CHECK" before "$OUT" "$METHOD" hotspot:$h --cap $CAP --spent $SPENT --per-request $PER_REQUEST \
    || { note "stopped before hotspot:$h"; exit 1; }
  note "hotspot:$h start"
  start=$(date +%s)
  $PY -m premise_bench.task8_compare run --stage b_oltp-skew --policies hotspot:$h --methods "$METHOD" \
    --llm $LLM "${MODEL[@]}" --reasoning-seconds 0 --b-oltp-ratio 1 --deadline 100 --resume \
    --output "$OUT" >> "$OUT.$METHOD.runner.log" 2>&1 < /dev/null
  note "hotspot:$h exit=$? seconds=$(( $(date +%s) - start ))"
  $PY "$CHECK" after "$OUT" "$METHOD" hotspot:$h --cap $CAP --spent $SPENT --per-request $PER_REQUEST \
    || { note "stopped after hotspot:$h"; exit 1; }
done
note "all done"
