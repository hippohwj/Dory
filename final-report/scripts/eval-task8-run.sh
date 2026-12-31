#!/bin/bash
# The Section 7 runs of task 8 on the OpenAI Agents SDK, with every model call
# answered by a real gpt-4o call of the calibration replayed into the request
# (its answer with the request's own values, and its latency;
# premise_bench.replay_model; CALIBRATION, by default
# results/eval-calibration-gpt-4o/task8-replay.json; a latency-only file such as
# task8.json gives the fake model's answers held to a drawn latency), except E5,
# whose calls take a fixed d, and real-32, whose calls are the real model's.
# Every line calls dory-c2's tools; Dory is dory-c2 with early validation
# (repair).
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
#               hotspot:0.9, R requests a minute (2, 4, 8, 16, 32, 64 or
#               128), a 100 s deadline from the arrival; a point's requests
#               arrive for about 2 minutes, but at least 10 of them (max(2R,
#               10) rounded up to a multiple of 5: 10, 10, 20, 35, 65 and 130
#               requests, so 5, 2.5, 2.5, 2.2, 2.03 and 2.03 minutes) and at
#               most the 160 fixtures (160 at 128 a minute, 75 s), all measured
#   e1-high-R   E1 (Figure 6 (a)(b)) above 128 a minute: R = 256, 512 or
#               1024 requests a minute, and 128 again as a check against
#               e1-rate-128; on pg Plain and Dory (METHODS=long-ssi for
#               Long-SSI), on 2pl and occ the set's lines. 1024 request
#               fixtures (TASK8_REQUEST_FIXTURES), in databases of their own
#               (tau2_task8_f1024, tau2_task8_ulock_f1024 and
#               tau2_task8_occ_f1024, with 2128 economy seats a date, so
#               the hot date never runs out); E1's window up to the 1024
#               fixtures (515, 1020 and 1020 requests: 2.01, 1.99 and 1.0
#               minutes; 128 keeps e1-rate-128's 160 requests in 75 s). One
#               client process sends the requests, as at every other point,
#               with up to 256 in flight (TASK8_MAX_WORKERS). TASK8_CLIENTS=N
#               spreads them over N processes (the runs of 2026-12-21 with
#               four and 512 in flight were set aside: one client process is
#               kept, 2026-12-22). PostgreSQL's max_connections must cover
#               the workers (1044 connections for 512).
#   real-32     e1-rate-32's requests on the real model in place of the LLM
#               replay, a 300 s deadline, up to 256 in flight as Figure 6's
#               long transactions have; ONE method a call (METHODS), in a
#               directory of its own, results/eval-real-32-<set>-<method>,
#               which must not be there yet: nothing is resumed or made
#               again, so no call is paid twice. Set the model
#               (TASK8_LLM_MODEL, TASK8_LLM_BASE_URL, TASK8_LLM_API_KEY) and
#               TASK8_LLM_CALL_CAP, the most calls the run may send, HTTP
#               retries included: past it the program calls no more.
#               model_calls.jsonl has each call's answer, latency, tokens and
#               retries, runs/*.model_exchanges.jsonl.gz each HTTP request
#               and response whole
#   real-check  2 requests of it at hotspot:0, where nothing conflicts: 10
#               calls a method
#   e1-skew     E1 (Figure 6 (c)(d)): 8 requests a minute (RATE=R for another
#               point of the rate curve), hotspot:0 to 1, the same window
#   e1-skew-64  the same at 64 requests a minute, without hotspot:0.9, which
#               is e1-rate-64's run
#   e1-wide-64, e1-wide-128
#               the long transactions' points of E1 that reached the 48
#               requests in flight, so that requests waited their turn in the
#               client (2026-12-21): the same requests with up to 256 in
#               flight (TASK8_MAX_WORKERS), more than a point has, so none
#               waits; hotspot:0.5, 0.75, 0.9 and 1 at 64 a minute, and
#               hotspot:0.9 at 128. They take the place of those points of
#               e1-rate and e1-skew-64 in Figure 6. On pg Long-SSI only:
#               Plain and Dory had at most 30 in flight
#   e1-dory-R   Dory on each database: e1-rate-R (R = 2 to 128, up to 256 in
#               flight) and e1-high-R (R = 256) with Dory (dory-c2) alone, on
#               2pl and occ; on pg they are e1-rate-R's and e1-high-R's runs
#   e1-dory-h1  the same at hotspot:1 and 64 requests a minute; on pg it is
#               e1-skew-64's run
#   e5          E5 (Figure 7a): closed loop, 30 workers x 3 requests
#               (PER_WORKER for another number), hotspot:0.9,
#               d 0.1, 0.25, 0.5, 1, 2, 4, 5 and 8 s (DELAYS for others; no
#               calibration), a 5400 s deadline (Long-SSI takes over 1200 s, the default,
#               from d 4 s on)
#   e6          E6 (Figure 7c): the history family
#               (task8_openai_agents_history_compare), K = 1, 3, 5 and 7
#               earlier reservations (N = K + 3 reasoning calls a task, the
#               paper's x-axis 4, 6, 8 and 10; the profile's call on top), closed
#               loop, 16 workers x 3 requests (PER_WORKER for another
#               number), hotspot:0.9, a 5400 s deadline,
#               the calls drawn from the family's calibration
#               (HISTORY_CALIBRATION, by default
#               results/eval-calibration-gpt-4o/history-from-task8.json: task
#               8's calls, the reviews drawn from pick_history's; made by
#               eval-calibration-run.sh build-history-from-task8)
#   e8-A1 .. e8-A3, e8-T1, e8-T3 .. e8-T6
#               E8 (Figure 9): hybrid-ol's cross, no price change
#               (seat_hold 50, ops_retime 50), hotspot:0.8, relaxed
#               durability; A1-A3 4 requests a minute beside 500, 700 and
#               900 OLTP transactions a second, T1 and T3 to T6 2, 6, 8, 10
#               and 12 a minute beside 700; E1's window (10 requests at 2 and
#               4 a minute, 15 at 6, 20 at 8 and 10, 25 at 12: 300, 150, 150,
#               150, 120 and 125 seconds), the OLTP transactions arriving for
#               the same time, all measured
#   e8-T7, e8-T8
#               beside Figure 9: the T-line at 32 and 64 requests a minute
#               (65 and 130 requests, 121.9 s), on 2pl up to 256 in flight
#               (TASK8_MAX_WORKERS) so that none waits its turn; on pg the
#               usual 48, more than Plain and Dory have there. In a set of
#               their own, results/eval-e8-high-<set>. Run with Plain
#               (METHODS=plain), Long-2PL and Dory on pg and 2pl
#               (METHODS=dory-c2)
#   e8-seven-R-O
#               E8 at seven points a line, even from almost nothing to the
#               limit: R requests a minute beside O OLTP transactions a
#               second. A-line: R = 60, O = 1, 500, 1000, 1500, 2000, 2500
#               and 3000; T-line: O = 1500, R = 1, 20, 40, 60, 80, 100 and
#               120. E1's window (10, 40, 80, 120, 160, 160 and 160 requests,
#               600, 120, 120, 120, 120, 96 and 80 s), up to 256 in flight
#               (TASK8_MAX_WORKERS) so that none waits its turn; an OLTP
#               stream sends one transaction a second, so O is the number of
#               streams. A process of its own sends the OLTP transactions
#               (TASK8_HYBRID_OL_OLTP_PROCESS), as go-tpc does for E10: in
#               one process with the requests they fill its core from about
#               1500 a second on. On pg max_connections 2000: Long-SSI fills
#               the memory for read/write conflicts, which grows with it, at
#               600. results/eval-e8-seven-<set>; Dory on 2pl with
#               METHODS=dory-c2 and OUT
#   e8-agents-R the requests alone at E8's settings, R = 2, 4 or 6 a minute,
#               E1's window
#   e8-oltp     the OLTP transactions alone at 500, 700 and 900 a second,
#               150 s each (the A-line's window)
#   e8-agents-16, -32, -64, -128
#               the most each load does alone, beside Figure 9: the long
#               transactions' requests alone at E8's settings and higher
#               rates, E1's window, up to 256 in flight (TASK8_MAX_WORKERS)
#               so that none waits its turn; on pg Long-SSI only
#   e8-oltp-limit
#               and the OLTP transactions alone at 1200, 1500, 2000 and 2500
#               a second, on occ at 3000 and 4000 too (OLTP_STREAMS, 10 a
#               second each), 60 s each
#
# It runs in tau-bench/ (paths below are relative to it), wherever it is called
# from, with the environment of tau-bench's README, "Running Task 8"
# (config/environment.example.sh); for 2pl and occ that of "Run on SQL Server" too (TASK8_DATABASE_URL;
# the script sets TASK8_MSSQL_UPDATE_LOCKS=1 or TASK8_MSSQL_TABLES=memory). A
# set's directory, results/eval-<experiment>-<set>, takes its points one after
# the other (--resume keeps the runs already there); the runner's output goes
# to <directory>.runner.log (not committed), and <directory>.environment.json
# records the machine (VM_TYPE, processors, memory) and the limits of the
# database's container (DB_CONTAINER).
#
# usage: final-report/scripts/eval-task8-run.sh pg|2pl|occ POINT
SCRIPTS=$(cd "$(dirname "$0")" && pwd) || exit 1
cd "$SCRIPTS/../../tau-bench" || exit 1
PY=${PY:-uv run python}
USAGE="usage: $0 pg|2pl|occ POINT"
SET=${1:?$USAGE}
POINT=${2:?$USAGE}
GIVEN_METHODS=${METHODS:-}
FIXTURES=160
case "$POINT" in
  e1-wide-* | real-*) export TASK8_MAX_WORKERS=256 ;;
  e1-dory-256) ;;
  e1-dory-*) export TASK8_MAX_WORKERS=256 ;;
  e8-T7 | e8-T8) if [ "$SET" != pg ]; then export TASK8_MAX_WORKERS=256; fi ;;
  e8-agents-16 | e8-agents-32 | e8-agents-64 | e8-agents-128) export TASK8_MAX_WORKERS=256 ;;
  e8-seven-*) export TASK8_MAX_WORKERS=256 TASK8_HYBRID_OL_OLTP_PROCESS=1 ;;
esac
case "$POINT" in
  e1-high-* | e1-dory-256)
    FIXTURES=1024
    case "$SET" in 2pl) OWN=ulock_ ;; occ) OWN=occ_ ;; *) OWN= ;; esac
    # One client process, 256 requests in flight (256 a minute x the 100 s deadline is 427: the rest wait their turn).
    export TASK8_REQUEST_FIXTURES=$FIXTURES TASK8_MAX_WORKERS=${TASK8_MAX_WORKERS:-256} TASK8_CLIENTS=${TASK8_CLIENTS:-1} \
      TASK8_DATABASE=tau2_task8_${OWN}f$FIXTURES ;;
esac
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
case "$POINT" in
  real-*)
    : "${TASK8_LLM_MODEL:?}" "${TASK8_LLM_BASE_URL:?}" "${TASK8_LLM_API_KEY:?}" "${TASK8_LLM_CALL_CAP:?the most model calls}"
    export TASK8_LLM_TEMPERATURE=0
    case "$GIVEN_METHODS" in "" | *,*) echo "$POINT: METHODS, one method: the call cap is a method's" >&2; exit 1 ;; esac ;;
esac
CALIBRATION=${CALIBRATION:-results/eval-calibration-gpt-4o/task8-replay.json}
export TASK8_OBSERVING=c2 TASK8_EARLY_VALIDATION=repair
rate() { awk -v n="$1" 'BEGIN { printf "%.16g", n / 60 }'; }
# A point's window (2026-12-20): about 2 minutes but at least 10 requests, that is max(2R, 10) requests at R a
# minute rounded up to a multiple of 5, as --workers N/5 x the stage's 5 a worker (a set's directory keeps one
# requests-per-worker for --resume, and the pools take at most 48 workers): 10, 10, 20, 35, 65 and 130
# requests at 2, 4, 8, 16, 32 and 64 a minute; --measure is their arrival time, N / R minutes. At most the
# request fixtures (task8_common.REQUEST_FIXTURES, FIXTURES): 160 at 128 a minute, 75 s; e1-high's 1024.
window() {
  local r=$1 n
  n=$(( 2 * r > 10 ? 2 * r : 10 ))
  n=$(( (n + 4) / 5 * 5 ))
  n=$(( n > FIXTURES / 5 * 5 ? FIXTURES / 5 * 5 : n ))
  echo "--workers $(( n / 5 )) --measure $(awk -v n="$n" -v r="$r" 'BEGIN { printf "%.16g", n * 60 / r }')"
}
EVAL=(-m premise_bench.task8_eval_compare)
SAMPLED=(--sampled-latency "$CALIBRATION")
COMMAND=run
case "$POINT" in
  e1-rate-2 | e1-rate-4 | e1-rate-8 | e1-rate-16 | e1-rate-32 | e1-rate-64 | e1-rate-128)
    R=${POINT#e1-rate-}
    EXPERIMENT=e1-rate
    WINDOW=$(window "$R") || exit 1
    # shellcheck disable=SC2206
    ARGS=(--stage eval-rate --arrival-rate "$(rate "$R")" $WINDOW) ;;
  real-check | real-32)
    EXPERIMENT=$POINT
    SAMPLED=()
    if [ "$POINT" = real-check ]; then
      WINDOW="--workers 1 --requests-per-worker 2 --policies hotspot:0 --measure 3.75"
    else
      WINDOW=$(window 32) || exit 1
    fi
    DEADLINE=${DEADLINE:-300}
    # shellcheck disable=SC2206
    ARGS=(--stage eval-rate --arrival-rate "$(rate 32)" $WINDOW
          --llm real --llm-model "$TASK8_LLM_MODEL" --reasoning-seconds 0)
    OUT=${OUT:-results/eval-$EXPERIMENT-$SET-$METHODS}
    if [ -e "$OUT" ]; then echo "$OUT is there already: a real run is not resumed" >&2; exit 1; fi ;;
  e1-high-128 | e1-high-256 | e1-high-512 | e1-high-1024)
    R=${POINT#e1-high-}
    EXPERIMENT=e1-high
    if [ "$SET" = pg ]; then METHODS=${GIVEN_METHODS:-plain,dory-c2}; fi
    # 128 a minute keeps e1-rate-128's window (160 requests, 75 s), so the two compare one to one.
    if [ "$R" = 128 ]; then WINDOW=$(FIXTURES=160 window "$R") || exit 1; else WINDOW=$(window "$R") || exit 1; fi
    # shellcheck disable=SC2206
    ARGS=(--stage eval-rate --arrival-rate "$(rate "$R")" $WINDOW) ;;
  e1-skew)
    R=${RATE:-8}
    EXPERIMENT=e1-skew
    WINDOW=$(window "$R") || exit 1
    # shellcheck disable=SC2206
    ARGS=(--stage eval-skew --arrival-rate "$(rate "$R")" $WINDOW) ;;
  e1-skew-64)
    R=64
    EXPERIMENT=e1-skew-64
    WINDOW=$(window "$R") || exit 1
    # shellcheck disable=SC2206
    ARGS=(--stage eval-skew --policies hotspot:0,hotspot:0.25,hotspot:0.5,hotspot:0.75,hotspot:1
          --arrival-rate "$(rate "$R")" $WINDOW) ;;
  e1-wide-64)
    EXPERIMENT=e1-wide
    if [ "$SET" = pg ]; then METHODS=${GIVEN_METHODS:-long-ssi}; fi
    WINDOW=$(window 64) || exit 1
    # shellcheck disable=SC2206
    ARGS=(--stage eval-skew --policies hotspot:0.5,hotspot:0.75,hotspot:0.9,hotspot:1
          --arrival-rate "$(rate 64)" $WINDOW) ;;
  e1-wide-128)
    EXPERIMENT=e1-wide
    if [ "$SET" = pg ]; then METHODS=${GIVEN_METHODS:-long-ssi}; fi
    WINDOW=$(window 128) || exit 1
    # shellcheck disable=SC2206
    ARGS=(--stage eval-rate --arrival-rate "$(rate 128)" $WINDOW) ;;
  e1-dory-2 | e1-dory-4 | e1-dory-8 | e1-dory-16 | e1-dory-32 | e1-dory-64 | e1-dory-128 | e1-dory-256)
    R=${POINT#e1-dory-}
    # The enlarged database's point has a directory of its own, as e1-high has.
    if [ "$R" = 256 ]; then EXPERIMENT=e1-dory-high; else EXPERIMENT=e1-dory; fi
    METHODS=${GIVEN_METHODS:-dory-c2}
    WINDOW=$(window "$R") || exit 1
    # shellcheck disable=SC2206
    ARGS=(--stage eval-rate --arrival-rate "$(rate "$R")" $WINDOW) ;;
  e1-dory-h1)
    EXPERIMENT=e1-dory-h1
    METHODS=${GIVEN_METHODS:-dory-c2}
    WINDOW=$(window 64) || exit 1
    # shellcheck disable=SC2206
    ARGS=(--stage eval-skew --policies hotspot:1 --arrival-rate "$(rate 64)" $WINDOW) ;;
  e5)
    EXPERIMENT=e5
    EVAL=(-m premise_bench.task8_openai_agents_compare)
    SAMPLED=()
    ARGS=(--workers 30 --requests-per-worker "${PER_WORKER:-3}" --policies hotspot:0.9
          --reasoning-seconds "${DELAYS:-0.1,0.25,0.5,1,2,4,5,8}" --deadline 5400 --llm fake) ;;
  e6)
    EXPERIMENT=e6
    EVAL=(-m premise_bench.task8_openai_agents_history_compare)
    SAMPLED=(--sampled-latency "${HISTORY_CALIBRATION:-results/eval-calibration-gpt-4o/history-from-task8.json}")
    ARGS=(--stage eval-complexity --requests-per-worker "${PER_WORKER:-3}") ;;
  e8-A1 | e8-A2 | e8-A3 | e8-T1 | e8-T3 | e8-T4 | e8-T5 | e8-T6 | e8-T7 | e8-T8)
    EXPERIMENT=e8
    case "$POINT" in
      e8-A1) R=4; STREAMS=50 ;;
      e8-A2) R=4; STREAMS=70 ;;
      e8-A3) R=4; STREAMS=90 ;;
      e8-T1) R=2; STREAMS=70 ;;
      e8-T3) R=6; STREAMS=70 ;;
      e8-T4) R=8; STREAMS=70 ;;
      e8-T5) R=10; STREAMS=70 ;;
      e8-T6) R=12; STREAMS=70 ;;
      e8-T7) R=32; STREAMS=70; EXPERIMENT=e8-high ;;
      e8-T8) R=64; STREAMS=70; EXPERIMENT=e8-high ;;
    esac
    # E1's window; the OLTP transactions arrive for as long as the requests do.
    WINDOW=$(window "$R") || exit 1
    # shellcheck disable=SC2206
    ARGS=(--stage eval-cross --arrival-rate "$(rate "$R")" --oltp-streams "$STREAMS" $WINDOW
          --oltp-seconds "${WINDOW##*--measure }")
    if [ "$SET" = occ ]; then ARGS+=(--oltp-procedures); fi ;;
  e8-seven-*-*)
    EXPERIMENT=e8-seven
    R=${POINT#e8-seven-}
    STREAMS=${R#*-}
    R=${R%%-*}
    case "$R $STREAMS" in *[!0-9\ ]* | " "* | *" ") echo "$USAGE" >&2; exit 1 ;; esac
    WINDOW=$(window "$R") || exit 1
    # shellcheck disable=SC2206
    ARGS=(--stage eval-cross --arrival-rate "$(rate "$R")" --oltp-streams "$STREAMS" --oltp-think 1 $WINDOW
          --oltp-seconds "${WINDOW##*--measure }")
    if [ "$SET" = occ ]; then ARGS+=(--oltp-procedures); fi ;;
  e8-agents-2 | e8-agents-4 | e8-agents-6)
    R=${POINT#e8-agents-}
    EXPERIMENT=e8-agents
    WINDOW=$(window "$R") || exit 1
    # shellcheck disable=SC2206
    ARGS=(--stage eval-cross --arrival-rate "$(rate "$R")" --oltp-streams 0 $WINDOW) ;;
  e8-agents-16 | e8-agents-32 | e8-agents-64 | e8-agents-128)
    R=${POINT#e8-agents-}
    EXPERIMENT=e8-agents-limit
    if [ "$SET" = pg ]; then METHODS=${GIVEN_METHODS:-long-ssi}; fi
    WINDOW=$(window "$R") || exit 1
    # shellcheck disable=SC2206
    ARGS=(--stage eval-cross --arrival-rate "$(rate "$R")" --oltp-streams 0 $WINDOW) ;;
  e8-oltp-limit)
    EXPERIMENT=e8-oltp-limit
    COMMAND=oltp
    SAMPLED=()
    METHODS=
    STREAMS=120,150,200,250
    if [ "$SET" = occ ]; then STREAMS=$STREAMS,300,400; fi
    ARGS=(--stage eval-cross --oltp-durability relaxed --seconds 60 --oltp-streams "${OLTP_STREAMS:-$STREAMS}")
    if [ "$SET" = occ ]; then ARGS+=(--oltp-procedures); fi ;;
  e8-oltp)
    EXPERIMENT=e8-oltp
    COMMAND=oltp
    SAMPLED=()
    METHODS=
    ARGS=(--stage eval-cross --oltp-durability relaxed --seconds 150)
    if [ "$SET" = occ ]; then ARGS+=(--oltp-procedures); fi ;;
  *) echo "$USAGE" >&2; exit 1 ;;
esac
# POLICIES and DEADLINE (seconds) take the place of the point's own. A point that the set has already is not run again
# with other ones: such runs need an OUT of their own.
if [ -n "${POLICIES:-}" ]; then ARGS+=(--policies "$POLICIES"); fi
if [ -n "${DEADLINE:-}" ]; then ARGS+=(--deadline "$DEADLINE"); fi
OUT=${OUT:-results/eval-$EXPERIMENT-$SET}
# One client process holds a few sockets per request in flight (256 in e1-high): a soft open-file limit of 1024
# runs out above 128 requests a minute (EMFILE), so raise it to the hard limit, at most 65536.
hard=$(ulimit -Hn)
ulimit -n $([ "$hard" = unlimited ] || [ "$hard" -gt 65536 ] && echo 65536 || echo "$hard")
"$SCRIPTS/eval-environment.sh" "$OUT.environment.json" "${DB_CONTAINER:-}"
start=$(date +%s)
$PY "${EVAL[@]}" $COMMAND "${SAMPLED[@]}" "${ARGS[@]}" ${METHODS:+--methods $METHODS} \
  $([ -e "$OUT" ] && echo --resume) --output "$OUT" >> "$OUT.runner.log" 2>&1 < /dev/null
echo "$SET $POINT ${METHODS:-} exit=$? seconds=$(( $(date +%s) - start )) $(date -u +%FT%TZ)"
