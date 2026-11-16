
#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")"

export PATH="$HOME/.go-tpc/bin:$PATH"

# ==========================================
# Configuration
# ==========================================

K=3
AGENT_THREADS=20

GO_TPC_THREADS=8
GO_TPC_TIME="60s"

REPEATS=1

SKEWNESSES=(0.0 0.5 1.2 2.0)
SYSTEMS=(postgres nocc dory)

LOG_DIR="logs/oltp_interference"
mkdir -p "$LOG_DIR"

# PostgreSQL password for go-tpc
if [[ -z "${PGPASSWORD:-}" ]]; then
    read -rsp "PostgreSQL password: " PGPASSWORD
    echo
    export PGPASSWORD
fi

TPCC_PID=""

cleanup() {
    if [[ -n "$TPCC_PID" ]] &&
       kill -0 "$TPCC_PID" 2>/dev/null; then
        kill "$TPCC_PID" 2>/dev/null || true
        wait "$TPCC_PID" 2>/dev/null || true
    fi
}

trap cleanup EXIT

# ==========================================
# Benchmark
# ==========================================

for repeat in $(seq 1 "$REPEATS"); do

    for skewness in "${SKEWNESSES[@]}"; do

        for system in "${SYSTEMS[@]}"; do

            PREFIX="$LOG_DIR/${system}_r${repeat}_s${skewness}_c${AGENT_THREADS}"

            AGENT_LOG="${PREFIX}_agent.log"
            TPCC_LOG="${PREFIX}_tpcc.log"
            TIMING_LOG="${PREFIX}_timing.log"

            echo "======================================"
            echo "System:      $system"
            echo "Repeat:      $repeat"
            echo "Skewness:    $skewness"
            echo "Agent:       $AGENT_THREADS threads"
            echo "go-tpc:      $GO_TPC_THREADS threads"
            echo "Duration:    $GO_TPC_TIME"
            echo "======================================"

            # ----------------------------------
            # 1. Start normal OLTP workload
            # ----------------------------------

            echo "[OLTP] Starting go-tpc"

            echo "go-tpc start: $(date -Is)" > "$TIMING_LOG"

            go-tpc tpcc run \
                -d postgres \
                -H 127.0.0.1 \
                -P 5432 \
                -U junhaohu \
                -p "$PGPASSWORD" \
                -D tpcc \
                --conn-params sslmode=disable \
                --warehouses 20 \
                -T "$GO_TPC_THREADS" \
                --time "$GO_TPC_TIME" \
                > "$TPCC_LOG" 2>&1 &

            TPCC_PID=$!

            # Allow OLTP traffic to begin
            sleep 5

            if ! kill -0 "$TPCC_PID" 2>/dev/null; then
                echo "[ERROR] go-tpc exited early"
                cat "$TPCC_LOG"
                wait "$TPCC_PID" || true
                TPCC_PID=""
                exit 1
            fi

            # ----------------------------------
            # 2. Start Agent workload
            # ----------------------------------

            echo "[AGENT] Starting $system"
            echo "Agent start: $(date -Is)" >> "$TIMING_LOG"

            AGENT_EXIT=0

            case "$system" in

                postgres)
                    .venv/bin/python \
                        dbos_agent_multi_baseline_thread_history.py \
                        --k "$K" \
                        --concurrency "$AGENT_THREADS" \
                        --skewness "$skewness" \
                        > "$AGENT_LOG" 2>&1 || AGENT_EXIT=$?
                    ;;

                nocc)
                    .venv/bin/python \
                        dbos_agent_multi_nocc_thread_history.py \
                        --k "$K" \
                        --concurrency "$AGENT_THREADS" \
                        --skewness "$skewness" \
                        > "$AGENT_LOG" 2>&1 || AGENT_EXIT=$?
                    ;;

                dory)
                    PYTHONPATH=../dory-dbos:../dory-core \
                    .venv/bin/python \
                        mini_dory_agent1_history.py \
                        --k "$K" \
                        --concurrency "$AGENT_THREADS" \
                        --skewness "$skewness" \
                        > "$AGENT_LOG" 2>&1 || AGENT_EXIT=$?
                    ;;

            esac

            echo "Agent end: $(date -Is)" >> "$TIMING_LOG"

            if [[ "$AGENT_EXIT" -eq 0 ]]; then
                echo "[AGENT] Process finished"
            else
                echo "[WARNING] Agent exit code: $AGENT_EXIT"
            fi

            # ----------------------------------
            # 3. Wait for normal TPC-C workload
            # ----------------------------------

            echo "[OLTP] Waiting for go-tpc"

            TPCC_EXIT=0
            wait "$TPCC_PID" || TPCC_EXIT=$?
            TPCC_PID=""

            echo "go-tpc end: $(date -Is)" >> "$TIMING_LOG"

            echo ""
            echo "[RESULT] $system skewness=$skewness"

            if [[ "$TPCC_EXIT" -eq 0 ]]; then
                grep '\[Summary\].*NEW_ORDER' "$TPCC_LOG" || \
                    echo "NEW_ORDER summary not found"
            else
                echo "[WARNING] go-tpc exit code: $TPCC_EXIT"
                tail -n 20 "$TPCC_LOG"
            fi

            echo "Agent log: $AGENT_LOG"
            echo "TPC-C log: $TPCC_LOG"
            echo "Timing log: $TIMING_LOG"
            echo ""

        done
    done
done

echo "[DONE] All benchmark runs completed."

