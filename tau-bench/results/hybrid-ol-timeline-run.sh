#!/bin/bash
# hybrid-ol over time, the four lines without Dory: the stage
# hybrid-ol-timeline (the OLTP transactions open loop from the release, 4
# streams that each send one every 0.25 s; 160 requests at 0.5 a second from
# 60 s on; hotspot:0, d = 5 s, a request deadline of 300 s, seed 0, the
# scripted model)
# in one of three databases. First the OLTP transactions alone for 380 s (the
# oltp command), then one run a method, into the same directory. The sets made
# with it, and the lines they give:
#
#   results/hybrid-ol-timeline-pg               PostgreSQL: plain (Plain) and
#                                               long-ssi (Long-SSI)
#   results/hybrid-ol-timeline-mssql-2pl-ulock  SQL Server, the seat rows read
#                                               under update locks: long-ssi
#                                               (Long-2PL)
#   results/hybrid-ol-timeline-mssql-occ        SQL Server, memory-optimized
#                                               tables: long-ssi (Long-OCC)
#
# Run it from tau-bench/, once a set: pg with the environment of the README's
# "Running Task 8" section, 2pl and occ with that of "Run on SQL Server" too
# (TASK8_DATABASE_URL; the script sets TASK8_MSSQL_UPDATE_LOCKS=1 or
# TASK8_MSSQL_TABLES=memory itself). Give each set a business database of its
# own with TASK8_DATABASE. The sets ran on one machine, PostgreSQL's beside
# SQL Server's and the two SQL Server sets one after the other.
#
# The runner's output goes to OUT.runner.log (not committed).
# plots/task8/plot_task8_hybrid_ol_timeline.py draws the figure from the three
# directories.
#
# usage: results/hybrid-ol-timeline-run.sh pg|2pl|occ [OUT]
#   OUT  default results/hybrid-ol-timeline-{pg,mssql-2pl-ulock,mssql-occ}
PY=${PY:-uv run python}
USAGE="usage: $0 pg|2pl|occ [OUT]"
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
OUT=${2:-results/hybrid-ol-timeline-$NAME}
[ -e "$OUT" ] && { echo "$OUT exists: move it away, or give another OUT" >&2; exit 1; }

step() {
  start=$(date +%s)
  $PY -m premise_bench.task8_hybrid_ol_compare "$@" --stage hybrid-ol-timeline --output $OUT >> $OUT.runner.log 2>&1
  echo "$1 exit=$? seconds=$(( $(date +%s) - start )) $(date -u +%FT%TZ)"
}
step oltp
step run ${METHODS:+--methods $METHODS}
