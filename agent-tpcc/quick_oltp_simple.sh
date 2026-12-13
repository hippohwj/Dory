#!/usr/bin/env bash
set -e

RATES="${RATES:-50}"
DURATION=50
MAX_INFLIGHT=1024
GO_THREADS=4
SKEWNESS=1.2

export MOCK_LLM=1
export MOCK_LLM_DELAY=3.0
export MOCK_WAREHOUSES=20
export OPENAI_MODEL=mock-tpcc
export RETRY_BUDGET_SECONDS=60

PY=.venv/bin/python
OUT="logs/openloop_$(date +%Y%m%d_%H%M%S)"
mkdir -p "$OUT"

GO_PID=""

stop_go() {
    if [[ -n "$GO_PID" ]]; then
        kill -TERM "$GO_PID" 2>/dev/null || true
        wait "$GO_PID" 2>/dev/null || true
        GO_PID=""
    fi
}

trap stop_go EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

start_go() {
    go-tpc tpcc run \
        -d postgres \
        -H 127.0.0.1 \
        -P 5432 \
        -U "${PGUSER:-junhaohu}" \
        -D tpcc \
        --conn-params sslmode=disable \
        --warehouses 20 \
        -T "$GO_THREADS" \
        --time 3600s \
        > "$1" 2>&1 &

    GO_PID=$!
    sleep 5
    kill -0 "$GO_PID"
}

# OLTP-only baseline
echo "===== OLTP ONLY ====="

start_go "$OUT/oltp_only.log"

echo "START $(date +%s)" > "$OUT/oltp_only_time.log"
sleep "$DURATION"
echo "END $(date +%s)" >> "$OUT/oltp_only_time.log"

stop_go

# Agent + Background OLTP
for rate in $RATES; do
    for system in nocc dory postgre; do

        TAG="${system}_rate${rate}"

        echo "===== $TAG | $(date) ====="

        start_go "$OUT/${TAG}_oltp.log"

        ARGS=(
            --arrival-rate "$rate"
            --duration "$DURATION"
            --max-inflight "$MAX_INFLIGHT"
            --skewness "$SKEWNESS"
            --seed 42
            --events-file "$OUT/${TAG}_events.jsonl"
        )

        if [[ "$system" == "dory" ]]; then

            PYTHONPATH="../dory-dbos:../dory-core${PYTHONPATH:+:$PYTHONPATH}" \
            "$PY" -u dory_open_loop.py "${ARGS[@]}" \
                > "$OUT/${TAG}_agent.log" 2>&1

        else

            "$PY" -u "${system}_open_loop.py" "${ARGS[@]}" \
                > "$OUT/${TAG}_agent.log" 2>&1

        fi

        stop_go

        echo "Finished: $TAG"

    done
done

echo "All results saved to $OUT"