#!/bin/bash
# Task 8 with b_oltp at think 15 s, r = 1: the 13 cases whose results are in
# results/task8-b_oltp-k15-{private,hotspot,skew}. Run it from tau-bench/ with
# the environment of the README's "Running Task 8" section. Each step is one
# task8_compare invocation, resumed into its stage's directory, with SIRead
# locks sampled beside it (locks-<label>.jsonl; not committed).
#
# Order as run: cases 1-6 with all four methods, then cases 7-13 in three
# phases, each in order of the hot row's lambda d: A plain + dory-facts,
# B dory, C long-ssi. long-ssi was skipped at cases 11 and 12 (it would have
# been capped by the 5400 s deadline, about 4.5 h each).
#
# These cases ran with a 5400 s deadline, the b_oltp stages' until they
# took 600 s, so every step gives --deadline 5400.
#
# usage: results/task8-b_oltp-k15-run.sh [OUT_ROOT]   (default: results)
PY=${PY:-uv run python}
R=${1:-results}

step() {  # step LABEL METHODS STAGE ARGS...
  label=$1; methods=$2; stage=$3; shift 3
  OUT=$R/task8-b_oltp-k15-$stage
  mkdir -p $OUT
  $PY -m premise_bench.task8_locks sample --output $OUT/locks-$label.jsonl --interval 1 > $R/k15-$label.locks.log 2>&1 &
  SAMPLER=$!
  start=$(date +%s)
  echo "case $label start $(date -u +%FT%TZ) b_oltp-$stage $* --methods $methods"
  $PY -m premise_bench.task8_compare run --stage b_oltp-$stage "$@" --methods $methods \
    --b-oltp-ratio 1 --deadline 5400 --resume --output $OUT > $R/k15-$label.runner.log 2>&1
  code=$?
  kill $SAMPLER; wait $SAMPLER 2>/dev/null
  echo "case $label exit=$code seconds=$(( $(date +%s) - start )) $(date -u +%FT%TZ)"
}

ALL=plain,long-ssi,dory,dory-facts
step case1 $ALL private --workers 1
step case2 $ALL private --workers 4
step case3 $ALL private --workers 8
step case4 $ALL skew --policies hotspot:0
step case5 $ALL private --workers 16
step case6 $ALL hotspot --workers 1

points=(
 "7 hotspot --workers 4"
 "8 skew --policies hotspot:0.25"
 "9 hotspot --workers 8"
 "10 skew --policies hotspot:0.5"
 "11 skew --policies hotspot:0.75"
 "12 hotspot --workers 16"
 "13 skew --policies hotspot:0.9"
)
for p in "${points[@]}"; do set -- $p; n=$1; shift; step A$n plain,dory-facts "$@"; done
for p in "${points[@]}"; do set -- $p; n=$1; shift; step B$n dory "$@"; done
for p in "${points[@]}"; do set -- $p; n=$1; shift
  case $n in 11|12) echo "case C$n skipped"; continue;; esac
  step C$n long-ssi "$@"
done
echo "all done $(date -u +%FT%TZ)"
