#!/bin/bash
# hybrid-ol, the hybrid at fixed rates: one point of the stage hybrid-ol-cross
# in one of three databases. Both loads are open loop: the booking requests
# arrive at a fixed rate beside OLTP transactions that arrive at a fixed rate
# (hotspot:0.8, so four of five requests, and so four of five transactions,
# want one date; d 5 s, so a request takes 20 s without conflicts; a 300 s
# deadline; commits that do not wait for the log's flush; seed 0). A run takes
# 12 minutes of arrivals, the first 2 the warm-up and the next 10 measured;
# then nothing more arrives and the requests still under way end, at most the
# deadline later. The database server is limited to one processor meanwhile,
# as in results/hybrid-ol-oltp-rate-run.sh and
# results/hybrid-ol-agents-rate-run.sh.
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
#   results/hybrid-ol-cross-agents-{pg,...}       the requests alone
#   results/hybrid-ol-cross-oltp-{pg,...}         the OLTP transactions alone
#
# Run it from tau-bench/, once a point and set: pg with the environment of the
# README's "Running Task 8" section, 2pl and occ with that of "Run on SQL
# Server" too (TASK8_DATABASE_URL; the script sets TASK8_MSSQL_UPDATE_LOCKS=1
# or TASK8_MSSQL_TABLES=memory itself). Give each set a business database of
# its own with TASK8_DATABASE. A set's directory takes its points one after
# the other: a run that is already there is kept.
#
# DB_CONTAINER names the Docker container the set's database server runs in.
# The script limits it to CPUS processors (default 1) with `docker update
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
# usage: DB_CONTAINER=NAME results/hybrid-ol-cross-run.sh pg|2pl|occ POINT [OUT]
#   POINT    A1, A2, A3, T1, T3, agents-2, agents-4, agents-6 or oltp
#   OUT      default as above
#   REP      the repetition's number (default 1)
#   METHODS  the methods to run (default: the stage's on PostgreSQL, long-ssi on
#            SQL Server)
#   CPUS     the processors the database server may use (default 1)
PY=${PY:-uv run python}
USAGE="usage: DB_CONTAINER=NAME $0 pg|2pl|occ POINT [OUT]"
case "${1:?$USAGE}" in
  pg) NAME=pg ;;
  2pl) NAME=mssql-2pl-ulock; METHODS=${METHODS:-long-ssi}; export TASK8_MSSQL_UPDATE_LOCKS=1 ;;
  occ) NAME=mssql-occ; METHODS=${METHODS:-long-ssi}; export TASK8_MSSQL_TABLES=memory ;;
  *) echo "$USAGE" >&2; exit 1 ;;
esac
case "$NAME ${TASK8_DATABASE_URL:-}" in
  "pg mssql"*) echo "pg runs on PostgreSQL: unset TASK8_DATABASE_URL" >&2; exit 1 ;;
  "pg "* | *" mssql"*) ;;
  *) echo "$1 runs on SQL Server: set TASK8_DATABASE_URL" >&2; exit 1 ;;
esac
: "${DB_CONTAINER:?$USAGE}"
# The requests a minute are workers x 3 requests over 12 minutes: 8, 16 and 24 workers at 2, 4 and 6.
TWO="--workers 8 --arrival-rate 0.03333333333333333"
FOUR="--workers 16 --arrival-rate 0.06666666666666667"
SIX="--workers 24 --arrival-rate 0.1"
COMMAND=run
SET=r${REP:-1}
case "${2:?$USAGE}" in
  A1) POINT="$FOUR --oltp-streams 50" ;;
  A2) POINT="$FOUR --oltp-streams 70" ;;
  A3) POINT="$FOUR --oltp-streams 90" ;;
  T1) POINT="$TWO --oltp-streams 70" ;;
  T3) POINT="$SIX --oltp-streams 70" ;;
  agents-2) POINT="$TWO --oltp-streams 0"; SET=agents ;;
  agents-4) POINT="$FOUR --oltp-streams 0"; SET=agents ;;
  agents-6) POINT="$SIX --oltp-streams 0"; SET=agents ;;
  oltp) COMMAND=oltp; POINT="--oltp-durability relaxed --seconds 300"; SET=oltp; METHODS= ;;
  *) echo "$USAGE" >&2; exit 1 ;;
esac
OUT=${3:-results/hybrid-ol-cross-$SET-$NAME}

if [ -z "${KEEP_CPUS:-}" ]; then
  trap 'docker update --cpus "$(nproc)" "$DB_CONTAINER" > /dev/null' EXIT
  docker update --cpus "${CPUS:-1}" "$DB_CONTAINER" > /dev/null || exit 1
fi
start=$(date +%s)
$PY -m premise_bench.task8_hybrid_ol_compare $COMMAND --stage hybrid-ol-cross $POINT \
  ${METHODS:+--methods $METHODS} $([ -e "$OUT" ] && echo --resume) --output $OUT >> $OUT.runner.log 2>&1
echo "$2 ${METHODS:-} exit=$? seconds=$(( $(date +%s) - start )) cpus=${CPUS:-1} $(date -u +%FT%TZ)"
