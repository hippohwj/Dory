#!/bin/bash
# hybrid-ol, the OLTP transactions alone at a rising arrival rate: the stage
# hybrid-ol-oltp-rate (no request; hotspot:0.8, so four of five transactions
# want one row; open loop, one run whose arrival rate rises from 150 to 3600
# transactions a second, by 150 every 10 s; commits that do not wait for the
# log's flush; seed 0) in one of three databases, the database server limited
# to one processor meanwhile. The sets made with it, and the lines they give:
#
#   results/hybrid-ol-oltp-rate-pg               PostgreSQL (SSI)
#   results/hybrid-ol-oltp-rate-mssql-2pl-ulock  SQL Server, the seat rows read
#                                                under update locks (2PL)
#   results/hybrid-ol-oltp-rate-mssql-occ        SQL Server, memory-optimized
#                                                tables (OCC)
#
# Run it from tau-bench/, once a set and one set at a time (the client is one
# process, and the sets would share its processor): pg with the environment
# of the README's "Running Task 8" section, 2pl and occ with that of "Run on
# SQL Server" too (TASK8_DATABASE_URL; the script sets
# TASK8_MSSQL_UPDATE_LOCKS=1 or TASK8_MSSQL_TABLES=memory itself). Give each
# set a business database of its own with TASK8_DATABASE.
#
# DB_CONTAINER names the Docker container the set's database server runs in.
# The script limits it to CPUS processors (default 1) with `docker update
# --cpus` before the run and gives it all the machine's processors again
# afterwards: Docker cannot take such a limit away from a running container,
# so the container keeps a limit of as many processors as the machine has.
# The client runs beside the server, on the other processors.
#
# The runner's output goes to OUT.runner.log (not committed).
# plots/task8/plot_task8_hybrid_ol_oltp_rate.py draws the figure from the
# three directories.
#
# usage: DB_CONTAINER=NAME results/hybrid-ol-oltp-rate-run.sh pg|2pl|occ [OUT]
#   OUT   default results/hybrid-ol-oltp-rate-{pg,mssql-2pl-ulock,mssql-occ}
#   CPUS  the processors the database server may use (default 1)
PY=${PY:-uv run python}
USAGE="usage: DB_CONTAINER=NAME $0 pg|2pl|occ [OUT]"
case "${1:?$USAGE}" in
  pg) NAME=pg ;;
  2pl) NAME=mssql-2pl-ulock; export TASK8_MSSQL_UPDATE_LOCKS=1 ;;
  occ) NAME=mssql-occ; export TASK8_MSSQL_TABLES=memory ;;
  *) echo "$USAGE" >&2; exit 1 ;;
esac
case "$NAME ${TASK8_DATABASE_URL:-}" in
  "pg mssql"*) echo "pg runs on PostgreSQL: unset TASK8_DATABASE_URL" >&2; exit 1 ;;
  "pg "* | *" mssql"*) ;;
  *) echo "$1 runs on SQL Server: set TASK8_DATABASE_URL" >&2; exit 1 ;;
esac
: "${DB_CONTAINER:?$USAGE}"
OUT=${2:-results/hybrid-ol-oltp-rate-$NAME}
[ -e "$OUT" ] && { echo "$OUT exists: move it away, or give another OUT" >&2; exit 1; }

trap 'docker update --cpus "$(nproc)" "$DB_CONTAINER" > /dev/null' EXIT
docker update --cpus "${CPUS:-1}" "$DB_CONTAINER" > /dev/null || exit 1
start=$(date +%s)
$PY -m premise_bench.task8_hybrid_ol_compare oltp --stage hybrid-ol-oltp-rate --output $OUT >> $OUT.runner.log 2>&1
echo "oltp exit=$? seconds=$(( $(date +%s) - start )) cpus=${CPUS:-1} $(date -u +%FT%TZ)"
