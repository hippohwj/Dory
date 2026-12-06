#!/bin/bash
# hybrid-ol, the booking requests alone at a rising arrival rate: the stage
# hybrid-ol-agents-rate (no OLTP transaction beside them; hotspot:0.8, so four
# of five requests want one date; open loop, one run whose arrival rate rises
# from 0.05 to 0.4 requests a second, by 0.05 every 80 s: 3 to 24 a minute,
# 144 requests; d 5 s, so a request takes 20 s without conflicts; a 300 s
# deadline; commits that do not wait for the log's flush; seed 0) in one of
# three databases, the database server limited to one processor meanwhile, as
# results/hybrid-ol-oltp-rate-run.sh runs the OLTP transactions alone. The
# sets made with it, and the lines they give:
#
#   results/hybrid-ol-agents-rate-pg               PostgreSQL: Plain (no
#                                                  transaction around the
#                                                  request) and Long-SSI (one
#                                                  long transaction)
#   results/hybrid-ol-agents-rate-mssql-2pl-ulock  SQL Server, the seat rows read
#                                                  under update locks: Long-2PL
#   results/hybrid-ol-agents-rate-mssql-occ        SQL Server, memory-optimized
#                                                  tables: Long-OCC
#
# Run it from tau-bench/, once a set: pg with the environment of the README's
# "Running Task 8" section, 2pl and occ with that of "Run on SQL Server" too
# (TASK8_DATABASE_URL; the script sets TASK8_MSSQL_UPDATE_LOCKS=1 or
# TASK8_MSSQL_TABLES=memory itself). Give each set a business database of its
# own with TASK8_DATABASE. A run lasts its ramp's 640 s and then until its
# last request ends, at most the deadline later.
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
# plots/task8/plot_task8_hybrid_ol_agents_rate.py draws the figure from the
# three directories.
#
# usage: DB_CONTAINER=NAME results/hybrid-ol-agents-rate-run.sh pg|2pl|occ [OUT]
#   OUT   default results/hybrid-ol-agents-rate-{pg,mssql-2pl-ulock,mssql-occ}
#   CPUS  the processors the database server may use (default 1)
PY=${PY:-uv run python}
USAGE="usage: DB_CONTAINER=NAME $0 pg|2pl|occ [OUT]"
METHODS=
case "${1:?$USAGE}" in
  pg) NAME=pg ;;
  2pl) NAME=mssql-2pl-ulock; METHODS=long-ssi; export TASK8_MSSQL_UPDATE_LOCKS=1 ;;
  occ) NAME=mssql-occ; METHODS=long-ssi; export TASK8_MSSQL_TABLES=memory ;;
  *) echo "$USAGE" >&2; exit 1 ;;
esac
case "$NAME ${TASK8_DATABASE_URL:-}" in
  "pg mssql"*) echo "pg runs on PostgreSQL: unset TASK8_DATABASE_URL" >&2; exit 1 ;;
  "pg "* | *" mssql"*) ;;
  *) echo "$1 runs on SQL Server: set TASK8_DATABASE_URL" >&2; exit 1 ;;
esac
: "${DB_CONTAINER:?$USAGE}"
OUT=${2:-results/hybrid-ol-agents-rate-$NAME}
[ -e "$OUT" ] && { echo "$OUT exists: move it away, or give another OUT" >&2; exit 1; }

if [ -z "${KEEP_CPUS:-}" ]; then
  trap 'docker update --cpus "$(nproc)" "$DB_CONTAINER" > /dev/null' EXIT
  docker update --cpus "${CPUS:-1}" "$DB_CONTAINER" > /dev/null || exit 1
fi
start=$(date +%s)
$PY -m premise_bench.task8_hybrid_ol_compare run --stage hybrid-ol-agents-rate ${METHODS:+--methods $METHODS} \
  --output $OUT >> $OUT.runner.log 2>&1
echo "run exit=$? seconds=$(( $(date +%s) - start )) cpus=${CPUS:-1} $(date -u +%FT%TZ)"
