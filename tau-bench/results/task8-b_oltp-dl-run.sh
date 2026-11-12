#!/bin/bash
# Task 8 with b_oltp at think 15 s, r = 1 and a request deadline of DEADLINE
# seconds: the 13 cases of task8-b_oltp-k15-run.sh, every method at each
# (long-ssi at cases 11 and 12 too), into
# results/task8-b_oltp-dl<DEADLINE>-{private,hotspot,skew}. 300 is the b_oltp
# stages' deadline (600 on 2026-11-11). Run it from tau-bench/ with the
# environment of the README's "Running Task 8" section. Each stage is one
# task8_compare invocation (--resume continues a stopped one), with SIRead
# locks sampled beside it (locks.jsonl; not committed).
#
# usage: results/task8-b_oltp-dl-run.sh DEADLINE [OUT_ROOT]   (default: results)
PY=${PY:-uv run python}
D=${1:?usage: $0 DEADLINE [OUT_ROOT]}
R=${2:-results}

for stage in private hotspot skew; do
  OUT=$R/task8-b_oltp-dl$D-$stage
  mkdir -p $OUT
  $PY -m premise_bench.task8_locks sample --output $OUT/locks.jsonl --interval 1 > $R/dl$D-$stage.locks.log 2>&1 &
  SAMPLER=$!
  start=$(date +%s)
  echo "stage $stage start $(date -u +%FT%TZ)"
  $PY -m premise_bench.task8_compare run --stage b_oltp-$stage --b-oltp-ratio 1 --deadline $D --resume --output $OUT \
    > $R/dl$D-$stage.runner.log 2>&1
  code=$?
  kill $SAMPLER; wait $SAMPLER 2>/dev/null
  echo "stage $stage exit=$code seconds=$(( $(date +%s) - start )) $(date -u +%FT%TZ)"
done
echo "all done $(date -u +%FT%TZ)"
