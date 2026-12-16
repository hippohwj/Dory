#!/bin/sh
# The TPC-C cross as this directory was made (run from agent-tpcc/ with the agent's environment: PY, PG*
# variables, go-tpc-open on PATH; DB_CONTAINER names the database's Docker container; the template database
# made first with `cross.py template`). The agent's rates are per second here: 0.1, 0.25 and 0.5 are 6, 15 and
# 30 requests a minute. The first A-line ran at OLTP 900, 1300 and 1600 too; the A-line was then moved to
# 200-1400 (centre and T-line at 800), and plot_cross.py leaves the other rates out. Last, each load alone.
set -u
OUT=openai_agents/results/cross-${1:-$(date -u +%Y%m%dT%H%M%SZ)}
for p in "0.25 900" "0.25 200" "0.25 500" "0.25 1300" "0.25 1600" \
         "0.25 800" "0.25 1100" "0.25 1400" "0.1 800" "0.5 800"; do
    $PY -u openai_agents/cross.py point $p --out $OUT
done
$PY -u openai_agents/cross.py oltp 200 500 800 1100 1400 --seconds 300 --out $OUT
for m in nocc postgres dory dory-c2; do $PY -u openai_agents/cross.py agents $m 0.1 --out $OUT; done
$PY -u openai_agents/cross.py agents postgres 0.5 --out $OUT
# The centre then moved to 6 requests a minute (A-line at 6, T-line 3, 6, 12 at 800): the agent alone at 3 and 12,
# and the A-line's first two runs at OLTP 200 (nocc, postgres) before that plan was dropped.
for m in nocc postgres dory dory-c2; do $PY -u openai_agents/cross.py agents $m 0.05 0.2 --out $OUT; done
$PY -u openai_agents/cross.py point 0.1 200 nocc postgres --out $OUT
# Last, task 8's agent rates: T-line 2, 4, 6 a minute at OLTP 800, A-line 4 a minute at 200-1400 ((6, 800) above).
R2=0.0333333333 R4=0.0666666667
for m in nocc postgres dory dory-c2; do $PY -u openai_agents/cross.py agents $m $R2 $R4 --out $OUT; done
for p in "$R4 200" "$R4 500" "$R4 800" "$R4 1100" "$R4 1400" "$R2 800"; do
    $PY -u openai_agents/cross.py point $p --out $OUT
done
$PY openai_agents/cross.py summarize $OUT
$PY openai_agents/plot_cross.py $OUT
$PY openai_agents/plot_cross.py $OUT --agents 2,4,6 --figures figures-a4
