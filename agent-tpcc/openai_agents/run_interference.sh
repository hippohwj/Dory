#!/bin/sh
# The colleague's OLTP interference experiment (../benchmark_agent_oltp1.sh,
# whose runs are ../logs/oltp_interference_*.log) with the agent on the
# OpenAI Agents SDK (tpcc_agents.py): for each repeat, skewness and method,
# go-tpc's TPC-C on the same database, then after a warm-up the agent's
# closed loop beside it; the run ends when both have ended. His settings by
# default; each one can be set in the environment.
#
# The database is reached as psql reaches it (PGHOST, PGPORT, PGUSER,
# PGPASSWORD), the database PGDATABASE (tpcc), loaded by go-tpc with 20
# warehouses, as ../reset_tpcc.sh loads it. Like his script this one does
# not reload it between runs; RESET=1 does, before every run.
#
# METHODS takes tpcc_agents.py's methods and dory-dbos, his Dory agent on
# DBOS (../mini_dory_agent1_history.py through dbos_dory_mock.py, with
# ../dory-dbos; DBOS's system database DORY_SYSTEM_DATABASE_URL), which
# writes no records.
#
# Each run writes into OUT (results/interference-<time>):
#   <method>-s<skewness>-r<repeat>.summary.json   the agent's summary
#   <method>-s<skewness>-r<repeat>.records.jsonl  one record a request
#   <method>-s<skewness>-r<repeat>.agent.log      the agent's output
#   <method>-s<skewness>-r<repeat>.gotpc.log      go-tpc's output
# and runs.log has the times of each run.
#
# From agent-tpcc/:  MOCK_LLM=1 sh openai_agents/run_interference.sh
set -eu

cd "$(dirname "$0")/.."

K="${K:-3}"
AGENT_THREADS="${AGENT_THREADS:-20}"
GO_TPC_THREADS="${GO_TPC_THREADS:-8}"
GO_TPC_TIME="${GO_TPC_TIME:-120s}"
WARMUP_SECONDS="${WARMUP_SECONDS:-5}"
REPEATS="${REPEATS:-1}"
SKEWNESSES="${SKEWNESSES:-0.0 1.2 1.5 2.0}"
METHODS="${METHODS:-postgres nocc dory}"
RESET="${RESET:-0}"
PY="${PY:-python}"

PGDATABASE="${PGDATABASE:-tpcc}"
export TPCC_DATABASE_URL="${TPCC_DATABASE_URL:-postgresql+psycopg:///$PGDATABASE}"
# dory-dbos (his Dory agent on DBOS, dbos_dory_mock.py): DBOS's system database
export DORY_SYSTEM_DATABASE_URL="${DORY_SYSTEM_DATABASE_URL:-postgresql+psycopg:///dbos_system_tpcc}"
export PYTHONPATH="../dory-openai-agents:../dory-core:../toolspec${PYTHONPATH:+:$PYTHONPATH}"

OUT="${OUT:-openai_agents/results/interference-$(date -u '+%Y%m%dT%H%M%SZ')}"
mkdir -p "$OUT"
LOG="$OUT/runs.log"

now() { date '+%Y-%m-%dT%H:%M:%S%z'; }

GO_PID=""
AGENT_PID=""
cleanup() {
    [ -n "$AGENT_PID" ] && kill "$AGENT_PID" 2>/dev/null || true
    [ -n "$GO_PID" ] && kill "$GO_PID" 2>/dev/null || true
}
trap cleanup 0
trap 'exit 130' 2
trap 'exit 143' 15

command -v go-tpc >/dev/null 2>&1 || { echo "ERROR: go-tpc not found" >&2; exit 1; }

gotpc() {
    set -- "$@" -d postgres -H "${PGHOST:-127.0.0.1}" -P "${PGPORT:-5432}" -U "${PGUSER:-$(id -un)}" \
        -D "$PGDATABASE" --conn-params sslmode=disable --warehouses 20
    if [ -n "${PGPASSWORD:-}" ]; then
        set -- "$@" -p "$PGPASSWORD"
    fi
    go-tpc "$@"
}

reset_database() {
    dropdb --if-exists "$PGDATABASE"
    createdb "$PGDATABASE"
    gotpc tpcc prepare
}

echo "started $(now) K=$K threads=$AGENT_THREADS go-tpc=$GO_TPC_THREADS x $GO_TPC_TIME" \
    "warmup=${WARMUP_SECONDS}s skew=[$SKEWNESSES] methods=[$METHODS] reset=$RESET" | tee -a "$LOG"

for repeat in $REPEATS; do
    for skewness in $SKEWNESSES; do
        for method in $METHODS; do
            run="$method-s$skewness-r$repeat"
            if [ "$RESET" = 1 ]; then
                echo "[RESET] $(now) $run" | tee -a "$LOG"
                reset_database > "$OUT/$run.reset.log" 2>&1
            fi

            echo "[GO-TPC START] $(now) $run" | tee -a "$LOG"
            gotpc tpcc run -T "$GO_TPC_THREADS" --time "$GO_TPC_TIME" > "$OUT/$run.gotpc.log" 2>&1 &
            GO_PID=$!
            sleep "$WARMUP_SECONDS"
            if ! kill -0 "$GO_PID" 2>/dev/null; then
                echo "[ERROR] go-tpc exited early" | tee -a "$LOG"
                cat "$OUT/$run.gotpc.log"
                exit 1
            fi

            echo "[AGENT START] $(now) $run" | tee -a "$LOG"
            if [ "$method" = dory-dbos ]; then
                PYTHONPATH="../dory-dbos:$PYTHONPATH" "$PY" -u openai_agents/dbos_dory_mock.py --k "$K" \
                    --concurrency "$AGENT_THREADS" --skewness "$skewness" \
                    --out "$OUT/$run.summary.json" > "$OUT/$run.agent.log" 2>&1 &
            else
                "$PY" -u openai_agents/tpcc_agents.py --method "$method" --k "$K" \
                    --concurrency "$AGENT_THREADS" --skewness "$skewness" \
                    --out "$OUT/$run.summary.json" --records "$OUT/$run.records.jsonl" \
                    > "$OUT/$run.agent.log" 2>&1 &
            fi
            AGENT_PID=$!
            if wait "$AGENT_PID"; then agent_exit=0; else agent_exit=$?; fi
            AGENT_PID=""
            echo "[AGENT END] $(now) $run exit=$agent_exit" | tee -a "$LOG"

            if wait "$GO_PID"; then gotpc_exit=0; else gotpc_exit=$?; fi
            GO_PID=""
            echo "[GO-TPC END] $(now) $run exit=$gotpc_exit" | tee -a "$LOG"

            grep '^\[Summary\] NEW_ORDER ' "$OUT/$run.gotpc.log" | tee -a "$LOG" || echo "[WARNING] no NEW_ORDER summary"
            [ "$gotpc_exit" -eq 0 ] || { echo "[ERROR] go-tpc failed with exit=$gotpc_exit"; exit "$gotpc_exit"; }
            [ "$agent_exit" -eq 0 ] || echo "[WARNING] the agent exited with $agent_exit" | tee -a "$LOG"
        done
    done
done

echo "done $(now): $OUT" | tee -a "$LOG"
