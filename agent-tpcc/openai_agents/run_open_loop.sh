#!/bin/sh
# The colleague's open-loop experiment (../quick_oltp_simple.sh, with
# ../nocc_open_loop.py, ../dory_open_loop.py and ../postgre_open_loop.py) with
# the agent on the OpenAI Agents SDK (tpcc_agents.py --arrival-rate). First
# go-tpc alone for the measurement window (the OLTP baseline); then for each
# rate and method: go-tpc, after a warm-up the agent's requests arriving at a
# fixed rate for the window, then the drain (every request submitted ends),
# and only then go-tpc is stopped, so OLTP runs beside the agent the whole
# time.
#
# His settings by default; each one can be set in the environment. The
# agent's are those of his open-loop command for ../dory_open_loop.py: one
# request a second for 120 s, at most 128 at once, skewness 0, seed 42, and
# his model (MOCK_LLM=0), the model OPENAI_MODEL at OPENAI_BASE_URL with the
# key OPENROUTER_API_KEY, read like his from agent-tpcc/.env when there is
# one; MOCK_LLM=1 runs his mock model instead (MOCK_LLM_DELAY, 3 s a call).
# go-tpc's are ../quick_oltp_simple.sh's: 4 threads, 20 warehouses, go-tpc's
# own mix and no keying or think time, from 5 s before the agent's first
# request until its drain ends. Only INTERVAL is ours: go-tpc reports every
# second (its default is 10 s), which changes nothing in its load.
#
# go-tpc reports every INTERVAL; summarize_open_loop.py stamp puts the time
# before each of its lines, so that summarize_open_loop.py can count go-tpc's
# transactions inside the agent's measurement window (his earlier version of
# the script did the same with a summarize_oltp.py that is not in the
# repository).
#
# The database is reached as psql reaches it (PGHOST, PGPORT, PGUSER,
# PGPASSWORD), the database PGDATABASE (tpcc), loaded by go-tpc with 20
# warehouses, as ../reset_tpcc.sh loads it. Like his script this one does not
# reload it between runs.
#
# Each run writes into OUT (results/open-loop-<time>):
#   oltp-only.gotpc.log, oltp-only.window.json   go-tpc alone and its window
#   <method>-a<rate>.summary.json                the agent's summary
#   <method>-a<rate>.records.jsonl               one record a request
#   <method>-a<rate>.agent.log                   the agent's output
#   <method>-a<rate>.gotpc.log                   go-tpc's output, stamped
# and runs.log has the times of each run; summarize_open_loop.py then writes
# summary.csv and gotpc.jsonl.
#
# From agent-tpcc/:  sh openai_agents/run_open_loop.sh
set -eu

cd "$(dirname "$0")/.."

if [ -f .env ]; then
    set -a
    . ./.env
    set +a
fi
ulimit -Sn 65536 2>/dev/null || true

RATES="${RATES:-1}"
DURATION="${DURATION:-120}"
MAX_INFLIGHT="${MAX_INFLIGHT:-128}"
GO_TPC_THREADS="${GO_TPC_THREADS:-4}"
GO_TPC_TIME="${GO_TPC_TIME:-3600s}"
INTERVAL="${INTERVAL:-1s}"
WARMUP_SECONDS="${WARMUP_SECONDS:-5}"
SKEWNESS="${SKEWNESS:-0.0}"
SEED="${SEED:-42}"
METHODS="${METHODS:-nocc dory postgres dory-c2}"
BASELINE="${BASELINE:-1}"
DORY_LOG="${DORY_LOG:-0}"  # 1: dory and dory-c2 write every Dory event, timed, into <run>.dory.log
PY="${PY:-python}"

export MOCK_LLM="${MOCK_LLM:-0}"
if [ "$MOCK_LLM" = 1 ]; then
    export MOCK_LLM_DELAY="${MOCK_LLM_DELAY:-3.0}"
    export MOCK_WAREHOUSES="${MOCK_WAREHOUSES:-20}"
    export OPENAI_MODEL=mock-tpcc
    MODEL="mock, ${MOCK_LLM_DELAY}s a call"
else
    for name in OPENROUTER_API_KEY OPENAI_BASE_URL OPENAI_MODEL; do
        eval "value=\${$name:-}"
        [ -n "$value" ] || { echo "ERROR: MOCK_LLM=0 needs $name (agent-tpcc/.env or the environment)" >&2; exit 1; }
    done
    MODEL="$OPENAI_MODEL"
fi

PGDATABASE="${PGDATABASE:-tpcc}"
export TPCC_DATABASE_URL="${TPCC_DATABASE_URL:-postgresql+psycopg:///$PGDATABASE}"
export PYTHONPATH="../dory-openai-agents:../dory-core:../toolspec${PYTHONPATH:+:$PYTHONPATH}"

OUT="${OUT:-openai_agents/results/open-loop-$(date -u '+%Y%m%dT%H%M%SZ')}"
mkdir -p "$OUT"
LOG="$OUT/runs.log"
FIFO="$OUT/.gotpc.fifo"

now() { date '+%Y-%m-%dT%H:%M:%S%z'; }
epoch() { date '+%s.%N'; }

GO_PID=""
STAMP_PID=""
AGENT_PID=""
stop_gotpc() {
    if [ -n "$GO_PID" ]; then
        kill -TERM "$GO_PID" 2>/dev/null || true
        wait "$GO_PID" 2>/dev/null || true
        GO_PID=""
    fi
    if [ -n "$STAMP_PID" ]; then
        wait "$STAMP_PID" 2>/dev/null || true
        STAMP_PID=""
    fi
    rm -f "$FIFO"
}
cleanup() {
    [ -n "$AGENT_PID" ] && kill "$AGENT_PID" 2>/dev/null || true
    stop_gotpc
}
trap cleanup 0
trap 'exit 130' 2
trap 'exit 143' 15

command -v go-tpc >/dev/null 2>&1 || { echo "ERROR: go-tpc not found" >&2; exit 1; }

# Called only in the background: exec makes the background job go-tpc itself,
# so that $! is go-tpc's PID and stop_gotpc's TERM reaches it (a subshell
# killed in its place would leave go-tpc running, holding the FIFO open).
gotpc() {
    set -- "$@" -d postgres -H "${PGHOST:-127.0.0.1}" -P "${PGPORT:-5432}" -U "${PGUSER:-$(id -un)}" \
        -D "$PGDATABASE" --conn-params sslmode=disable --warehouses 20
    if [ -n "${PGPASSWORD:-}" ]; then
        set -- "$@" -p "$PGPASSWORD"
    fi
    exec go-tpc "$@"
}

# go-tpc in the background, its output stamped into $1; then the warm-up.
start_gotpc() {
    rm -f "$FIFO"
    mkfifo "$FIFO"
    "$PY" -u openai_agents/summarize_open_loop.py stamp < "$FIFO" > "$1" &
    STAMP_PID=$!
    gotpc tpcc run -T "$GO_TPC_THREADS" --time "$GO_TPC_TIME" --interval "$INTERVAL" > "$FIFO" 2>&1 &
    GO_PID=$!
    sleep "$WARMUP_SECONDS"
    if ! kill -0 "$GO_PID" 2>/dev/null; then
        echo "[ERROR] go-tpc exited early" | tee -a "$LOG"
        cat "$1"
        exit 1
    fi
}

echo "started $(now) rates=[$RATES] duration=${DURATION}s max-inflight=$MAX_INFLIGHT" \
    "go-tpc=$GO_TPC_THREADS interval=$INTERVAL warmup=${WARMUP_SECONDS}s skew=$SKEWNESS seed=$SEED" \
    "methods=[$METHODS] model=[$MODEL]" | tee -a "$LOG"

if [ "$BASELINE" = 1 ]; then
    echo "[OLTP ONLY START] $(now)" | tee -a "$LOG"
    start_gotpc "$OUT/oltp-only.gotpc.log"
    start=$(epoch)
    sleep "$DURATION"
    end=$(epoch)
    sleep 2  # go-tpc prints the interval that holds the window's end
    stop_gotpc
    printf '{"measurement_start_epoch": %s, "measurement_end_epoch": %s, "go_tpc_threads": %s}\n' \
        "$start" "$end" "$GO_TPC_THREADS" > "$OUT/oltp-only.window.json"
    echo "[OLTP ONLY END] $(now)" | tee -a "$LOG"
fi

for rate in $RATES; do
    for method in $METHODS; do
        run="$method-a$rate"
        echo "[GO-TPC START] $(now) $run" | tee -a "$LOG"
        start_gotpc "$OUT/$run.gotpc.log"

        echo "[AGENT START] $(now) $run" | tee -a "$LOG"
        set --
        if [ "$DORY_LOG" = 1 ] && { [ "$method" = dory ] || [ "$method" = dory-c2 ]; }; then
            set -- --dory-log "$OUT/$run.dory.log"
        fi
        "$PY" -u openai_agents/tpcc_agents.py --method "$method" \
            --arrival-rate "$rate" --duration "$DURATION" --max-inflight "$MAX_INFLIGHT" \
            --skewness "$SKEWNESS" --seed "$SEED" \
            --out "$OUT/$run.summary.json" --records "$OUT/$run.records.jsonl" "$@" \
            > "$OUT/$run.agent.log" 2>&1 &
        AGENT_PID=$!
        if wait "$AGENT_PID"; then agent_exit=0; else agent_exit=$?; fi
        AGENT_PID=""
        echo "[AGENT END] $(now) $run exit=$agent_exit" | tee -a "$LOG"

        stop_gotpc
        echo "[GO-TPC END] $(now) $run" | tee -a "$LOG"
        [ "$agent_exit" -eq 0 ] || echo "[WARNING] the agent exited with $agent_exit" | tee -a "$LOG"
    done
done

"$PY" openai_agents/summarize_open_loop.py summarize "$OUT" | tee -a "$LOG"
echo "done $(now): $OUT" | tee -a "$LOG"
