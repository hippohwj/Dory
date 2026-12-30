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
#             repair may call the model again): 5 calls a request, 500 calls
#             (until 2026-12-21 the agent's steps had a get_item_details turn
#             of their own, 6 calls a request; tpcc-raw's model does not make
#             it, and the steps no longer ask for it)
#   tpcc-c2-check
#             that with 2 requests (10 calls), to see the model agree first
#   history   E6's: task 8's history family on the SDK
#             (task8_openai_agents_history_compare, stage eval-calibration)
#             at K = 7, dory-c2's tools, plain on PostgreSQL, hotspot:0, 10
#             workers x 10 requests: 11 calls a request, 1,100 calls
#             (classes lookup_user, pick_history, review_history_1 ..
#             review_history_6, search_params, confirm_booking,
#             final_response)
#   check     the three with 2 requests each (30 calls), to see the model
#             agree before the rest is spent
#   history-check
#             the history part with 1 request (11 calls)
#   build-history
#             OUT/history.json from the history part's calls, and beside it
#             history.calls.jsonl, history.requests.jsonl and
#             history.exchanges.jsonl.gz, as build does for task 8
#   build-history-from-task8
#             E6's calibration without calls of its own (no model call):
#             OUT/history-from-task8.json from task 8's calls
#             (OUT/task8.calls.jsonl), each review_history_1 ..
#             review_history_6 class a copy of pick_history's calls (the same
#             step: a reservation read, the next tool chosen); its token means
#             are pick_history's, below a review's longer prompt
#   build     the calibration files from the parts' calls (no model call):
#             OUT/task8.json and TPCC_OUT/tpcc.json, and beside them what
#             they were built from: each call (*.calls.jsonl: class, times,
#             tokens, served model, answer, the fake model's answer where it
#             differs), each request (*.requests.jsonl / *.records.jsonl:
#             outcome, latency, the calls' totals) and every request sent to
#             the model whole with its answer (*.exchanges.jsonl.gz; a
#             call's exchanges name its lines there)
#
#   build-replay
#             the LLM replay's files, which the runs read, from the calls that
#             build left (no model call, no database): OUT/task8-replay.json,
#             TPCC_OUT/tpcc-replay.json (premise_bench.replay_model) and
#             OUT/history-from-task8.json. The repository has them:
#             only new calls need this
#
# Run it from tau-bench/ with the environment of the README's "Running Task 8"
# section and the model's (TASK8_LLM_MODEL, TASK8_LLM_BASE_URL and the key in
# TASK8_LLM_API_KEY; the TPC-C parts get them as OPENAI_MODEL, OPENAI_BASE_URL
# and OPENROUTER_API_KEY), and for the TPC-C parts that of agent-tpcc's cross
# (PostgreSQL as psql reaches it, the 1-warehouse template tpcc_cross_tpl_w1;
# TPCC_PY, the Python with agent-tpcc's packages, default PY). No base URL or
# key goes into a file.
#
# usage: final-report/scripts/eval-calibration-run.sh task8|tpcc-raw|tpcc-c2|tpcc-c2-check|history|check|history-check CAP
#        final-report/scripts/eval-calibration-run.sh build|build-replay|build-history|build-history-from-task8
#   OUT       task 8's directory, default results/eval-calibration-gpt-4o
#   TPCC_OUT  TPC-C's, default ../agent-tpcc/results/eval-calibration-gpt-4o
cd "$(dirname "$0")/../../tau-bench" || exit 1
PY=${PY:-uv run python}
TPCC_PY=${TPCC_PY:-$PY}
USAGE="usage: $0 task8|tpcc-raw|tpcc-c2|tpcc-c2-check|history|check|history-check CAP, or $0 build|build-replay|build-history|build-history-from-task8"
PART=${1:?$USAGE}
OUT=${OUT:-results/eval-calibration-gpt-4o}
HERE=$(pwd)
TPCC=$HERE/../agent-tpcc
TPCC_OUT=${TPCC_OUT:-$TPCC/results/eval-calibration-gpt-4o}
MODEL=${TASK8_LLM_MODEL:-gpt-4o}  # the model's name in the built files
mkdir -p "$OUT" "$TPCC_OUT"
note() { echo "$(date -u +%FT%TZ) $*"; }

task8() {  # workers, requests a worker, output
  TASK8_OBSERVING=c2 TASK8_LLM_CALL_CAP=$CAP $PY -m premise_bench.task8_openai_agents_compare run \
    --llm real --llm-model "${TASK8_LLM_MODEL:?set TASK8_LLM_MODEL}" --methods plain --workers "$1" \
    --requests-per-worker "$2" --policies hotspot:0 --reasoning-seconds 0 --deadline 300 \
    --output "$3" >> "$3.runner.log" 2>&1 < /dev/null
}

history_run() {  # workers, requests a worker, output
  TASK8_OBSERVING=c2 TASK8_LLM_CALL_CAP=$CAP $PY -m premise_bench.task8_openai_agents_history_compare run \
    --stage eval-calibration --llm-model "${TASK8_LLM_MODEL:?set TASK8_LLM_MODEL}" --methods plain \
    --workers "$1" --requests-per-worker "$2" --output "$3" >> "$3.runner.log" 2>&1 < /dev/null
}

copy() {  # name: OUT/<name>-run's calls, requests and exchanges as OUT/<name>.*
  $PY - "$OUT" "$1" <<'EOF'
import json, sys
from pathlib import Path

out, name = Path(sys.argv[1]), sys.argv[2]
# The calls as the runner wrote them, one a line; the fields a calibration keeps.
keep = ("method", "run_id", "request_id", "stage", "start", "seconds", "model_seconds", "prompt_tokens",
        "cached_tokens", "completion_tokens", "served_model", "agreed", "exact", "shadow_error", "retries", "error",
        "answer", "scripted", "exchanges")
run = out / f"{name}-run"
with (out / f"{name}.calls.jsonl").open("w") as f:
    for line in (run / "model_calls.jsonl").read_text().splitlines():
        call = json.loads(line)
        f.write(json.dumps({k: call[k] for k in keep if k in call}) + "\n")
(out / f"{name}.requests.jsonl").write_text((run / "requests.jsonl").read_text())
# The run's exchanges (one method process: one file); gzip members joined are one gzip file.
found = sorted((run / "runs").glob("*.model_exchanges.jsonl.gz"))
if len(found) != 1:
    raise SystemExit(f"{run / 'runs'}: {len(found)} exchanges files, not one")
(out / f"{name}.exchanges.jsonl.gz").write_bytes(found[0].read_bytes())
EOF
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

history_from_task8() {
  local DATE
  # The day of the calls, from the first one's run ID (...-20261219T152841Z).
  DATE=$(head -1 "$OUT/task8.calls.jsonl" | sed -E 's/.*"run_id": "[^"]*-([0-9]{4})([0-9]{2})([0-9]{2})T[0-9]{6}Z".*/\1-\2-\3/')
  $PY - "$OUT" <<'EOF' || return 1
import json, sys
from pathlib import Path

out = Path(sys.argv[1])
reviews = [f"review_history_{k}" for k in range(1, 7)]
with (out / "history-from-task8.calls.jsonl").open("w") as f:
    for line in (out / "task8.calls.jsonl").read_text().splitlines():
        call = json.loads(line)
        f.write(json.dumps(call) + "\n")
        if call["stage"] == "pick_history":
            for stage in reviews:
                f.write(json.dumps({**call, "stage": stage}) + "\n")
EOF
  $PY -m premise_bench.sampled_model build "$OUT/history-from-task8.calls.jsonl" \
    --workload task8-openai-agents-history-c2-from-task8 --model "$MODEL" --class-field stage \
    --seconds-field model_seconds --date "$DATE" \
    --classes lookup_user,pick_history,review_history_1,review_history_2,review_history_3,review_history_4,review_history_5,review_history_6,search_params,confirm_booking,final_response \
    --out "$OUT/history-from-task8.json" &&
  $PY -m premise_bench.sampled_model show "$OUT/history-from-task8.json"
}

case "$PART" in
  task8 | tpcc-raw | tpcc-c2 | tpcc-c2-check | history | check | history-check) CAP=${2:?$USAGE} ;;
  build | build-replay | build-history | build-history-from-task8) ;;
  *) echo "$USAGE" >&2; exit 1 ;;
esac
note "begin: $PART${CAP:+, cap $CAP}, output $OUT and $TPCC_OUT"
case "$PART" in
  task8) task8 10 10 "$OUT/task8-run" ;;
  tpcc-raw) tpcc nocc 10 10 tpcc-raw ;;
  tpcc-c2) tpcc dory-c2 10 10 tpcc-c2 ;;
  tpcc-c2-check) tpcc dory-c2 2 1 check-tpcc-c2 ;;
  history) history_run 10 10 "$OUT/history-run" ;;
  history-check) history_run 1 1 "$OUT/check-history-run" ;;
  check)
    task8 2 1 "$OUT/check-task8-run"
    tpcc nocc 2 1 check-tpcc-raw
    tpcc dory-c2 2 1 check-tpcc-c2 ;;
  build)
    DATE=$(date -u +%F)
    copy task8 || exit 1
    $PY -m premise_bench.sampled_model build "$OUT/task8.calls.jsonl" --workload task8-openai-agents-c2 \
      --model "$MODEL" --class-field stage --seconds-field model_seconds --date "$DATE" \
      --classes lookup_user,pick_history,search_params,confirm_booking,final_response --out "$OUT/task8.json" &&
    $PY -m premise_bench.sampled_model build "$TPCC_OUT/tpcc-raw.calls.jsonl" "$TPCC_OUT/tpcc-c2.calls.jsonl" \
      --workload agent-tpcc-w1 --model "$MODEL" --class-field class --seconds-field model_seconds --date "$DATE" \
      --classes get_latest_order,get_order_lines,inspect_items,place_new_order,reply,c2/get_latest_order,c2/get_order_lines,c2/inspect_items,c2/place_new_order,c2/reply \
      --out "$TPCC_OUT/tpcc.json" &&
    $PY -m premise_bench.sampled_model show "$OUT/task8.json" &&
    $PY -m premise_bench.sampled_model show "$TPCC_OUT/tpcc.json" ;;
  build-history)
    DATE=$(date -u +%F)
    copy history || exit 1
    $PY -m premise_bench.sampled_model build "$OUT/history.calls.jsonl" \
      --workload task8-openai-agents-history-c2-k7 --model "$MODEL" --class-field stage \
      --seconds-field model_seconds --date "$DATE" \
      --classes lookup_user,pick_history,review_history_1,review_history_2,review_history_3,review_history_4,review_history_5,review_history_6,search_params,confirm_booking,final_response \
      --out "$OUT/history.json" &&
    $PY -m premise_bench.sampled_model show "$OUT/history.json" ;;
  build-history-from-task8) history_from_task8 ;;
  build-replay)
    $PY -m premise_bench.replay_model build task8 "$OUT/task8.calls.jsonl" --model "$MODEL" \
      --out "$OUT/task8-replay.json" &&
    $PY -m premise_bench.replay_model build tpcc "$TPCC_OUT/tpcc-raw.calls.jsonl" "$TPCC_OUT/tpcc-c2.calls.jsonl" \
      --model "$MODEL" --out "$TPCC_OUT/tpcc-replay.json" &&
    history_from_task8 ;;
esac
note "end: $PART exit=$?"
