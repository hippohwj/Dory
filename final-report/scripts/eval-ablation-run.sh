#!/bin/bash
# Figure 8's ablation (E7 of the Section 7 runs): Long-SSI, Dory's protocol, and
# Dory's optimizations, each alone and both, on the ReAct agent of task 8's
# history family (K = 7), the search 2, 4, 6 or 8 model calls before the end
# (premise_bench.task8_openai_agents_ablation_compare, which describes the
# lines, the settings, the order and the checks). PostgreSQL only; every model
# call is an LLM replay (HISTORY_CALIBRATION, by default
# results/eval-calibration-gpt-4o/history-from-task8.json), no model is called.
#
# The stages (STAGE):
#
#   sweep   eval-ablation: the figure's 60 runs, with --lines ssi,base,repair,pushdown,early
#           --arrivals-per-min 5 (a task every 12 s; without it 16 workers begin at once)
#   smoke   eval-ablation-smoke: 10 short runs, to check a machine
#
# Further arguments go to the runner (--lines, --positions, --seeds,
# --arrivals-per-min). It runs
# in tau-bench/ (paths below are relative to it), wherever it is called from,
# with the environment of tau-bench's README, "Running Task 8"
# (config/environment.example.sh). The output directory, results/eval-ablation-pg (smoke:
# results/eval-ablation-smoke-pg), keeps the runs already in it (--resume); the
# runner's output goes to <directory>.runner.log (not committed), and
# <directory>.environment.json records the machine (VM_TYPE, processors,
# memory) and the limits of the database's container (DB_CONTAINER).
#
# usage: final-report/scripts/eval-ablation-run.sh sweep|smoke [RUNNER ARGUMENTS]
SCRIPTS=$(cd "$(dirname "$0")" && pwd) || exit 1
cd "$SCRIPTS/../../tau-bench" || exit 1
PY=${PY:-uv run python}
USAGE="usage: $0 sweep|smoke [RUNNER ARGUMENTS]"
case "${1:-}" in
  sweep) STAGE=eval-ablation ;;
  smoke) STAGE=eval-ablation-smoke ;;
  *) echo "$USAGE" >&2; exit 1 ;;
esac
shift
if [ -n "${TASK8_DATABASE_URL:-}" ]; then
  echo "the ablation runs on PostgreSQL: unset TASK8_DATABASE_URL" >&2
  exit 1
fi
OUT=${OUT:-results/$STAGE-pg}
CALIBRATION=${HISTORY_CALIBRATION:-results/eval-calibration-gpt-4o/history-from-task8.json}
"$SCRIPTS/eval-environment.sh" "$OUT.environment.json" "${DB_CONTAINER:-}"
start=$(date +%s)
$PY -m premise_bench.task8_openai_agents_ablation_compare run --stage "$STAGE" \
  --sampled-latency "$CALIBRATION" --output "$OUT" $([ -e "$OUT" ] && echo --resume) "$@" \
  >> "$OUT.runner.log" 2>&1 < /dev/null
code=$?
echo "$STAGE exit=$code seconds=$(( $(date +%s) - start )) $(date -u +%FT%TZ)"
exit $code
