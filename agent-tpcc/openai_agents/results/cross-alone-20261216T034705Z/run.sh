#!/bin/sh
# Each load of the TPC-C cross alone, as this directory was made (run from agent-tpcc/ with the agent's
# environment: PY, PG* variables, go-tpc-open on PATH; DB_CONTAINER names the database's Docker container).
# The agent's rates are per second here: 0.25, 0.5, 1 and 2 are 15, 30, 60 and 120 requests a minute.
set -u
OUT=openai_agents/results/cross-alone-${1:-$(date -u +%Y%m%dT%H%M%SZ)}
$PY openai_agents/cross.py template
$PY -u openai_agents/cross.py oltp 200 400 800 1200 1600 2000 2400 3200 --out $OUT
for m in nocc dory dory-c2 postgres; do
    $PY -u openai_agents/cross.py agents $m 0.25 0.5 1 2 --stop-when-behind --out $OUT
done
$PY openai_agents/cross.py summarize $OUT
