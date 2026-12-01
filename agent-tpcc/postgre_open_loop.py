
import asyncio
import json
import os
import uuid

from dbos import DBOS, SetWorkflowID
from openai import AsyncOpenAI

from agents import (
    Agent,
    OpenAIChatCompletionsModel,
    set_default_openai_client,
    set_default_openai_api,
    set_tracing_disabled,
)

from mini_dbos_runner import MiniDBOSRunner
from connect import connect_db
from tpcc_context import TPCCContext
import time
import itertools
import numpy as np
import threading
import argparse
import math
from concurrent.futures import ThreadPoolExecutor
from tpcc_observability import classify_error
from collections import defaultdict, Counter

rng = np.random.default_rng(42)
S = 1.2
K = 3
# number of tasks per thread
CONCURRENCY = 15
# number of threads
M = 3
# retry limit exponential backoff
ELIGIBLE_CUSTOMERS = {}  # (warehouse_id, district_id) -> qualifying customer IDs
ELIGIBLE_CUSTOMER_WEIGHTS = {}
RETRY_BUDGET_SECONDS = float(
    os.environ.get("RETRY_BUDGET_SECONDS", "200")
)
# ============================================================
# 1. Configuration
# ============================================================

AGENT_TIMEOUT = 180.0
MAX_TURNS = 20

WAREHOUSE_ID = 1
DISTRICT_ID = 1
CUSTOMER_ID = 2


DBOS(
    config={
        "name": "tpcc-agent",
        "system_database_url": os.environ.get(
            "DBOS_SYSTEM_DATABASE_URL",
            "postgresql://junhaohu@localhost:5432/dbos_system",
        ),
        "log_level": "INFO",
        "console_log_level": "CRITICAL",
    }
)

CUSTOMER_CACHE = "eligible_customers.json"



from tpcc_dbos_baseline_tools import (
    DebugHooks,
    get_latest_pending_order,
    get_order_lines,
    get_item_details,
    find_alternative_warehouses,
    place_new_order,
    get_latest_order,
)


# ============================================================
# 2. OpenAI / OpenRouter Client
# ============================================================

AGENT_INSTRUCTIONS = """
You are an internal supply chain operations agent
operating on a TPC-C database.

Your task is to investigate a customer's previous orders,
evaluate inventory availability, and CREATE a follow-up order.

Mandatory requirements:

1. You MUST attempt to create a new order using
   the place_new_order tool.

2. Do not stop after investigating inventory or
   generating an order proposal.

3. Inspect the customer's latest order and its order lines.

4. Retrieve item and inventory information, and select
   appropriate supply warehouses.

5. Every new order must contain 5-15 order lines,
   with quantities between 1 and 10 per line.

6. Prefer warehouses with healthier stock levels,
   but do not reject an order merely because stock is low.
   Follow standard TPC-C stock semantics.

7. Do not modify or cancel existing orders.

8. Creating a new order is mandatory.

The benchmark assigns only customers whose latest order
contains at least five distinct, valid items.

Use items from the customer's actual purchase history.
Do not invent item IDs or substitute arbitrary fallback items.
Select 5-15 distinct items from the latest order and investigate
their current inventory before placing a new order.

9. Do not finish the task after constructing a plan.
   Call place_new_order to execute the plan.

"""

# AGENT_INSTRUCTIONS = """
# You are an internal supply chain operations agent
# operating on a TPC-C database.

# Your task is to create a repeat order for an existing
# customer and then conduct a post-order inventory
# and fulfillment risk assessment.

# The workflow consists of two mandatory phases.

# PHASE 1: ORDER PLACEMENT

# 1. Retrieve the customer's latest order using
#    get_latest_order.

# 2. Retrieve its order lines using get_order_lines.

# 3. Construct a follow-up order using 5-15 distinct
#    items from the customer's actual purchase history.

# 4. Preserve the historical supplying warehouse
#    whenever possible.

# 5. Each order line must have a quantity between
#    1 and 10.

# 6. Call place_new_order immediately after constructing
#    the order. Do not investigate alternative warehouses
#    or retrieve additional item details before placing
#    the order.

# 7. Follow standard TPC-C NewOrder semantics.
#    Low inventory alone is not a reason to skip ordering.

# PHASE 2: POST-ORDER RISK ASSESSMENT

# 8. After place_new_order succeeds, you MUST continue
#    investigating the inventory situation.

# 9. Retrieve current item details for every item
#    included in the newly placed order.

# 10. For every ordered item, investigate inventory
#     levels in one or two alternative warehouses.

# 11. Valid warehouse IDs are integers from 1 to 20.
#     Do not include the customer's home warehouse
#     when calling find_alternative_warehouses.

# 12. Identify items with low inventory availability
#     and recommend alternative supplying warehouses
#     when appropriate.

# 13. Evaluate the potential fulfillment risks and
#     produce a contingency plan for the order.

# 14. Do not create another order, modify the existing
#     order, or cancel any order.

# 15. Only finish after completing both order placement
#     and the post-order inventory risk assessment.

# Use actual historical item IDs. Never invent items
# or warehouse IDs.
# """

set_default_openai_api("chat_completions")
set_tracing_disabled(True)

from mock_llm import create_mock_client


def create_client() -> AsyncOpenAI:

    if os.getenv("MOCK_LLM", "0") == "1":
        return create_mock_client()

    return AsyncOpenAI(
        api_key=os.environ["OPENROUTER_API_KEY"],
        base_url=os.environ["OPENAI_BASE_URL"],
        timeout=60.0,
        max_retries=0,
    )


# ============================================================
# 3. Agent
# ============================================================

def create_agent(
    client: AsyncOpenAI,
) -> Agent:
    return Agent(
        name="TPC-C Supply Chain Agent",
        model=OpenAIChatCompletionsModel(
            model=os.environ["OPENAI_MODEL"],
            openai_client=client,
        ),
        instructions=AGENT_INSTRUCTIONS,
        tools=[
            get_latest_pending_order,
            get_order_lines,
            get_item_details,
            find_alternative_warehouses,
            place_new_order,
            get_latest_order,
        ],
    )


# ============================================================
# 4. User Request
# ============================================================

REQUEST = """
You are an internal supply chain operations agent
for a wholesale distribution company.

Create a new follow-up order for Customer {customer_id}
(Warehouse {warehouse_id}, District {district_id}).

You MUST successfully place a new order.

First, inspect the customer's latest order and its order lines,
then investigate relevant inventory.

This customer was selected because their latest order contains
at least five distinct items with valid stock records.
Select 5-15 distinct items from their purchase history.
Use the actual historical item IDs; do not invent items or
use any preselected fallback items.

Each order line must have a quantity between 1 and 10.
Choose appropriate supplying warehouses after checking stock.
Low stock alone is not a reason to skip ordering;
follow standard TPC-C NewOrder stock semantics.

Do not finish by merely proposing an order.
You MUST call place_new_order and only report success
after the order has been created.
"""
# REQUEST = """
# You are responsible for processing a routine repeat
# purchase for Customer {customer_id}
# (Warehouse {warehouse_id}, District {district_id}).

# First, inspect the customer's latest order and its
# order lines.

# Create a follow-up order containing 5-15 distinct
# items from the customer's purchase history, using
# their historical supplying warehouses whenever
# possible.

# Place the order before conducting any additional
# inventory investigation.

# After successfully placing the order, retrieve the
# current item details and investigate alternative
# warehouse availability for every ordered item.

# Prepare a fulfillment risk assessment identifying:

# - Items with limited inventory availability.
# - Alternative supplying warehouses.
# - Potential inventory shortages.
# - Recommended contingency plans.

# You must create exactly one new order and complete
# the subsequent risk assessment before returning
# your final report.
# """


# ============================================================
# 5. DBOS Durable Workflow
# ============================================================

async def run_one_attempt(
    thread_id: int,
    customer_id: int,
    logical_workflow_id: str,
    attempt: int,
    warehouse_id,
    district_id,
    metrics,
) -> dict:

    workflow_id = (
        f"{logical_workflow_id}-"
        f"attempt-{attempt}-"
        f"{uuid.uuid4()}"
    )

    request = REQUEST.format(
        customer_id=customer_id,
        warehouse_id=warehouse_id,
        district_id=district_id,
    )

    print(
        f"[ATTEMPT START] "
        f"thread={thread_id} "
        f"customer={customer_id} "
        f"attempt={attempt} "
        f"workflow={workflow_id}",
        flush=True,
    )

    with SetWorkflowID(workflow_id):
        handle = await DBOS.start_workflow_async(
            supply_chain_workflow,
            request,
            warehouse_id,
            district_id,
            customer_id,
            metrics,
        )

    result = await handle.get_result()

    if not result.get("order_created", False):
        raise RuntimeError(
            "Workflow finished without committing a NewOrder"
        )

    return {
        "workflow_id": workflow_id,
        "result": result,
    }


BASE_BACKOFF_SECONDS = 1
MAX_BACKOFF_SECONDS = 8.0


async def run_workflow_with_retry(
    thread_id: int,
    customer_id: int,
    warehouse_id: int,
    district_id: int,
) -> dict:

    logical_workflow_id = (
        f"tpcc-thread-{thread_id}-"
        f"customer-{customer_id}-"
        f"{uuid.uuid4()}"
    )

    started_at = time.perf_counter()

    retry_deadline = (
        started_at + RETRY_BUDGET_SECONDS
    )
    attempt_history = []

    metrics = {
        "llm_calls": 0,
        "place_new_order_calls": 0,
    }

    for attempt in itertools.count():
        try:
            execution = await run_one_attempt(
                thread_id=thread_id,
                customer_id=customer_id,
                logical_workflow_id=logical_workflow_id,
                attempt=attempt,
                warehouse_id=warehouse_id,
                district_id=district_id,
                metrics=metrics,
            )

            latency_seconds = (
                time.perf_counter() - started_at
            )

            print(
                f"[SUCCESS] thread={thread_id} "
                f"customer={customer_id} "
                f"attempt={attempt} "
                f"latency={latency_seconds:.2f}s",
                flush=True,
            )

            return {
                "status": "SUCCESS",
                "thread_id": thread_id,
                "customer_id": customer_id,
                "logical_workflow_id": logical_workflow_id,
                "successful_workflow_id": execution["workflow_id"],
                "retry_count": attempt,
                "attempt_count": attempt + 1,
                "latency_seconds": latency_seconds,
                "attempt_history": attempt_history,
                "result": execution["result"],
                "place_new_order_calls": metrics["place_new_order_calls"],
                "llm_calls": metrics["llm_calls"],
            }

        except BaseException as exc:
            error_info = classify_error(exc)
            attempt_history.append({
                "attempt": attempt,
                **error_info,
            })

            backoff_seconds = min(
    BASE_BACKOFF_SECONDS * (2 ** min(attempt, 30)),
    MAX_BACKOFF_SECONDS,
)

            retries_exhausted = (
                time.perf_counter() + backoff_seconds
                >= retry_deadline
            )

            if not retries_exhausted:

                print(
                    f"[RETRY] thread={thread_id} "
                    f"customer={customer_id} "
                    f"next_attempt={attempt + 1} "
                    f"backoff={backoff_seconds:.3f}s "
                    f"error={type(exc).__name__}: {exc}",
                    flush=True,
                )

                await asyncio.sleep(backoff_seconds)

                if time.perf_counter() < retry_deadline:
                    continue

                retries_exhausted = True

            if retries_exhausted:
                latency_seconds = (
                    time.perf_counter() - started_at
                )

                print(
                    f"[FAILED] thread={thread_id} "
                    f"customer={customer_id} "
                    f"attempt={attempt} "
                    f"{type(exc).__name__}: {exc}",
                    flush=True,
                )

                return {
                    "status": "FAILED",
                    "thread_id": thread_id,
                    "customer_id": customer_id,
                    "logical_workflow_id": logical_workflow_id,
                    "retry_count": attempt,
                    "attempt_count": attempt + 1,
                    "latency_seconds": latency_seconds,
                    "attempt_history": attempt_history,
                    "error_type": type(exc).__name__,
                    "place_new_order_calls": metrics["place_new_order_calls"],
                    "error": str(exc),
                    "llm_calls": metrics["llm_calls"],
                }

            backoff_seconds = min(
                BASE_BACKOFF_SECONDS * (2 ** attempt),
                MAX_BACKOFF_SECONDS,
            )

            print(
                f"[RETRY] thread={thread_id} "
                f"customer={customer_id} "
                f"next_attempt={attempt + 1} "
                f"backoff={backoff_seconds:.3f}s "
                f"error={type(exc).__name__}: {exc}",
                flush=True,
            )

            await asyncio.sleep(backoff_seconds)


@DBOS.workflow()
async def supply_chain_workflow(
    request: str,
    warehouse_id: int,
    district_id: int,
    customer_id: int,
    metrics: dict[str, int],
) -> dict:

    print(
        "[DBOS WORKFLOW] Starting",
        flush=True,
    )

    conn = connect_db(autocommit=False)
    conn.begin_serializable()
    client = None
    try:
        ctx = TPCCContext(
            conn=conn,
            warehouse_id=warehouse_id,
            district_id=district_id,
            customer_id=customer_id,
        )

        client = create_client()
        agent = create_agent(client)
        runner = MiniDBOSRunner(client)

        result = await asyncio.wait_for(
            runner.run(
                agent,
                request,
                context=ctx,
                hooks=DebugHooks(),
                max_turns=MAX_TURNS,
                metrics=metrics,
            ),
            timeout=AGENT_TIMEOUT,
        )

        conn.commit()

        print(
            "[DBOS WORKFLOW] Finished",
            flush=True,
        )

        return {
            "status": (
                "COMMITTED"
                if ctx.order_created
                else "NO_ORDER"
            ),
            "order_created": ctx.order_created,
            "agent_output": str(result.final_output),
            "warehouse_id": warehouse_id,
            "district_id": district_id,
            "customer_id": customer_id,
        }

    except BaseException:
        conn.rollback()
        raise

    finally:
        conn.close()
        if client is not None:
            await client.close()


# ============================================================
# 6. Start Workflow
# ============================================================

def thread_worker(
    thread_id: int,
    shared_results: list[dict],
    results_lock: threading.Lock,
    worker_loops: list[asyncio.AbstractEventLoop],
    loops_lock: threading.Lock,
) -> None:

    worker_rng = np.random.default_rng(42 + thread_id)

    # Preserve Zipfian ranking of the original 20 x 10 groups.
    groups = [
        (w, d)
        for w in range(1, 21)
        for d in range(1, 11)
    ]

    group_ranks = np.arange(
        1, len(groups) + 1, dtype=float
    )

    group_weights = group_ranks ** (-S)
    group_weights /= group_weights.sum()

    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)

    with loops_lock:
        worker_loops.append(loop)

    local_results = []

    try:
        for _ in range(K):
            idx = int(
                worker_rng.choice(
                    len(groups),
                    p=group_weights,
                )
            )

            warehouse_id, district_id = groups[idx]
            key = (warehouse_id, district_id)

            candidates = ELIGIBLE_CUSTOMERS[key]
            candidate_weights = ELIGIBLE_CUSTOMER_WEIGHTS[key]

            customer_id = int(
                worker_rng.choice(
                    candidates,
                    p=candidate_weights,
                )
            )

            execution = loop.run_until_complete(
                run_workflow_with_retry(
                    thread_id=thread_id,
                    customer_id=customer_id,
                    warehouse_id=warehouse_id,
                    district_id=district_id,
                )
            )

            local_results.append(execution)

    finally:
        with results_lock:
            shared_results.extend(local_results)

        print(
            f"[THREAD FINISHED] thread={thread_id}",
            flush=True,
        )


def latency_stats(values):
    if not values:
        return {k: None for k in ("mean", "p50", "p95", "p99", "max")}
    return {
        "mean": float(np.mean(values)),
        "p50": float(np.percentile(values, 50)),
        "p95": float(np.percentile(values, 95)),
        "p99": float(np.percentile(values, 99)),
        "max": float(np.max(values)),
    }


def make_arrival_plan(count, seed):
    # Sample before timing; same seed/cache/skewness => same arrivals
    # regardless of workflow completion order or baseline speed.
    rng = np.random.default_rng(seed)
    groups = [(w, d) for w in range(1, 21) for d in range(1, 11)]
    weights = np.arange(1, len(groups) + 1, dtype=float) ** (-S)
    weights /= weights.sum()
    plan = []
    for idx in rng.choice(len(groups), size=count, p=weights):
        w, d = groups[int(idx)]
        c = int(rng.choice(ELIGIBLE_CUSTOMERS[w, d],
                           p=ELIGIBLE_CUSTOMER_WEIGHTS[w, d]))
        plan.append((w, d, c))
    return plan


# One persistent event loop per executor worker thread. Keep strong
# references until DBOS.destroy() has completed, because some DBOS versions
# attach their shared executor to the worker loop as its default executor.
_openloop_worker_local = threading.local()
_openloop_worker_loops = []
_openloop_worker_loops_lock = threading.Lock()


def execute_arrival(arrival_id, customer, scheduled, enqueued, t0):
    w, d, c = customer
    started = time.perf_counter()

    if not hasattr(_openloop_worker_local, "loop"):
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        _openloop_worker_local.loop = loop
        with _openloop_worker_loops_lock:
            _openloop_worker_loops.append(loop)

    loop = _openloop_worker_local.loop
    # One top-level logical workflow at a time per worker. Do not use
    # asyncio.run() or close the loop here: DBOS may share its executor.
    result = loop.run_until_complete(run_workflow_with_retry(
        thread_id=arrival_id, customer_id=c,
        warehouse_id=w, district_id=d,
    ))
    finished = time.perf_counter()
    result.update({
        "arrival_id": arrival_id,
        "warehouse_id": w,
        "district_id": d,
        "scheduled_s": scheduled - t0,
        "enqueued_s": enqueued - t0,
        "started_s": started - t0,
        "finished_s": finished - t0,
        "dispatch_lag_s": enqueued - scheduled,
        "queue_wait_s": started - enqueued,
        "end_to_end_latency_s": finished - scheduled,
    })
    return result


def run_open_loop(args):
    rate, duration = args.arrival_rate, args.duration
    count = math.floor(rate * duration)
    plan = make_arrival_plan(count, args.seed)
    futures = []
    results = []
    with ThreadPoolExecutor(max_workers=args.max_inflight,
                            thread_name_prefix="agent-open") as pool:
        start_epoch = time.time()
        t0 = time.perf_counter()
        deadline = t0 + duration
        print(f"[MEASUREMENT START] epoch={start_epoch:.6f} "
              f"duration={duration} rate={rate} planned={count}", flush=True)
        for i, customer in enumerate(plan):
            scheduled = t0 + i / rate
            time.sleep(max(0.0, scheduled - time.perf_counter()))
            enqueued = time.perf_counter()
            if enqueued >= deadline:
                break  # Record missed arrivals instead of injecting after cutoff.
            futures.append(pool.submit(execute_arrival, i, customer,
                                       scheduled, enqueued, t0))
        time.sleep(max(0.0, deadline - time.perf_counter()))
        print(f"[MEASUREMENT END] epoch={start_epoch + duration:.6f} "
              f"submitted={len(futures)} planned={count} "
              f"unfinished={sum(not f.done() for f in futures)}", flush=True)
        # The OLTP measurement must end at the deadline, not after this drain.
        for f in futures:
            results.append(f.result())
    elapsed = time.perf_counter() - t0

    # Reconstruct active/queued counts from recorded timestamps, including
    # workflows that were still running when the measurement ended.
    started = [r for r in results if r["started_s"] < duration]
    completed = [r for r in results if r["finished_s"] <= duration]
    success = sum(r["status"] == "SUCCESS" for r in completed)
    events = []
    for r in started:
        events.append((r["started_s"], 1))
        events.append((min(r["finished_s"], duration), -1))
    active = peak = 0
    for _, delta in sorted(events):  # completion (-1) precedes start at a tie
        active += delta
        peak = max(peak, active)
    # Separate fixed-window goodput from final cohort success after drain.
    stats = {
        "arrival_rate_target": rate,
        "measurement_duration_s": duration,
        "measurement_start_epoch": start_epoch,
        "measurement_end_epoch": start_epoch + duration,
        "seed": args.seed,
        "planned_arrivals": count,
        "submitted_arrivals": len(futures),
        "missed_arrivals": count - len(futures),
        "actual_submission_rate": len(futures) / duration,
        "started_in_window": len(started),
        "completed_in_window": len(completed),
        "successful_in_window": success,
        "failed_in_window": len(completed) - success,
        "goodput_in_window": success / duration,
        "queued_at_cutoff": len(futures) - len(started),
        "running_at_cutoff": len(started) - len(completed),
        "peak_active_in_window": peak,
        "mean_active_in_window": sum(min(r["finished_s"], duration) - r["started_s"]
                                     for r in started) / duration,
        "queue_wait_seconds": latency_stats([r["queue_wait_s"] for r in results]),
        "dispatch_lag_seconds": latency_stats([r["dispatch_lag_s"] for r in results]),
        "end_to_end_latency_seconds": latency_stats([r["end_to_end_latency_s"] for r in results]),
        "drain_seconds": max(0.0, elapsed - duration),
    }
    path = args.events_file or f"openloop_postgre_{uuid.uuid4().hex[:12]}.jsonl"
    with open(path, "w", encoding="utf-8") as f:
        for r in results:
            f.write(json.dumps(r, default=str) + "\n")
    stats["events_file"] = path
    print(f"[DRAIN END] elapsed={elapsed:.3f}s results={len(results)}", flush=True)
    return results, elapsed, stats


def parse_args() -> argparse.Namespace:
    global K, CONCURRENCY, S

    parser = argparse.ArgumentParser(
        description="Run concurrent TPC-C Agent workflows."
    )

    parser.add_argument(
        "--k",
        type=int,
        default=K,
        help=(
            "Number of back-to-back workflows "
            "run by each thread."
        ),
    )

    parser.add_argument(
        "--concurrency",
        type=int,
        default=CONCURRENCY,
        help="Number of concurrent worker threads.",
    )

    parser.add_argument(
        "--skewness",
        type=float,
        default=S,
        help="Zipfian skewness parameter.",
    )

    parser.add_argument("--arrival-rate", type=float, default=None,
                        help="Open-loop logical workflows/s; omit for original closed-loop")
    parser.add_argument("--duration", type=float, default=300.0,
                        help="Fixed open-loop submission/measurement window in seconds")
    parser.add_argument("--max-inflight", type=int, default=128,
                        help="Open-loop execution cap; pool grows on demand, excess arrivals queue")
    parser.add_argument("--seed", type=int, default=42,
                        help="Open-loop customer sampling seed")
    parser.add_argument("--events-file", default=None,
                        help="Optional per-workflow JSONL output path (open-loop)")

    args = parser.parse_args()
    if args.arrival_rate is not None:
        if not math.isfinite(args.arrival_rate) or args.arrival_rate <= 0:
            parser.error("--arrival-rate must be finite and positive; use go-tpc alone for zero")
        if not math.isfinite(args.duration) or args.duration <= 0:
            parser.error("--duration must be finite and positive")
        if args.max_inflight <= 0:
            parser.error("--max-inflight must be positive")
        if args.seed < 0:
            parser.error("--seed must be nonnegative")
        if args.arrival_rate * args.duration < 1:
            parser.error("arrival rate * duration must schedule at least one workflow")

    if args.k <= 0:
        parser.error("--k must be greater than zero")

    if args.concurrency <= 0:
        parser.error(
            "--concurrency must be greater than zero"
        )

    K = args.k
    CONCURRENCY = args.concurrency
    S = args.skewness
    return args


# ============================================================
# 7. Historical Customer Selection
# ============================================================

# def load_eligible_customers() -> dict[tuple[int, int], np.ndarray]:
#     """
#     Select real customers whose LATEST order contains
#     at least five DISTINCT items.

#     Require a stock row in the customer's home warehouse
#     for each counted item.

#     Execute once before benchmark timing.
#     """

#     conn = connect_db(autocommit=True)

#     try:
#         cursor = conn.cursor(dictionary=True)

#         try:
#             cursor.execute(
#                 """
#           WITH latest_order AS (
#             SELECT DISTINCT ON (o_w_id, o_d_id, o_c_id)
#                 o_w_id,
#                 o_d_id,
#                 o_c_id,
#                 o_id
#             FROM orders
#             WHERE o_w_id BETWEEN 1 AND 20
#             AND o_d_id BETWEEN 1 AND 10
#             AND o_c_id BETWEEN 1 AND 3000
#             ORDER BY
#                 o_w_id, o_d_id, o_c_id, o_id DESC
#         )
#         SELECT
#             lo.o_w_id AS warehouse_id,
#             lo.o_d_id AS district_id,
#             lo.o_c_id AS customer_id
#         FROM latest_order lo
#         JOIN order_line ol
#         ON ol.ol_w_id = lo.o_w_id
#         AND ol.ol_d_id = lo.o_d_id
#         AND ol.ol_o_id = lo.o_id
#         JOIN stock s. 
#         ON s.s_w_id = lo.o_w_id
#         AND s.s_i_id = ol.ol_i_id
#         GROUP BY lo.o_w_id, lo.o_d_id, lo.o_c_id
#         HAVING COUNT(DISTINCT ol.ol_i_id) >= 5;
#                 """
#             )

#             rows = cursor.fetchall()

#         finally:
#             cursor.close()

#     finally:
#         conn.close()

#     customers_by_group = defaultdict(list)

#     for row in rows:
#         key = (
#             int(row["warehouse_id"]),
#             int(row["district_id"]),
#         )

#         customers_by_group[key].append(
#             int(row["customer_id"])
#         )

#     return {
#         key: np.asarray(ids, dtype=np.int32)
#         for key, ids in customers_by_group.items()
#     }



def load_eligible_customers() -> dict[tuple[int, int], np.ndarray]:

    # 1. Cache exists: load directly
    if os.path.exists(CUSTOMER_CACHE):
        print(f"[CACHE] Loading {CUSTOMER_CACHE}", flush=True)

        with open(CUSTOMER_CACHE, "r") as f:
            data = json.load(f)

        return {
            tuple(map(int, key.split(":"))): np.asarray(
                customer_ids, dtype=np.int32
            )
            for key, customer_ids in data.items()
        }

    # 2. Cache missing: query PostgreSQL
    print("[CACHE] Querying eligible customers...", flush=True)

    conn = connect_db(autocommit=True)

    try:
        cursor = conn.cursor(dictionary=True)
        try:
            cursor.execute("""
                WITH latest_order AS (
                    SELECT DISTINCT ON (o_w_id, o_d_id, o_c_id)
                        o_w_id,
                        o_d_id,
                        o_c_id,
                        o_id
                    FROM orders
                    WHERE o_w_id BETWEEN 1 AND 20
                      AND o_d_id BETWEEN 1 AND 10
                      AND o_c_id BETWEEN 1 AND 3000
                    ORDER BY
                        o_w_id, o_d_id, o_c_id, o_id DESC
                )
                SELECT
                    lo.o_w_id AS warehouse_id,
                    lo.o_d_id AS district_id,
                    lo.o_c_id AS customer_id
                FROM latest_order lo
                JOIN order_line ol
                  ON ol.ol_w_id = lo.o_w_id
                 AND ol.ol_d_id = lo.o_d_id
                 AND ol.ol_o_id = lo.o_id
                JOIN stock s
                  ON s.s_w_id = lo.o_w_id
                 AND s.s_i_id = ol.ol_i_id
                GROUP BY lo.o_w_id, lo.o_d_id, lo.o_c_id
                HAVING COUNT(DISTINCT ol.ol_i_id) >= 5
            """)

            rows = cursor.fetchall()
        finally:
            cursor.close()
    finally:
        conn.close()

    customers_by_group = defaultdict(list)

    for row in rows:
        key = (
            int(row["warehouse_id"]),
            int(row["district_id"]),
        )
        customers_by_group[key].append(
            int(row["customer_id"])
        )

    if not customers_by_group:
        raise RuntimeError("No eligible customers found")

    # 3. Save the result to JSON
    data = {
        f"{w}:{d}": ids
        for (w, d), ids in customers_by_group.items()
    }



    with open(CUSTOMER_CACHE, "w") as f:
        json.dump(data, f)

   

    print(f"[CACHE] Saved to {CUSTOMER_CACHE}", flush=True)

    # 4. Return the same format as before
    return {
        key: np.asarray(ids, dtype=np.int32)
        for key, ids in customers_by_group.items()
    }


# ============================================================
# 8. Main
# ============================================================

def main(args) -> None:
    global ELIGIBLE_CUSTOMERS
    global ELIGIBLE_CUSTOMER_WEIGHTS
    print("[DEBUG] Loading eligible customers...", flush=True)
    ELIGIBLE_CUSTOMERS = load_eligible_customers()

    # Preserve all 200 warehouse/district combinations.
    required_groups = [
        (w, d)
        for w in range(1, 21)
        for d in range(1, 11)
    ]

    missing_groups = [
        group
        for group in required_groups
        if len(ELIGIBLE_CUSTOMERS.get(group, [])) == 0
    ]

    if missing_groups:
        raise RuntimeError(
            f"No qualifying customers in "
            f"{len(missing_groups)} warehouse/district groups; "
            f"first few: {missing_groups[:10]}"
        )

    ELIGIBLE_CUSTOMER_WEIGHTS = {}

    for group in required_groups:
        ids = ELIGIBLE_CUSTOMERS[group]

        probabilities = ids.astype(float) ** (-S)
        probabilities /= probabilities.sum()

        ELIGIBLE_CUSTOMER_WEIGHTS[group] = probabilities

    print(
        f"[ELIGIBLE CUSTOMERS] "
        f"{sum(len(ids) for ids in ELIGIBLE_CUSTOMERS.values())} "
        f"qualified (warehouse, district, customer) tuples "
        f"across {len(ELIGIBLE_CUSTOMERS)} groups",
        flush=True,
    )

    open_stats = None
    if args.arrival_rate is not None:
        # Canonical candidate ordering makes the same seed reproducible
        # across independently generated, equivalent customer caches.
        for group in required_groups:
            ids = np.sort(ELIGIBLE_CUSTOMERS[group])
            ELIGIBLE_CUSTOMERS[group] = ids
            weights = ids.astype(float) ** (-S)
            ELIGIBLE_CUSTOMER_WEIGHTS[group] = weights / weights.sum()
        shared_results, total_latency, open_stats = run_open_loop(args)
    else:
        worker_loops = []
        loops_lock = threading.Lock()
        shared_results = []
        results_lock = threading.Lock()

        threads = []
        started_time = time.perf_counter()

        for thread_id in range(CONCURRENCY):
            thread = threading.Thread(
                target=thread_worker,
                args=(
                    thread_id,
                    shared_results,
                    results_lock,
                    worker_loops,
                    loops_lock,
                ),
                name=f"tpcc-worker-{thread_id}",
                daemon=False,
            )

            threads.append(thread)
            thread.start()

        for thread in threads:
            thread.join()

        total_latency = (
            time.perf_counter() - started_time
        )

    success_count = sum(
        result["status"] == "SUCCESS"
        for result in shared_results
    )

    failure_count = sum(
        result["status"] == "FAILED"
        for result in shared_results
    )

    total_retries = sum(
        result.get("retry_count", 0)
        for result in shared_results
    )

    print("\n=== SUMMARY ===")

    latencies = [
        result["latency_seconds"]
        for result in shared_results
    ]

    llm_calls = [
        result["llm_calls"]
        for result in shared_results
    ]

    total_llm_calls = sum(llm_calls)

    total_place_new_order_calls = sum(
        r["place_new_order_calls"]
        for r in shared_results
    )

    workflows_attempted_order = sum(
        r["place_new_order_calls"] > 0
        for r in shared_results
    )

    all_errors = []

    for result in shared_results:
        for error in result.get("attempt_history", []):
            all_errors.append({
                "thread_id": result["thread_id"],
                "customer_id": result["customer_id"],
                "logical_workflow_id": result["logical_workflow_id"],
                **error,
            })

    errors_by_category = defaultdict(list)

    for result in shared_results:
        for error in result.get("attempt_history", []):
            category = error.get(
                "category",
                "other_error",
            )

            errors_by_category[category].append({
                "thread_id": result["thread_id"],
                "customer_id": result["customer_id"],
                "logical_workflow_id": result["logical_workflow_id"],
                **error,
            })

    categorized_errors = {}

    for category, errors in errors_by_category.items():
        categorized_errors[category] = {
            "count": len(errors),
            "by_sqlstate": dict(
                Counter(
                    error["sqlstate"]
                    for error in errors
                    if error.get("sqlstate")
                )
            ),
            "errors": errors,
        }

    summary = {
        "mode": "open_loop" if open_stats is not None else "closed_loop",
        "concurrency": args.max_inflight if open_stats is not None else CONCURRENCY,
        "workflows_per_thread": None if open_stats is not None else K,
        "max_retries": None,
        "logical_workflow_count": open_stats["submitted_arrivals"] if open_stats is not None else CONCURRENCY * K,
        "success_count": success_count,
        "failure_count": failure_count,
        "total_retries": total_retries,
        "latency_seconds": latency_stats(latencies),
        "throughput": (
            success_count / total_latency
            if total_latency > 0
            else 0
        ),
        "total_llm_calls": total_llm_calls,
        "total_place_new_order_calls": total_place_new_order_calls,
        "workflows_attempted_order": workflows_attempted_order,
        "skewness": S,
        "error": categorized_errors,
    }

    if open_stats is not None:
        summary["open_loop"] = open_stats
        summary["cohort_success_rate"] = (success_count / len(shared_results)
                                          if shared_results else None)
        summary["cohort_goodput_including_drain"] = summary["throughput"]
        # These counts include drain and preserve the original runner counters.
        summary["counter_scope"] = "all submitted workflows, including drain"
        output_file = "baseline_tpcc_postgre_openloop_history.txt"
    else:
        output_file = "baseline_tpcc_postgre_history.txt"

    with open(
        output_file,
        "a",
        encoding="utf-8",
    ) as file:
        json.dump(
            summary,
            file,
            indent=2,
            default=str,
            ensure_ascii=False,
        )

    print(f"Results saved to {output_file}")

    print(
        json.dumps(
            summary,
            indent=2,
            default=str,
        )
    )


# ============================================================
# 9. Entry Point
# ============================================================

if __name__ == "__main__":
    args = parse_args()
    DBOS.launch()

    try:
        main(args)

    finally:
        # run_open_loop has drained and joined the executor workers here.
        # Destroy DBOS before closing any worker event loop. Never call
        # shutdown_default_executor() while other workflows can still use it.
        DBOS.destroy()
        for loop in _openloop_worker_loops:
            if not loop.is_closed():
                loop.close()
