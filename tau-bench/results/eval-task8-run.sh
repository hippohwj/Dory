#!/bin/bash
# The Section 7 runs of task 8 on the OpenAI Agents SDK, with every model call
# answered by a real gpt-4o call of the calibration replayed into the request
# (its answer with the request's own values, and its latency;
# premise_bench.replay_model; CALIBRATION, by default
# results/eval-calibration-gpt-4o/task8-replay.json; a latency-only file such as
# task8.json gives the fake model's answers held to a drawn latency), except E5,
# whose calls take a fixed d. Every line calls dory-c2's tools; Dory is dory-c2 with early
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
#               hotspot:0.9, R requests a minute (2, 4, 8, 16, 32 or 64), a
#               100 s deadline from the arrival; a point's requests arrive for
#               about 2 minutes, but at least 10 of them (max(2R, 10) rounded
#               up to a multiple of 5: 10, 10, 20, 35, 65 and 130 requests, so
#               5, 2.5, 2.5, 2.2, 2.03 and 2.03 minutes), all measured
#   e1-skew     E1 (Figure 6 (c)(d)): 8 requests a minute (RATE=R for another
#               point of the rate curve), hotspot:0 to 1, the same window
#   e5          E5 (Figure 7a): closed loop, 30 workers x 3 requests,
#               hotspot:0.9, d 0.25, 0.5, 1, 2, 4, 5 and 8 s (no calibration),
#               a 5400 s deadline (Long-SSI takes over 1200 s, the default,
#               from d 4 s on)
#   e6          E6 (Figure 7c): the history family
#               (task8_openai_agents_history_compare), K = 1, 3, 5 and 7
#               earlier reservations (N = K + 3 reasoning calls a task, the
#               paper's x-axis 4, 6, 8 and 10; the profile's call on top), closed
#               loop, 16 workers x 3 requests, hotspot:0.9, a 5400 s deadline,
#               the calls drawn from the family's calibration
#               (HISTORY_CALIBRATION, by default
#               results/eval-calibration-gpt-4o/history-from-task8.json: task
#               8's calls, the reviews drawn from pick_history's; made by
#               eval-calibration-run.sh build-history-from-task8)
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
CALIBRATION=${CALIBRATION:-results/eval-calibration-gpt-4o/task8-replay.json}
export TASK8_OBSERVING=c2 TASK8_EARLY_VALIDATION=repair
rate() { awk -v n="$1" 'BEGIN { printf "%.16g", n / 60 }'; }
# A point's window (2026-12-20): about 2 minutes but at least 10 requests, that is max(2R, 10) requests at R a
# minute rounded up to a multiple of 5, as --workers N/5 x the stage's 5 a worker (a set's directory keeps one
# requests-per-worker for --resume, and the pools take at most 48 workers): 10, 10, 20, 35, 65 and 130
# requests at 2, 4, 8, 16, 32 and 64 a minute; --measure is their arrival time, N / R minutes.
window() {
  local r=$1 n
  n=$(( 2 * r > 10 ? 2 * r : 10 ))
  n=$(( (n + 4) / 5 * 5 ))
  echo "--workers $(( n / 5 )) --measure $(awk -v n="$n" -v r="$r" 'BEGIN { printf "%.16g", n * 60 / r }')"
}
EVAL=(-m premise_bench.task8_eval_compare)
SAMPLED=(--sampled-latency "$CALIBRATION")
COMMAND=run
case "$POINT" in
  e1-rate-2 | e1-rate-4 | e1-rate-8 | e1-rate-16 | e1-rate-32 | e1-rate-64)
    R=${POINT#e1-rate-}
    EXPERIMENT=e1-rate
    WINDOW=$(window "$R") || exit 1
    # shellcheck disable=SC2206
    ARGS=(--stage eval-rate --arrival-rate "$(rate "$R")" $WINDOW) ;;
  e1-skew)
    R=${RATE:-8}
    EXPERIMENT=e1-skew
    WINDOW=$(window "$R") || exit 1
    # shellcheck disable=SC2206
    ARGS=(--stage eval-skew --arrival-rate "$(rate "$R")" $WINDOW) ;;
  e5)
    EXPERIMENT=e5
    EVAL=(-m premise_bench.task8_openai_agents_compare)
    SAMPLED=()
    ARGS=(--workers 30 --requests-per-worker 3 --policies hotspot:0.9 --reasoning-seconds 0.25,0.5,1,2,4,5,8
          --deadline 5400 --llm fake) ;;
  e6)
    EXPERIMENT=e6
    EVAL=(-m premise_bench.task8_openai_agents_history_compare)
    SAMPLED=(--sampled-latency "${HISTORY_CALIBRATION:-results/eval-calibration-gpt-4o/history-from-task8.json}")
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
