
#!/bin/sh
set -eu

cd "$(dirname "$0")"

export PATH="$HOME/.go-tpc/bin:$PATH"

# ==========================================
# Configuration
# ==========================================

K=3
AGENT_THREADS=20

GO_TPC_THREADS=8
GO_TPC_TIME="120s"
WARMUP_SECONDS=5

REPEATS="1"
SKEWNESSES="0.0 1.2 1.5 2.0"
SYSTEMS="postgres nocc dory"

mkdir -p logs

# One log file for all experiments
ALL_LOG="logs/oltp_interference_$(date '+%Y%m%d_%H%M%S').log"

GO_PID=""
AGENT_PID=""
TMP_GO=""
TMP_AGENT=""

# Compatible with macOS and Linux
now() {
    date '+%Y-%m-%dT%H:%M:%S%z'
}

cleanup() {
    if [ -n "$AGENT_PID" ]; then
        kill "$AGENT_PID" 2>/dev/null || true
    fi

    if [ -n "$GO_PID" ]; then
        kill "$GO_PID" 2>/dev/null || true
    fi

    if [ -n "$TMP_GO" ]; then
        rm -f "$TMP_GO"
    fi

    if [ -n "$TMP_AGENT" ]; then
        rm -f "$TMP_AGENT"
    fi
}

trap cleanup 0
trap 'exit 130' 2
trap 'exit 143' 15

command -v go-tpc >/dev/null 2>&1 || {
    echo "ERROR: go-tpc not found"
    exit 1
}

[ -x .venv/bin/python ] || {
    echo "ERROR: .venv/bin/python not found"
    exit 1
}

echo "Benchmark started: $(now)" | tee -a "$ALL_LOG"

# ==========================================
# Benchmark
# ==========================================

for repeat in $REPEATS; do

    for skewness in $SKEWNESSES; do

        for system in $SYSTEMS; do

            echo "" | tee -a "$ALL_LOG"
            echo "======================================" | tee -a "$ALL_LOG"
            echo "System:      $system" | tee -a "$ALL_LOG"
            echo "Repeat:      $repeat" | tee -a "$ALL_LOG"
            echo "Skewness:    $skewness" | tee -a "$ALL_LOG"
            echo "Agent:       $AGENT_THREADS threads" | tee -a "$ALL_LOG"
            echo "go-tpc:      $GO_TPC_THREADS threads" | tee -a "$ALL_LOG"
            echo "Duration:    $GO_TPC_TIME" | tee -a "$ALL_LOG"
            echo "======================================" | tee -a "$ALL_LOG"

            # Separate temporary output streams
            TMP_GO=$(mktemp)
            TMP_AGENT=$(mktemp)

            # ----------------------------------
            # 1. Start normal OLTP workload
            # ----------------------------------

            set -- tpcc run \
                -d postgres \
                -H 127.0.0.1 \
                -P 5432 \
                -U junhaohu \
                -D tpcc \
                --conn-params sslmode=disable \
                --warehouses 20 \
                -T "$GO_TPC_THREADS" \
                --time "$GO_TPC_TIME"

            # Optional password for remote environments
            if [ -n "${PGPASSWORD:-}" ]; then
                set -- "$@" -p "$PGPASSWORD"
            fi

            echo "[GO-TPC START] $(now)" | tee -a "$ALL_LOG"

            go-tpc "$@" > "$TMP_GO" 2>&1 &

            GO_PID=$!

            sleep "$WARMUP_SECONDS"

            if ! kill -0 "$GO_PID" 2>/dev/null; then
                echo "[ERROR] go-tpc exited early" | tee -a "$ALL_LOG"
                cat "$TMP_GO" | tee -a "$ALL_LOG"
                wait "$GO_PID" || true
                GO_PID=""
                exit 1
            fi

            # ----------------------------------
            # 2. Run Agent workload
            # ----------------------------------

            echo "[AGENT START] $(now)" | tee -a "$ALL_LOG"

            case "$system" in

                postgres)
                    .venv/bin/python \
                        dbos_agent_multi_baseline_thread_history.py \
                        --k "$K" \
                        --concurrency "$AGENT_THREADS" \
                        --skewness "$skewness" \
                        > "$TMP_AGENT" 2>&1 &
                    ;;

                nocc)
                    .venv/bin/python \
                        dbos_agent_multi_nocc_thread_history.py \
                        --k "$K" \
                        --concurrency "$AGENT_THREADS" \
                        --skewness "$skewness" \
                        > "$TMP_AGENT" 2>&1 &
                    ;;

                dory)
                    PYTHONPATH="../dory-dbos:../dory-core${PYTHONPATH:+:$PYTHONPATH}" \
                    .venv/bin/python \
                        mini_dory_agent1_history.py \
                        --k "$K" \
                        --concurrency "$AGENT_THREADS" \
                        --skewness "$skewness" \
                        > "$TMP_AGENT" 2>&1 &
                    ;;

                *)
                    echo "[ERROR] Unknown system: $system"
                    exit 1
                    ;;
            esac

            AGENT_PID=$!

            # ----------------------------------
            # 3. Wait for Agent to finish
            # ----------------------------------

            if wait "$AGENT_PID"; then
                AGENT_EXIT=0
            else
                AGENT_EXIT=$?
            fi

            AGENT_PID=""

            echo "[AGENT END] $(now) exit=$AGENT_EXIT" | tee -a "$ALL_LOG"

            # ----------------------------------
            # 4. Wait for go-tpc to finish
            # ----------------------------------

            if wait "$GO_PID"; then
                TPCC_EXIT=0
            else
                TPCC_EXIT=$?
            fi

            GO_PID=""

            echo "[GO-TPC COLLECTED] $(now) exit=$TPCC_EXIT" | tee -a "$ALL_LOG"

            # ----------------------------------
            # 5. Combine outputs into one file
            # ----------------------------------

            echo "---------- AGENT OUTPUT ----------" >> "$ALL_LOG"
            cat "$TMP_AGENT" >> "$ALL_LOG"

            echo "---------- GO-TPC OUTPUT ----------" >> "$ALL_LOG"
            cat "$TMP_GO" >> "$ALL_LOG"

            echo "========== END RUN ==========" >> "$ALL_LOG"

            # ----------------------------------
            # 6. Print important results
            # ----------------------------------

            echo ""
            echo "[RESULT] system=$system skewness=$skewness"

            grep '^\[Summary\] NEW_ORDER' "$TMP_GO" || \
                echo "[WARNING] NEW_ORDER summary not found"

            grep '"success_count"' "$TMP_AGENT" | tail -n 1 || true

            rm -f "$TMP_GO" "$TMP_AGENT"

            TMP_GO=""
            TMP_AGENT=""

            if [ "$TPCC_EXIT" -ne 0 ]; then
                echo "[ERROR] go-tpc failed with exit=$TPCC_EXIT"
                exit "$TPCC_EXIT"
            fi

            if [ "$AGENT_EXIT" -ne 0 ]; then
                echo "[WARNING] Agent exited with code=$AGENT_EXIT"
            fi

            echo ""
        done
    done
done

echo "[DONE] All experiments finished."
echo "Combined log: $ALL_LOG"

