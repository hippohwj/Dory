#!/usr/bin/env bash
# Step 4 of TUTORIAL.md — run a single task end-to-end.
#
# Overridable via env vars:
#   MODEL        (default: gpt-4o-mini-2024-07-18)
#   PROVIDER     (default: openai)
#   ORG_TYPE     (default: b2b)        b2b | b2c | original
#   TASK         (default: handle_time)  see run_tasks.py for valid names
#   MAX_TURNS    (default: 15)
#   INTERACTIVE  (unset = single-turn; set to anything to enable multi-turn)
#   RESULT_DIR   (default: results/smoke_${ORG_TYPE}[_interactive])
#
# Hit Ctrl-C after 5–10 tasks complete; results are checkpointed and
# --reuse_results lets you resume.

set -euo pipefail
cd "$(dirname "$0")/.."

if [ -f .venv/bin/activate ]; then
    # shellcheck disable=SC1091
    source .venv/bin/activate
fi

MODEL="${MODEL:-gpt-4o-mini-2024-07-18}"
PROVIDER="${PROVIDER:-openai}"
ORG_TYPE="${ORG_TYPE:-b2b}"
TASK="${TASK:-handle_time}"
MAX_TURNS="${MAX_TURNS:-15}"
INTERACTIVE="${INTERACTIVE:-}"

if [ -n "$INTERACTIVE" ]; then
    SUFFIX="_interactive"
    INTERACTIVE_FLAG="--interactive"
else
    SUFFIX=""
    INTERACTIVE_FLAG=""
fi

RESULT_DIR="${RESULT_DIR:-results/smoke_${ORG_TYPE}${SUFFIX}}"
mkdir -p "$RESULT_DIR"

echo "Smoke test:"
echo "  model       = $MODEL"
echo "  provider    = $PROVIDER"
echo "  org_type    = $ORG_TYPE"
echo "  task        = $TASK"
echo "  max_turns   = $MAX_TURNS"
echo "  interactive = ${INTERACTIVE:+yes}${INTERACTIVE:-no}"
echo "  results     -> $RESULT_DIR"
echo ""
echo "Tip: hit Ctrl-C after a handful of tasks complete. Resume by re-running."
echo ""

exec python -u run_tasks.py \
    --model "$MODEL" \
    --llm_provider "$PROVIDER" \
    --org_type "$ORG_TYPE" \
    --agent_strategy react \
    --task_category "$TASK" \
    --agent_eval_mode default \
    --max_turns "$MAX_TURNS" \
    --log_dir "$RESULT_DIR" \
    --reuse_results \
    $INTERACTIVE_FLAG
