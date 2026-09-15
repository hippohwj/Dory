"""CapturingConnector: composition wrapper that records every run_query
call for Stage A trajectory capture (Phase 5d-iii).

Wraps any connector that follows the (records, status) protocol (Postgres,
Doltgres, Cockroach). Forwards all other methods/attrs via __getattr__, so
the wrapped connector is transparent from the caller's perspective.

Usage:

    cap = CapturingConnector(DoltgresConnector(org_type="b2b", branch="X"))
    env = ChatEnv(tasks=..., backend="doltgres", connector=cap)
    agent.act(env, idx)
    payload = cap.trajectory_payload()    # contains ordered SQL log + timings

Recorded per query:
    - order:                 sequence index (0-based)
    - sql:                   exact SQL string (post-preprocess)
    - gap_before_s:          wall time between (previous query END) and
                             (this query START). For query #0, 0.0.
                             Essentially LLM-thinking time, independent
                             of DB performance. Used by Stage B replay
                             to pace queries naturally; see plan discussion.
    - duration_s_at_capture: how long this query took during capture.
                             REFERENCE ONLY - not read by replay. Stage B
                             measures fresh durations under its own
                             concurrency conditions.
    - status_at_capture:     1=ok, 0=error (per the connector protocol)
    - row_count_at_capture:  len of result list when ok, None otherwise.
                             Lets us sanity-check that replay returns
                             approximately the same number of rows.
"""
import time
from typing import Optional


class CapturingConnector:
    """Wraps a connector to log every run_query call with timing."""

    def __init__(self, wrapped):
        self.wrapped = wrapped
        self.captured: list = []
        self.last_end_perf: Optional[float] = None
        self.capture_start_perf: Optional[float] = None

    def __getattr__(self, name):
        # Forward unknown attrs/methods to wrapped connector (e.g., close,
        # branch_create, branch_destroy, etc.)
        return getattr(self.wrapped, name)

    def run_query(self, query, return_df=False):
        t_call = time.perf_counter()
        if self.capture_start_perf is None:
            self.capture_start_perf = t_call
        gap = (
            (t_call - self.last_end_perf)
            if self.last_end_perf is not None
            else 0.0
        )
        result = self.wrapped.run_query(query, return_df=return_df)
        t_done = time.perf_counter()
        records, status = result
        row_count = (
            len(records)
            if (status == 1 and isinstance(records, list))
            else None
        )
        self.captured.append({
            "order":                 len(self.captured),
            "sql":                   query,
            "gap_before_s":          gap,
            "duration_s_at_capture": t_done - t_call,
            "status_at_capture":     status,
            "row_count_at_capture":  row_count,
        })
        self.last_end_perf = t_done
        return result

    def trajectory_payload(self):
        """Return the captured trajectory as a dict for JSON serialization.

        Includes total wall time spent in DB ops (NOT counting LLM-thinking
        gaps between queries) for sanity-checking replay.
        """
        total = (
            (self.last_end_perf - self.capture_start_perf)
            if self.capture_start_perf is not None
            else 0.0
        )
        return {
            "queries":                       self.captured,
            "total_wall_seconds_at_capture": total,
            "num_queries":                   len(self.captured),
        }
