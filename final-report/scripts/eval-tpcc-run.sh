#!/bin/bash
# The Section 7 runs of the TPC-C agent (cross.py at 1 warehouse, skewness 1.5:
# SKEWNESS, the Zipf skewness of the requests' districts and customers; 0 until
# 2026-12-20, whose sets keep their names),
# with every model call answered by a real gpt-4o call of the calibration
# replayed into the request (its answer with the request's own items and IDs,
# and its latency; --sampled-latency; CALIBRATION, by default
# results/eval-calibration-gpt-4o/tpcc-replay.json; a latency-only file such as
# tpcc.json gives the mock's answers held to a drawn latency). A repetition
# (REP, 1 by default) has a seed of its own (41 + REP) that every line shares:
# the ablation has REP 1, 2 and 3, the other points REP 1, some of them run
# again with the same seed in a directory of their own (OUT) and put into the
# set afterwards. Dory is dory-c2
# (views and handles, early validation with repair, the open loop's settings);
# Long-OCC + Cache has the same views and handles (its runs until 2026-12-29
# called the plain tools);
# the other lines call the plain tools.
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
#                4, 8, 16, 32, 64 and 128 a minute (E3_RATES for others),
#                each for 2 minutes but with at least 10 requests (max(2N,
#                10) at N a minute: 2.5 minutes at 4), a 100 s deadline from
#                the arrival, tried until then under every method, and at
#                most 512 in flight, more than arrive in 100 s, so no request
#                waits its turn. One client process sends them
#                (E3_CLIENTS=N spreads them over N processes; the runs of
#                2026-12-21 with four were set aside: one client process is
#                kept, 2026-12-22). Until 2026-12-21 the baselines gave up after
#                3 retries, Dory after 3 attempts of 8 validates, and 48 were
#                in flight at most; those sets are named superseded-3retries-*
#   e3-wN        E3 at N warehouses (1, 2, 4, 8, 16): the requests alone at
#                E3_W_RATE (64/min by default) for E3's window, in a
#                directory of its own,
#                results/eval-e3-wN-s<SKEWNESS>-<set>-r<REP>. Figure 6
#                (c)(d) is e3-w8 with SKEWNESS 0, 0.5, 1, 1.5, 2 and 2.5: at
#                one warehouse the requests overlap in its ten districts at skewness 0 too. Needs N warehouses'
#                templates (CROSS_WAREHOUSES=N python openai_agents/cross.py
#                template --database SET)
#   ablation     E7's TPC-C version (Figure 8): e3-w8's runs at 64/min, on pg
#                only, of ssi (postgres: Long-SSI), base (dory, early
#                validation off), repair (dory, repair), reduction (dory-c2,
#                off) and full (dory-c2, repair: the Dory of the other
#                figures); the first three have the plain tools. BARS for some
#                of them. SKEWNESS 1, 1.5, 2 and 2.5, REP 1, 2 and 3;
#                results/eval-ablation-tpcc-s<SKEWNESS>-pg-r<REP>. The runs
#                in which a request had reached the 100 s deadline, and ssi's
#                and repair's, were made with DEADLINE=300
#   e10-A1, e10-A2, e10-A3, e10-T1, e10-T3, e10-T4, e10-T5, e10-T6
#                E10 (Figure 9): the requests and go-tpc's transactions
#                (its standard mix) together, both open loop, for E3's
#                window of the agent's rate (2.5 minutes at 4 a minute, 5 at
#                2, 2 from 6 on), each request tried until its deadline as in E3
#                (at most 48 in flight, more than arrive in 100 s): A1-A3 4
#                requests a minute beside 100, 200 and 300 OLTP transactions
#                a second, T1, T3, T4, T5 and T6 2, 6, 8, 12 and 16 a
#                minute beside 200
#   e10-T7, e10-T8
#                beside Figure 9: the T-line at 32 and 64 requests a minute (2
#                minutes), at most 512 in flight as in E3, so that none waits
#                its turn; in a set of their own,
#                results/eval-e10-high-s<SKEWNESS>-<set>-r<REP>. Run with
#                Plain (METHODS=nocc), Long-2PL and Dory on pg
#                (METHODS=dory-c2) and 2pl (METHODS=dory-2pl)
#   e10-seven-<R>-<O>
#                Figure 9's TPC-C at seven points a line: R requests a minute
#                beside O OLTP transactions a second, for E3's window of R (2
#                minutes, 10 at 1 a minute), at most 512 in flight; in a set of
#                their own, results/eval-e10-seven-s<SKEWNESS>-<set>-r<REP>.
#                The A-line is 45 a minute beside 1, 100, 200, 300, 400, 500
#                and 600, the T-line 1, 15, 30, 45, 60, 75 and 90 a minute
#                beside 300: the lines cross at the middle of both ranges; with
#                O = 0 the requests run alone (agents.jsonl)
#   e10-agents   the requests alone at E10's 2, 4 and 6 a minute, E3's window
#   e10-oltp     go-tpc's transactions alone at 100, 200, 300 and 400 a
#                second, 150 s each (the A-line's window)
#   e10-oltp-limit
#                the most they do alone: higher rates, 60 s each (OLTP_RATES;
#                by default 500 to 2000 a second on pg,
#                350, 400 and 500 on 2pl, 500, 600, 800 and 1000 on occ)
#
# It runs in agent-tpcc/, wherever it is called from, with the environment of
# cross.py (config/environment.example.sh; cross.py's module text:
# PostgreSQL as psql reaches it, CROSS_MSSQL_URL for SQL Server, go-tpc-open,
# PY) and that of the agent's runs; the 1-warehouse templates must exist
# (CROSS_WAREHOUSES=1 python openai_agents/cross.py template --database SET;
# e3-wN needs N warehouses' too).
# A set's directory, results/eval-<experiment>-s<SKEWNESS>-<set>-r<REP>
# (results/eval-e3-w<N>-s<SKEWNESS>-<set>-r<REP>; without -s<SKEWNESS> at
# skewness 0, and for e10-oltp, which has no requests), takes its points
# one after the other, and a point started again leaves out the runs it has
# (--skip-done); <directory>.environment.json records the machine
# (VM_TYPE, processors, memory) and the database container's limits
# (DB_CONTAINER for pg, MSSQL_DB_CONTAINER for 2pl and occ).
#
# DEADLINE is a request's deadline in seconds from its arrival (default: 100);
# a point that the set has already is not run again with another one: such runs
# need an OUT of their own.
#
# RETRIES=task8: the long transactions wait before a retry as task 8's do
# (cross.py's --task8-retries); such runs need an OUT of their own too.
#
# usage: final-report/scripts/eval-tpcc-run.sh pg|2pl|occ POINT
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
SCRIPTS=$(cd "$(dirname "$0")" && pwd) || exit 1
HERE=$(cd "$SCRIPTS/../../agent-tpcc/openai_agents" && pwd) || exit 1
cd "$HERE/.." || exit 1
CALIBRATION=${CALIBRATION:-$HERE/../results/eval-calibration-gpt-4o/tpcc-replay.json}
SKEWNESS=${SKEWNESS:-1.5}
case "$SKEWNESS" in 0 | 0.0) SK= ;; *) SK=-s$SKEWNESS ;; esac
COMMON=(--skewness "$SKEWNESS" --deadline "${DEADLINE:-100}" --max-inflight 48 --seed "$SEED"
        --sampled-latency "$CALIBRATION" --skip-done)
case "${RETRIES:-}" in
  '') ;;
  task8) COMMON+=(--task8-retries); [ -n "${OUT:-}" ] || { echo "RETRIES=task8 needs OUT" >&2; exit 1; } ;;
  *) echo "RETRIES: task8 or unset, not $RETRIES" >&2; exit 1 ;;
esac
# E3's own: task 8's rule for its requests (until the deadline) and no wait for a turn in the client.
E3=(--max-inflight 512 --clients "${E3_CLIENTS:-1}" --retry-to-deadline)
# E10's: the same rule; its 16 a minute never have 48 in flight (at most 27 arrive in 100 s).
E10=(--retry-to-deadline)
# E3's window at N a minute: max(2N, 10) requests, so 2 minutes but at least 10 requests (2026-12-20).
seconds_of() { local n=${1%/min} r; r=$(( 2 * n > 10 ? 2 * n : 10 )); echo $(( r * 60 / n )); }
note() { echo "$(date -u +%FT%TZ) $*"; }
case "$POINT" in
  e3) EXPERIMENT=e3 ;;
  e3-w[0-9]*)
    EXPERIMENT=e3w; W=${POINT#e3-w}
    case "$W" in ''|*[!0-9]*) echo "$USAGE" >&2; exit 1 ;; esac
    export CROSS_WAREHOUSES=$W ;;
  ablation)
    EXPERIMENT=ablation
    [ "$SET" = pg ] || { echo "the ablation runs on pg" >&2; exit 1; }
    export CROSS_WAREHOUSES=8 ;;
  e10-A1) EXPERIMENT=e10; RATES=("4/min" 100) ;;
  e10-A2) EXPERIMENT=e10; RATES=("4/min" 200) ;;
  e10-A3) EXPERIMENT=e10; RATES=("4/min" 300) ;;
  e10-T1) EXPERIMENT=e10; RATES=("2/min" 200) ;;
  e10-T3) EXPERIMENT=e10; RATES=("6/min" 200) ;;
  e10-T4) EXPERIMENT=e10; RATES=("8/min" 200) ;;
  e10-T5) EXPERIMENT=e10; RATES=("12/min" 200) ;;
  e10-T6) EXPERIMENT=e10; RATES=("16/min" 200) ;;
  e10-T7) EXPERIMENT=e10-high; RATES=("32/min" 200); E10+=(--max-inflight 512) ;;
  e10-T8) EXPERIMENT=e10-high; RATES=("64/min" 200); E10+=(--max-inflight 512) ;;
  e10-seven-[0-9]*-[0-9]*)
    EXPERIMENT=e10-seven; R=${POINT#e10-seven-}; O=${R#*-}; R=${R%%-*}
    case "$R$O" in *[!0-9]*) echo "$USAGE" >&2; exit 1 ;; esac
    RATES=("$R/min" "$O"); E10+=(--max-inflight 512) ;;
  e10-agents) EXPERIMENT=e10-agents ;;
  e10-oltp) EXPERIMENT=e10-oltp ;;
  e10-oltp-limit) EXPERIMENT=e10-oltp-limit ;;
  *) echo "$USAGE" >&2; exit 1 ;;
esac
if [ "$EXPERIMENT" = e3w ]; then OUT=${OUT:-$HERE/../results/eval-e3-w$W$SK-$SET-r$REP}
elif [ "$EXPERIMENT" = ablation ]; then OUT=${OUT:-$HERE/../results/eval-ablation-tpcc-s$SKEWNESS-$SET-r$REP}
elif [ "$EXPERIMENT" = e10-oltp ] || [ "$EXPERIMENT" = e10-oltp-limit ]; then OUT=${OUT:-$HERE/../results/eval-$EXPERIMENT-$SET-r$REP}
else OUT=${OUT:-$HERE/../results/eval-$EXPERIMENT$SK-$SET-r$REP}; fi
if [ "$SET" = pg ]; then CONTAINER=${DB_CONTAINER:-}; else CONTAINER=${MSSQL_DB_CONTAINER:-}; fi
"$SCRIPTS/eval-environment.sh" "$OUT.environment.json" "$CONTAINER"
# One client process holds a database connection and a socket to the model per request in flight (512 in E3): a
# soft open-file limit of 1024 can run out, so raise it to the hard limit, at most 65536.
hard=$(ulimit -Hn)
ulimit -n $([ "$hard" = unlimited ] || [ "$hard" -gt 65536 ] && echo 65536 || echo "$hard")
start=$(date +%s)
case "$EXPERIMENT" in
  e3)
    # E3_RATES: other rates than Figure 6's six; one invocation a rate, its own window.
    read -r -a RATES <<< "${E3_RATES:-4/min 8/min 16/min 32/min 64/min 128/min}"
    for method in $METHODS; do
      for rate in "${RATES[@]}"; do
        $PY "$HERE/cross.py" agents "$method" "$rate" --seconds "$(seconds_of "$rate")" "${COMMON[@]}" "${E3[@]}" \
          --out "$OUT" || exit 1
      done
    done ;;
  e3w)
    # One rate, E3's window: the warehouses (CROSS_WAREHOUSES) are the point.
    rate=${E3_W_RATE:-64/min}
    for method in $METHODS; do
      $PY "$HERE/cross.py" agents "$method" "$rate" --seconds "$(seconds_of "$rate")" "${COMMON[@]}" "${E3[@]}" \
        --out "$OUT" || exit 1
    done ;;
  ablation)
    rate=${E3_W_RATE:-64/min}
    for bar in ${BARS:-ssi base repair reduction full}; do
      case "$bar" in
        ssi) method=postgres early= ;;
        base) method=dory early=off ;;
        repair) method=dory early=repair ;;
        reduction) method=dory-c2 early=off ;;
        full) method=dory-c2 early=repair ;;
        *) echo "BARS: ssi, base, repair, reduction or full, not $bar" >&2; exit 1 ;;
      esac
      $PY "$HERE/cross.py" agents "$method" "$rate" ${early:+--early-validation "$early"} \
        --seconds "$(seconds_of "$rate")" "${COMMON[@]}" "${E3[@]}" --out "$OUT" || exit 1
    done ;;
  e10-agents)
    # One invocation a rate, each with E3's window.
    for method in $METHODS; do
      for rate in 2/min 4/min 6/min; do
        $PY "$HERE/cross.py" agents "$method" "$rate" --seconds "$(seconds_of "$rate")" "${COMMON[@]}" "${E10[@]}" \
          --out "$OUT" || exit 1
      done
    done ;;
  e10 | e10-high | e10-seven)
    # Both loads for E3's window of the agent's rate; without OLTP transactions, the requests alone.
    if [ "${RATES[1]}" = 0 ]; then
      for method in $METHODS; do
        $PY "$HERE/cross.py" agents "$method" "${RATES[0]}" --seconds "$(seconds_of "${RATES[0]}")" "${COMMON[@]}" "${E10[@]}" \
          --out "$OUT" || exit 1
      done
    else
      # shellcheck disable=SC2086
      $PY "$HERE/cross.py" point "${RATES[@]}" $METHODS --seconds "$(seconds_of "${RATES[0]}")" "${COMMON[@]}" "${E10[@]}" \
        --out "$OUT" || exit 1
    fi ;;
  e10-oltp-limit)
    case "$SET" in pg) RATES="500 600 800 1000 1200 1400 1600 2000" ;; 2pl) RATES="350 400 500" ;; occ) RATES="500 600 800 1000" ;; esac
    # shellcheck disable=SC2086
    $PY "$HERE/cross.py" oltp ${OLTP_RATES:-$RATES} --database "$SET" --seconds 60 --skip-done --out "$OUT" || exit 1 ;;
  e10-oltp)
    $PY "$HERE/cross.py" oltp 100 200 300 400 --database "$SET" --seconds 150 --skip-done --out "$OUT" || exit 1 ;;
esac
note "$SET $POINT r$REP seed $SEED warehouses $CROSS_WAREHOUSES skewness $SKEWNESS: exit=$? seconds=$(( $(date +%s) - start ))"
