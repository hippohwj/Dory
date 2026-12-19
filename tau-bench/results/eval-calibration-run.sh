#!/bin/bash
# The calibration of the Section 7 runs: real calls of gpt-4o (temperature 0)
# whose latencies the sampled runs draw from (premise_bench.sampled_model).
# Each part runs uncontended requests on the real model, with a hard cap on
# the calls it may send (CAP, retries included: the process refuses the next
# one), and records each call: its class (the step of the request), its
# latency, its tokens (cached prompt tokens too), the model that served it,
# and whether the fake model, asked the same request, decides the same
# (agreed) or answers the same (exact).
#
#   task8     task 8 on the OpenAI Agents SDK with dory-c2's tools, plain on
#             PostgreSQL, hotspot:0, 10 workers x 10 requests: 5 calls a
#             request, 500 calls (classes lookup_user, pick_history,
#             search_params, confirm_booking, final_response)
#   tpcc-raw  agent-tpcc's agent, nocc (Plain), closed loop, 10 threads x 10
#             requests, skewness 0, on a copy of the 1-warehouse template: 5
#             calls a request, 500 calls (classes get_latest_order,
#             get_order_lines, inspect_items, place_new_order, reply)
#   tpcc-c2   the same with dory-c2's tools, Dory (classes c2/<turn>; a
#             repair may call the model again): gpt-4o makes the mock's one
#             inspection turn in two (each item's get_item_details, then its
#             find_alternative_warehouses), 6 calls a request, so the build
#             joins a request's consecutive c2/inspect_items calls into one
#             sample, their seconds and tokens summed
#   check     the three with 2 requests each (30 calls), to see the model
#             agree before the rest is spent
#   build     the calibration files from the parts' calls (no model call):
#             OUT/task8.json and TPCC_OUT/tpcc.json, and beside them what
#             they were built from: each call (*.calls.jsonl: class, times,
#             tokens, served model, answer, the fake model's answer where it
#             differs), each request (*.requests.jsonl / *.records.jsonl:
#             outcome, latency, the calls' totals) and every request sent to
#             the model whole with its answer (*.exchanges.jsonl.gz; a
#             call's exchanges name its lines there)
#
# Run it from tau-bench/ with the environment of the README's "Running Task 8"
# section and the model's (TASK8_LLM_MODEL, TASK8_LLM_BASE_URL and the key in
# TASK8_LLM_API_KEY; the TPC-C parts get them as OPENAI_MODEL, OPENAI_BASE_URL
# and OPENROUTER_API_KEY), and for the TPC-C parts that of agent-tpcc's cross
# (PostgreSQL as psql reaches it, the 1-warehouse template tpcc_cross_tpl_w1;
# TPCC_PY, the Python with agent-tpcc's packages, default PY). No base URL or
# key goes into a file.
#
# usage: results/eval-calibration-run.sh task8|tpcc-raw|tpcc-c2|check CAP
#        results/eval-calibration-run.sh build
#   OUT       task 8's directory, default results/eval-calibration-gpt-4o
#   TPCC_OUT  TPC-C's, default ../agent-tpcc/results/eval-calibration-gpt-4o
PY=${PY:-uv run python}
TPCC_PY=${TPCC_PY:-$PY}
USAGE="usage: $0 task8|tpcc-raw|tpcc-c2|check CAP, or $0 build"
PART=${1:?$USAGE}
OUT=${OUT:-results/eval-calibration-gpt-4o}
HERE=$(pwd)
TPCC=$HERE/../agent-tpcc
TPCC_OUT=${TPCC_OUT:-$TPCC/results/eval-calibration-gpt-4o}
mkdir -p "$OUT" "$TPCC_OUT"
note() { echo "$(date -u +%FT%TZ) $*"; }

task8() {  # workers, requests a worker, output
  TASK8_OBSERVING=c2 TASK8_LLM_CALL_CAP=$CAP $PY -m premise_bench.task8_openai_agents_compare run \
    --llm real --llm-model "${TASK8_LLM_MODEL:?set TASK8_LLM_MODEL}" --methods plain --workers "$1" \
    --requests-per-worker "$2" --policies hotspot:0 --reasoning-seconds 0 --deadline 300 \
    --output "$3" >> "$3.runner.log" 2>&1 < /dev/null
}

tpcc() {  # method, threads, requests a thread, name
  local url
  url=$(cd "$TPCC/openai_agents" && CROSS_WAREHOUSES=1 CROSS_DATABASE=tpcc_eval_calibration $TPCC_PY -c '
import cross
db = cross.Postgres()
db.reset()
print(db.agent_url())') || return 1
  url=${url##*$'\n'}
  (cd "$TPCC" && MOCK_LLM=0 OPENAI_MODEL="${TASK8_LLM_MODEL:?set TASK8_LLM_MODEL}" \
    OPENAI_BASE_URL="${TASK8_LLM_BASE_URL:?set TASK8_LLM_BASE_URL}" \
    OPENROUTER_API_KEY="${TASK8_LLM_API_KEY:?set TASK8_LLM_API_KEY}" TPCC_LLM_CALL_CAP=$CAP \
    TPCC_TEMPERATURE=0 TPCC_WAREHOUSES=1 MOCK_WAREHOUSES=3 TPCC_DATABASE_URL="$url" \
    $TPCC_PY openai_agents/tpcc_agents.py --method "$1" --concurrency "$2" --k "$3" --skewness 0 --seed 42 \
    --out "$TPCC_OUT/$4.summary.json" --records "$TPCC_OUT/$4.records.jsonl" \
    --calls "$TPCC_OUT/$4.calls.jsonl" --exchanges "$TPCC_OUT/$4.exchanges.jsonl.gz" \
    > "$TPCC_OUT/$4.log" 2>&1 < /dev/null)
}

case "$PART" in
  task8 | tpcc-raw | tpcc-c2 | check) CAP=${2:?$USAGE} ;;
  build) ;;
  *) echo "$USAGE" >&2; exit 1 ;;
esac
note "begin: $PART${CAP:+, cap $CAP}, output $OUT and $TPCC_OUT"
case "$PART" in
  task8) task8 10 10 "$OUT/task8-run" ;;
  tpcc-raw) tpcc nocc 10 10 tpcc-raw ;;
  tpcc-c2) tpcc dory-c2 10 10 tpcc-c2 ;;
  check)
    task8 2 1 "$OUT/check-task8-run"
    tpcc nocc 2 1 check-tpcc-raw
    tpcc dory-c2 2 1 check-tpcc-c2 ;;
  build)
    DATE=$(date -u +%F)
    $PY - "$OUT" <<'EOF' || exit 1
import json, sys
from pathlib import Path

out = Path(sys.argv[1])
# task 8's calls as the runner wrote them, one a line; the fields a calibration keeps.
keep = ("method", "run_id", "request_id", "stage", "start", "seconds", "model_seconds", "prompt_tokens",
        "cached_tokens", "completion_tokens", "served_model", "agreed", "exact", "shadow_error", "retries", "error",
        "answer", "scripted", "exchanges")
run = out / "task8-run"
with (out / "task8.calls.jsonl").open("w") as f:
    for line in (run / "model_calls.jsonl").read_text().splitlines():
        call = json.loads(line)
        f.write(json.dumps({k: call[k] for k in keep if k in call}) + "\n")
(out / "task8.requests.jsonl").write_text((run / "requests.jsonl").read_text())
# The run's exchanges (one method process: one file); gzip members joined are one gzip file.
found = sorted((run / "runs").glob("*.model_exchanges.jsonl.gz"))
if len(found) != 1:
    raise SystemExit(f"{run / 'runs'}: {len(found)} exchanges files, not one")
(out / "task8.exchanges.jsonl.gz").write_bytes(found[0].read_bytes())
EOF
    $PY -m premise_bench.sampled_model build "$OUT/task8.calls.jsonl" --workload task8-openai-agents-c2 \
      --model gpt-4o --class-field stage --seconds-field model_seconds --date "$DATE" \
      --classes lookup_user,pick_history,search_params,confirm_booking,final_response --out "$OUT/task8.json" &&
    $PY -m premise_bench.sampled_model build "$TPCC_OUT/tpcc-raw.calls.jsonl" "$TPCC_OUT/tpcc-c2.calls.jsonl" \
      --workload agent-tpcc-w1 --model gpt-4o --class-field class --seconds-field model_seconds --date "$DATE" \
      --classes get_latest_order,get_order_lines,inspect_items,place_new_order,reply,c2/get_latest_order,c2/get_order_lines,c2/inspect_items,c2/place_new_order,c2/reply \
      --join c2/inspect_items --out "$TPCC_OUT/tpcc.json" &&
    $PY -m premise_bench.sampled_model show "$OUT/task8.json" &&
    $PY -m premise_bench.sampled_model show "$TPCC_OUT/tpcc.json" ;;
esac
note "end: $PART exit=$?"
