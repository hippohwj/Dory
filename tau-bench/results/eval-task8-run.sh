#!/bin/bash
# The Section 7 runs of task 8 on the OpenAI Agents SDK, with every model call
# answered by the fake model and held to a latency drawn from a calibration of
# gpt-4o (premise_bench.task8_eval_compare; CALIBRATION, by default
# results/eval-calibration-gpt-4o/task8.json), except E5, whose calls take a
# fixed d. Every line calls dory-c2's tools; Dory is dory-c2 with early
# validation (repair).
#
# The sets (SET) and the lines they give:
#
#   pg   PostgreSQL: Plain (plain), Long-SSI (long-ssi), Dory (dory-c2)
#   2pl  SQL Server, the seat rows read under update locks: Long-2PL (long-ssi)
#   occ  SQL Server, memory-optimized tables: Long-OCC (long-ssi) and
#        Long-OCC + Cache (long-cache); in E8 the OLTP transactions there are
#        natively compiled procedures
#
# The points (POINT):
#
#   e1-rate-R   E1 (Figure 6 (a)(b), Table 3): the requests alone, open loop,
#               hotspot:0.9, R requests a minute (2, 4, 8, 16, 32 or 64) for 5
#               minutes, all measured, a 100 s deadline from the arrival; at
#               64 the 160 fixtures arrive in 150 s, which is what is measured
#   e1-skew     E1 (Figure 6 (c)(d)): 8 requests a minute (RATE=R for another
#               point of the rate curve), hotspot:0 to 1
#   e5          E5 (Figure 7a): closed loop, 30 workers x 3 requests,
#               hotspot:0.9, d 0.25, 0.5, 1, 2, 4, 5 and 8 s (no calibration)
#   e6          E6 (Figure 7c): the history family
#               (task8_openai_agents_history_compare), K = 1, 3, 5 and 7
#               earlier reservations (N = K + 3 reasoning calls a task, the
#               paper's x-axis 4, 6, 8 and 10; the profile's call on top), closed
#               loop, 16 workers x 3 requests, hotspot:0.9, a 5400 s deadline,
#               the calls drawn from the family's calibration
#               (HISTORY_CALIBRATION, by default
#               results/eval-calibration-gpt-4o/history.json)
#   e8-A1 .. e8-A3, e8-T1, e8-T3
#               E8 (Figure 9): hybrid-ol's cross, no price change
#               (seat_hold 50, ops_retime 50), hotspot:0.8, relaxed
#               durability; A1-A3 4 requests a minute beside 500, 700 and
#               900 OLTP transactions a second, T1 and T3 2 and 6 a minute
#               beside 700
#   e8-agents-R the requests alone at E8's settings, R = 2, 4 or 6 a minute
#   e8-oltp     the OLTP transactions alone at 500, 700 and 900 a second
#
# Run it from tau-bench/ with the environment of the README's "Running Task 8"
# section; for 2pl and occ that of "Run on SQL Server" too (TASK8_DATABASE_URL;
# the script sets TASK8_MSSQL_UPDATE_LOCKS=1 or TASK8_MSSQL_TABLES=memory). A
# set's directory, results/eval-<experiment>-<set>, takes its points one after
# the other (--resume keeps the runs already there); the runner's output goes
# to <directory>.runner.log (not committed), and <directory>.environment.json
# records the machine (VM_TYPE, processors, memory) and the limits of the
# database's container (DB_CONTAINER).
#
# usage: results/eval-task8-run.sh pg|2pl|occ POINT
PY=${PY:-uv run python}
USAGE="usage: $0 pg|2pl|occ POINT"
SET=${1:?$USAGE}
POINT=${2:?$USAGE}
case "$SET" in
  pg) METHODS=${METHODS:-plain,long-ssi,dory-c2} ;;
  2pl) METHODS=${METHODS:-long-ssi}; export TASK8_MSSQL_UPDATE_LOCKS=1 ;;
  occ) METHODS=${METHODS:-long-ssi,long-cache}; export TASK8_MSSQL_TABLES=memory ;;
  *) echo "$USAGE" >&2; exit 1 ;;
esac
case "$SET ${TASK8_DATABASE_URL:-}" in
  "pg mssql"*) echo "pg runs on PostgreSQL: unset TASK8_DATABASE_URL" >&2; exit 1 ;;
  "pg "* | *" mssql"*) ;;
  *) echo "$SET runs on SQL Server: set TASK8_DATABASE_URL" >&2; exit 1 ;;
esac
CALIBRATION=${CALIBRATION:-results/eval-calibration-gpt-4o/task8.json}
export TASK8_OBSERVING=c2 TASK8_EARLY_VALIDATION=repair
rate() { awk -v n="$1" 'BEGIN { printf "%.16g", n / 60 }'; }
EVAL=(-m premise_bench.task8_eval_compare)
SAMPLED=(--sampled-latency "$CALIBRATION")
COMMAND=run
case "$POINT" in
  e1-rate-2 | e1-rate-4 | e1-rate-8 | e1-rate-16 | e1-rate-32 | e1-rate-64)
    R=${POINT#e1-rate-}
    EXPERIMENT=e1-rate
    ARGS=(--stage eval-rate --arrival-rate "$(rate "$R")")
    if [ "$R" = 64 ]; then ARGS+=(--workers 32 --measure 150); else ARGS+=(--workers "$R"); fi ;;
  e1-skew)
    R=${RATE:-8}
    EXPERIMENT=e1-skew
    ARGS=(--stage eval-skew --arrival-rate "$(rate "$R")" --workers "$R") ;;
  e5)
    EXPERIMENT=e5
    EVAL=(-m premise_bench.task8_openai_agents_compare)
    SAMPLED=()
    ARGS=(--workers 30 --requests-per-worker 3 --policies hotspot:0.9 --reasoning-seconds 0.25,0.5,1,2,4,5,8
          --llm fake) ;;
  e6)
    EXPERIMENT=e6
    EVAL=(-m premise_bench.task8_openai_agents_history_compare)
    SAMPLED=(--sampled-latency "${HISTORY_CALIBRATION:-results/eval-calibration-gpt-4o/history.json}")
    ARGS=(--stage eval-complexity) ;;
  e8-A1 | e8-A2 | e8-A3 | e8-T1 | e8-T3)
    EXPERIMENT=e8
    case "$POINT" in
      e8-A1) ARGS=(--workers 4 --arrival-rate "$(rate 4)" --oltp-streams 50) ;;
      e8-A2) ARGS=(--workers 4 --arrival-rate "$(rate 4)" --oltp-streams 70) ;;
      e8-A3) ARGS=(--workers 4 --arrival-rate "$(rate 4)" --oltp-streams 90) ;;
      e8-T1) ARGS=(--workers 2 --arrival-rate "$(rate 2)" --oltp-streams 70) ;;
      e8-T3) ARGS=(--workers 6 --arrival-rate "$(rate 6)" --oltp-streams 70) ;;
    esac
    ARGS=(--stage eval-cross "${ARGS[@]}")
    if [ "$SET" = occ ]; then ARGS+=(--oltp-procedures); fi ;;
  e8-agents-2 | e8-agents-4 | e8-agents-6)
    R=${POINT#e8-agents-}
    EXPERIMENT=e8-agents
    ARGS=(--stage eval-cross --workers "$R" --arrival-rate "$(rate "$R")" --oltp-streams 0) ;;
  e8-oltp)
    EXPERIMENT=e8-oltp
    COMMAND=oltp
    SAMPLED=()
    METHODS=
    ARGS=(--stage eval-cross --oltp-durability relaxed --seconds 300)
    if [ "$SET" = occ ]; then ARGS+=(--oltp-procedures); fi ;;
  *) echo "$USAGE" >&2; exit 1 ;;
esac
OUT=${OUT:-results/eval-$EXPERIMENT-$SET}
"$(dirname "$0")/eval-environment.sh" "$OUT.environment.json" "${DB_CONTAINER:-}"
start=$(date +%s)
$PY "${EVAL[@]}" $COMMAND "${SAMPLED[@]}" "${ARGS[@]}" ${METHODS:+--methods $METHODS} \
  $([ -e "$OUT" ] && echo --resume) --output "$OUT" >> "$OUT.runner.log" 2>&1 < /dev/null
echo "$SET $POINT ${METHODS:-} exit=$? seconds=$(( $(date +%s) - start )) $(date -u +%FT%TZ)"
