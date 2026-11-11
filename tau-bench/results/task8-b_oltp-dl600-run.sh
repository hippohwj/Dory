#!/bin/bash
# Task 8 with b_oltp at think 15 s, r = 1 and the b_oltp stages' 600 s
# request deadline: the 13 cases of task8-b_oltp-k15-run.sh, every method at
# each (long-ssi at cases 11 and 12 too), into
# results/task8-b_oltp-dl600-{private,hotspot,skew}. Run it from tau-bench/
# with the environment of the README's "Running Task 8" section. Each stage
# is one task8_compare invocation (--resume continues a stopped one), with
# SIRead locks sampled beside it (locks.jsonl; not committed).
#
# usage: results/task8-b_oltp-dl600-run.sh [OUT_ROOT]   (default: results)
PY=${PY:-uv run python}
R=${1:-results}

for stage in private hotspot skew; do
  OUT=$R/task8-b_oltp-dl600-$stage
  mkdir -p $OUT
  $PY -m premise_bench.task8_locks sample --output $OUT/locks.jsonl --interval 1 > $R/dl600-$stage.locks.log 2>&1 &
  SAMPLER=$!
  start=$(date +%s)
  echo "stage $stage start $(date -u +%FT%TZ)"
  $PY -m premise_bench.task8_compare run --stage b_oltp-$stage --b-oltp-ratio 1 --resume --output $OUT \
    > $R/dl600-$stage.runner.log 2>&1
  code=$?
  kill $SAMPLER; wait $SAMPLER 2>/dev/null
  echo "stage $stage exit=$code seconds=$(( $(date +%s) - start )) $(date -u +%FT%TZ)"
done
echo "all done $(date -u +%FT%TZ)"
