#!/usr/bin/env bash
set -euo pipefail

# ==========================================
# Experiment configuration
# ==========================================

RATES=${RATES:-"20"}
DURATION=${DURATION:-50}
MAX_INFLIGHT=${MAX_INFLIGHT:-256}
GO_THREADS=${GO_THREADS:-4}

export MOCK_LLM=1
export MOCK_LLM_DELAY=3.0
export MOCK_WAREHOUSES=20
export OPENAI_MODEL=mock-tpcc

export RETRY_BUDGET_SECONDS=60
export PATH="$HOME/.go-tpc/bin:$PATH"

PY=.venv/bin/python

OUT="logs/quick_$(date +%Y%m%d_%H%M%S)"
mkdir -p "$OUT"

printf 'system\trate\tneworder_tpm\tbaseline_pct\tgoodput_per_s\tsuccess_pct\tqueued_at_end\tpeak_active\tsuccess_within_budget_pct\tbudget_overruns\tinterval_tpms\n' > "$OUT/results.tsv"

GO_PID=""
READER_PID=""

# ==========================================
# Stop background OLTP
# ==========================================

stop_go() {
    if [[ -n "$GO_PID" ]]; then
        kill -TERM "$GO_PID" 2>/dev/null || true
        wait "$GO_PID" 2>/dev/null || true
        GO_PID=""
    fi

    if [[ -n "$READER_PID" ]]; then
        wait "$READER_PID" 2>/dev/null || true
        READER_PID=""
    fi
}

trap stop_go EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

# ==========================================
# Run one experiment
# ==========================================

run_case() {
    local system=$1
    local rate=$2
    local tag="${system}_${rate}"
    local fifo="$OUT/$tag.fifo"

    echo "===== $tag | $(date) ====="

    mkfifo "$fifo"

    "$PY" -u summarize_oltp.py stamp \
        < "$fifo" > "$OUT/$tag.go.log" &

    READER_PID=$!

    # Start background TPC-C
    go-tpc tpcc run \
        -d postgres \
        -H "${PGHOST:-127.0.0.1}" \
        -P "${PGPORT:-5432}" \
        -U "${PGUSER:-junhaohu}" \
        -D "${PGDATABASE:-tpcc}" \
        --conn-params sslmode=disable \
        --warehouses 20 \
        -T "$GO_THREADS" \
        --time 3600s \
        > "$fifo" 2>&1 &

    GO_PID=$!

    sleep 5
    kill -0 "$GO_PID"

    # Run Agent
    if [[ "$system" == oltp ]]; then

        "$PY" -u summarize_oltp.py baseline \
            "$DURATION" \
            > "$OUT/$tag.agent.log"

    elif [[ "$system" == dory ]]; then

        PYTHONPATH="../dory-dbos:../dory-core${PYTHONPATH:+:$PYTHONPATH}" \
        "$PY" -u dory_open_loop.py \
            --arrival-rate "$rate" \
            --duration "$DURATION" \
            --max-inflight "$MAX_INFLIGHT" \
            --skewness 1.2 \
            --seed 42 \
            --events-file "$OUT/$tag.events.jsonl" \
            > "$OUT/$tag.agent.log" 2>&1

    else

        "$PY" -u "${system}_open_loop.py" \
            --arrival-rate "$rate" \
            --duration "$DURATION" \
            --max-inflight "$MAX_INFLIGHT" \
            --skewness 1.2 \
            --seed 42 \
            --events-file "$OUT/$tag.events.jsonl" \
            > "$OUT/$tag.agent.log" 2>&1

    fi

    # Agent finished, including drain
    stop_go
    rm -f "$fifo"

    # Calculate OLTP throughput
    "$PY" summarize_oltp.py \
        "$OUT" "$system" "$rate" 20 2
}

# ==========================================
# Main benchmark
# ==========================================

run_case oltp 0

for rate in $RATES; do
    run_case nocc "$rate"
    run_case dory "$rate"
    run_case postgre "$rate"
done

echo "========== RESULTS =========="
cat "$OUT/results.tsv"

echo "Saved: $OUT/results.tsv"