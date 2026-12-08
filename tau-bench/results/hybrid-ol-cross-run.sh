#!/bin/bash
# hybrid-ol, the hybrid at fixed rates: one point of the stage hybrid-ol-cross
# in one of three databases. Both loads are open loop: the booking requests
# arrive at a fixed rate beside OLTP transactions that arrive at a fixed rate
# (hotspot:0.8, so four of five requests, and so four of five transactions,
# want one date; d 5 s, so a request takes 20 s without conflicts; a 100 s
# deadline; commits that do not wait for the log's flush; seed 0). A run takes
# 5 minutes of arrivals, all of them measured (no warm-up); then nothing more
# arrives and the requests still under way end, at most the deadline later.
# The database server may use all the machine's processors (CPUS=1 limits it
# to one, as results/hybrid-ol-oltp-rate-run.sh and
# results/hybrid-ol-agents-rate-run.sh do, and as the sets without cpu<N> in
# their names were run).
#
# The points, a cross of five (A2 is the centre, on both lines):
#
#   A1  requests 4 a minute, OLTP 500 a second      T1  requests 2 a minute, OLTP 700 a second
#   A2  requests 4 a minute, OLTP 700 a second      T3  requests 6 a minute, OLTP 700 a second
#   A3  requests 4 a minute, OLTP 900 a second
#
# and what each load does alone at the cross's rates:
#
#   agents-2, agents-4, agents-6  the requests alone at 2, 4 and 6 a minute
#   oltp                          the OLTP transactions alone at 500, 700 and
#                                 900 a second, 300 s each
#
# The sets, and the lines they give (REP is the repetition's number):
#
#   results/hybrid-ol-cross-rREP-pg               PostgreSQL: Plain (no
#                                                 transaction around the
#                                                 request; the method plain)
#                                                 and Long-SSI (one long
#                                                 transaction; long-ssi)
#   results/hybrid-ol-cross-rREP-mssql-2pl-ulock  SQL Server, the seat rows read
#                                                 under update locks: Long-2PL
#   results/hybrid-ol-cross-rREP-mssql-occ        SQL Server, memory-optimized
#                                                 tables: Long-OCC
#   results/hybrid-ol-cross-rREP-mssql-2pl-ulock-dory
#                                                 SQL Server as for Long-2PL:
#                                                 Dory (the method dory-facts;
#                                                 the set 2pl-dory)
#   results/hybrid-ol-cross-agents-{pg,...}       the requests alone
#   results/hybrid-ol-cross-oltp-{pg,...}         the OLTP transactions alone
#
# HOTSPOT=0.5 (or another share) runs the same with that share of the requests,
# and so of the transactions, wanting the one date, in place of the stage's 0.8;
# its sets are results/hybrid-ol-cross-h0.5-rREP-pg and so on. AGENTS=1 (or
# another whole number) runs the points A1, A2 and A3 with that many requests a
# minute in place of 4; its sets have a1 before rREP
# (results/hybrid-ol-cross-h0.3-a1-rREP-mssql-occ).
# MIX=seat_hold:49.995,price_change:0.01,ops_retime:49.995 runs the OLTP
# transactions with those weights of their kinds (numbers that add up to 100,
# decimals too; a kind not named gets 0) in place of the default 34, 33 and 33;
# its sets have m and the three weights before the rest
# (results/hybrid-ol-cross-m49.995-0.01-49.995-rREP-pg). OLTP=1500 runs a point
# with that many OLTP transactions a second in place of the point's own: a
# multiple of 10, a rate below 10 (OLTP=0.1: one transaction every 10 s), or 0
# for no OLTP transaction at all; its sets have o1500 before rREP
# (results/hybrid-ol-cross-o1500-rREP-mssql-2pl-ulock). MODEL_SECONDS=3 runs
# with model calls that take 3 s in place of the stage's 5 (d; a request then
# takes 12 s without conflicts); its sets have d3 after the mix
# (results/hybrid-ol-cross-m50-0-50-d3-rREP-mssql-2pl-ulock). PROCEDURES=1 (the
# set occ only, with a MIX of seat_hold and ops_retime) runs the OLTP
# transactions as natively compiled procedures, one call each, in place of
# the hybrid's statements; its sets have proc before the processors and the
# point (results/hybrid-ol-cross-m50-0-50-d3-proc-cpu8-o1200-r1-mssql-occ).
# FACTS=1 (the sets pg, 2pl and occ) runs the long transaction with a prompt
# cache and dory-facts' facts, the method long-ssi-facts, through
# premise_bench.task8_long_cache_compare in place of the runner; its sets end
# in -facts (results/hybrid-ol-cross-m50-0-50-d3-cpu8-o700-r1-mssql-occ-facts),
# and the lines are Long-SSI-prompt-cache, Long-2PL-prompt-cache and
# Long-OCC-prompt-cache.
#
# Run it from tau-bench/, once a point and set: pg with the environment of the
# README's "Running Task 8" section, 2pl, occ and 2pl-dory with that of "Run on
# SQL Server" too (TASK8_DATABASE_URL; the script sets TASK8_MSSQL_UPDATE_LOCKS=1
# or TASK8_MSSQL_TABLES=memory itself). Give each set a business database of
# its own with TASK8_DATABASE. A set's directory takes its points one after
# the other: a run that is already there is kept.
#
# DB_CONTAINER names the Docker container the set's database server runs in.
# The script limits it to CPUS processors (default: all the machine's) with `docker update
# --cpus` before the run and gives it all the machine's processors again
# afterwards: Docker cannot take such a limit away from a running container,
# so the container keeps a limit of as many processors as the machine has.
# With KEEP_CPUS=1 the script leaves the limit as it finds it (for two sets
# whose servers share a container, or run at the same time).
#
# The runner's output goes to OUT.runner.log (not committed).
# plots/task8/plot_task8_hybrid_ol_cross.py draws the figures and writes the
# table of the runs from the directories.
#
# usage: DB_CONTAINER=NAME results/hybrid-ol-cross-run.sh pg|2pl|occ|2pl-dory POINT [OUT]
#   POINT    A1, A2, A3, T1, T3, agents-2, agents-4, agents-6 or oltp
#   OUT      default as above
#   REP      the repetition's number (default 1)
#   HOTSPOT  the share that wants the one date (default: the stage's, 0.8)
#   AGENTS   the requests a minute of A1, A2 and A3 (default 4)
#   MIX      the weights of the OLTP transactions' kinds (default 34, 33 and 33)
#   OLTP     the OLTP transactions a second, in place of the point's (500, 700 or 900)
#   MODEL_SECONDS  the seconds a model call takes (default: the stage's, 5)
#   PROCEDURES  1: the OLTP transactions as natively compiled procedures (occ only)
#   FACTS    1: the method long-ssi-facts (pg, 2pl and occ; sets end in -facts)
#   METHODS  the methods to run (default: the stage's on PostgreSQL, long-ssi on
#            SQL Server, dory-facts in the set 2pl-dory, long-ssi-facts with FACTS)
#   CPUS     the processors the database server may use (default: all the
#            machine's; with KEEP_CPUS=1, the container's limit as it is). A set
#            run with another number than 1 has cpu<N> before the point in its
#            name (results/hybrid-ol-cross-m50-0-50-d3-cpu8-o1400-r1-mssql-occ)
PY=${PY:-uv run python}
USAGE="usage: DB_CONTAINER=NAME $0 pg|2pl|occ|2pl-dory POINT [OUT]"
case "${1:?$USAGE}" in
  pg) NAME=pg ;;
  2pl) NAME=mssql-2pl-ulock; METHODS=${METHODS:-long-ssi}; export TASK8_MSSQL_UPDATE_LOCKS=1 ;;
  occ) NAME=mssql-occ; METHODS=${METHODS:-long-ssi}; export TASK8_MSSQL_TABLES=memory ;;
  2pl-dory) NAME=mssql-2pl-ulock-dory; METHODS=${METHODS:-dory-facts}; export TASK8_MSSQL_UPDATE_LOCKS=1 ;;
  *) echo "$USAGE" >&2; exit 1 ;;
esac
case "$NAME ${TASK8_DATABASE_URL:-}" in
  "pg mssql"*) echo "pg runs on PostgreSQL: unset TASK8_DATABASE_URL" >&2; exit 1 ;;
  "pg "* | *" mssql"*) ;;
  *) echo "$1 runs on SQL Server: set TASK8_DATABASE_URL" >&2; exit 1 ;;
esac
: "${DB_CONTAINER:?$USAGE}"
# The long transaction with a prompt cache and the facts: its own runner module, and -facts after the set's name.
RUNNER=premise_bench.task8_hybrid_ol_compare
if [ -n "${FACTS:-}" ] && [ "$FACTS" != 0 ]; then
  case "$NAME" in pg | mssql-2pl-ulock | mssql-occ) ;; *) echo "FACTS: the sets pg, 2pl and occ only" >&2; exit 1 ;; esac
  RUNNER=premise_bench.task8_long_cache_compare
  NAME=$NAME-facts
  METHODS=long-ssi-facts
fi
# The requests a minute are workers x 5 requests over 5 minutes: 2, 4 and 6 workers at 2, 4 and 6.
TWO="--workers 2 --arrival-rate 0.03333333333333333"
FOUR="--workers 4 --arrival-rate 0.06666666666666667"
SIX="--workers 6 --arrival-rate 0.1"
SKEW=
if [ -n "${HOTSPOT:-}" ] && [ "$HOTSPOT" != 0.8 ]; then SKEW="--policies hotspot:$HOTSPOT"; fi
# The A-line's requests a minute: AGENTS workers, each with 5 requests over the 5 minutes.
A_LINE=$FOUR
OF_AGENTS=
if [ -n "${AGENTS:-}" ] && [ "$AGENTS" != 4 ]; then
  A_LINE="--workers $AGENTS --arrival-rate $(awk -v n="$AGENTS" 'BEGIN { printf "%.17g", n / 60 }')"
  OF_AGENTS=a$AGENTS-
fi
# The OLTP mix's weights in the set's name, in the order seat_hold, price_change, ops_retime.
OF_MIX=
if [ -n "${MIX:-}" ]; then
  OF_MIX=m$(awk -v mix="$MIX" 'BEGIN {
    n = split(mix, items, ",")
    weight["seat_hold"] = weight["price_change"] = weight["ops_retime"] = 0
    for (i = 1; i <= n; i++) { split(items[i], pair, ":"); weight[pair[1]] = pair[2] }
    printf "%s-%s-%s", weight["seat_hold"], weight["price_change"], weight["ops_retime"]
  }')-
fi
COMMAND=run
SET=r${REP:-1}
case "${2:?$USAGE}" in
  A1) POINT="$A_LINE --oltp-streams 50"; SET=$OF_AGENTS$SET ;;
  A2) POINT="$A_LINE --oltp-streams 70"; SET=$OF_AGENTS$SET ;;
  A3) POINT="$A_LINE --oltp-streams 90"; SET=$OF_AGENTS$SET ;;
  T1) POINT="$TWO --oltp-streams 70" ;;
  T3) POINT="$SIX --oltp-streams 70" ;;
  agents-2) POINT="$TWO --oltp-streams 0"; SET=agents ;;
  agents-4) POINT="$FOUR --oltp-streams 0"; SET=agents ;;
  agents-6) POINT="$SIX --oltp-streams 0"; SET=agents ;;
  oltp) COMMAND=oltp; POINT="--oltp-durability relaxed --seconds 300"; SET=oltp; METHODS= ;;
  *) echo "$USAGE" >&2; exit 1 ;;
esac
# Another OLTP rate: a stream sends one transaction every 0.1 s, so a tenth as many streams as transactions a
# second; below 10 a second one stream sends them, one every 1 / OLTP seconds; 0 is a run without them.
if [ -n "${OLTP:-}" ]; then
  case "$2" in A1 | A2 | A3 | T1 | T3) ;; *) echo "OLTP: at a point of the cross only" >&2; exit 1 ;; esac
  STREAMS=$(awk -v rate="$OLTP" 'BEGIN {
    if (rate !~ /^[0-9]+(\.[0-9]+)?$/) exit
    if (rate + 0 == 0) printf "--oltp-streams 0"
    else if (rate < 10) printf "--oltp-streams 1 --oltp-think %.17g", 1 / rate
    else if (rate % 10 == 0) printf "--oltp-streams %d", rate / 10
  }')
  if [ -z "$STREAMS" ]; then echo "OLTP: 0, a rate below 10, or a multiple of 10" >&2; exit 1; fi
  POINT="${POINT%--oltp-streams *}$STREAMS"
  SET=o$OLTP-$SET
fi
# The seconds a model call takes, in place of the stage's 5.
OF_D=
if [ -n "${MODEL_SECONDS:-}" ] && [ "$MODEL_SECONDS" != 5 ]; then OF_D=d$MODEL_SECONDS-; fi
# The OLTP transactions as natively compiled procedures, on the memory-optimized tables only.
OF_PROCS=
if [ -n "${PROCEDURES:-}" ] && [ "$PROCEDURES" != 0 ]; then
  if [ "${NAME%-facts}" != mssql-occ ]; then echo "PROCEDURES: the set occ only (memory-optimized tables)" >&2; exit 1; fi
  OF_PROCS=proc-
fi
# The processors the database server may use, and so the set's name.
if [ -z "${CPUS:-}" ]; then
  if [ -n "${KEEP_CPUS:-}" ]; then
    NANO=$(docker inspect -f '{{.HostConfig.NanoCpus}}' "$DB_CONTAINER") || exit 1
    CPUS=$(awk -v n="$NANO" -v all="$(nproc)" 'BEGIN { c = n / 1e9; if (c <= 0) c = all; printf "%g", c }')
  else
    CPUS=$(nproc)
  fi
fi
OF_CPUS=
if [ "$CPUS" != 1 ]; then OF_CPUS=cpu$CPUS-; fi
OUT=${3:-results/hybrid-ol-cross-${SKEW:+h$HOTSPOT-}$OF_MIX$OF_D$OF_PROCS$OF_CPUS$SET-$NAME}

if [ -z "${KEEP_CPUS:-}" ]; then
  trap 'docker update --cpus "$(nproc)" "$DB_CONTAINER" > /dev/null' EXIT
  docker update --cpus "$CPUS" "$DB_CONTAINER" > /dev/null || exit 1
fi
start=$(date +%s)
$PY -m $RUNNER $COMMAND --stage hybrid-ol-cross $SKEW $POINT ${MIX:+--oltp-mix $MIX} \
  ${OF_D:+--reasoning-seconds $MODEL_SECONDS} ${OF_PROCS:+--oltp-procedures} \
  ${METHODS:+--methods $METHODS} $([ -e "$OUT" ] && echo --resume) --output $OUT >> $OUT.runner.log 2>&1
echo "$2 ${METHODS:-} exit=$? seconds=$(( $(date +%s) - start )) cpus=$CPUS $(date -u +%FT%TZ)"
