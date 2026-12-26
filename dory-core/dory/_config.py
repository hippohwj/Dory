"""The settings of Dory (the keyword arguments of dory.Dory)."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field, fields
from typing import Any, Literal, Optional, TypedDict

REPAIR_MODES = ("prefix", "selective_reuse")
EARLY_VALIDATION = ("off", "observe", "repair")


class DorySettings(TypedDict, total=False):
    """database_url is required; the other keys default to the DoryConfig
    fields of the same names."""

    database_url: str
    K: int
    deadline_seconds: float
    engine_kwargs: dict[str, Any]
    repair_mode: Literal["prefix", "selective_reuse"]
    early_validation: Literal["off", "observe", "repair"]
    skip_read_only: bool
    skip_unchanged_run: bool
    max_concurrent_validates: Optional[int]
    conflict_backoff_seconds: float
    conflict_backoff_max_seconds: float
    outside_v_lock_timeout_ms: int
    outside_v_statement_timeout_ms: int
    outside_v_lock_backoff_seconds: float
    outside_v_lock_backoff_max_seconds: float
    resolve_timeout_seconds: float
    max_input_bytes: int
    max_result_bytes: int


@dataclass(frozen=True)
class DoryConfig:
    # The business database: V and the private executions run on it, and every
    # Data call uses only it.
    database_url: str
    # The attempt budget of Algorithm 1: how many validations may fail, for
    # whatever reason, before the workflow does.
    K: int = 100
    # A run that has not committed after this long fails. No model is called
    # and no transaction begun past it.
    deadline_seconds: float = 600.0
    # Keyword arguments for SQLAlchemy's create_engine() when Dory opens
    # database_url (pool size, connect_args, ...). They override Dory's defaults.
    engine_kwargs: Mapping[str, Any] = field(default_factory=dict)

    # --- optimizations: with "prefix", "off", False and False the core is
    # Algorithm 1 to the letter, and what commits is the same either way -----

    # What Repair does with a Reason call after the deviation. "prefix": it
    # calls the LLM, as Algorithm 1 does; only the calls before the deviation
    # keep their results. "selective_reuse": a call whose request is the one
    # recorded at its position keeps the recorded response too.
    repair_mode: str = "prefix"
    # Early validation (Section 5.2): before each new Data call, compare what
    # the replayed Data calls return with the trace. "observe": only log a change.
    # "repair": end the run at the first call whose result changed and repair
    # from there at once, which takes one of the K attempts as the validation
    # that would have found it does.
    early_validation: str = "repair"
    # Do not replay read-only Data calls (Section 3.4.1): only the earlier ones
    # that changed rows or bound a variable. Dory counts the rows each call
    # changes. What a call leaves in the transaction without changing a row
    # (SET LOCAL, a sequence's currval) does not reach the later private
    # executions; V always runs every call, and so does a replay that early
    # validation compares.
    skip_read_only: bool = True
    # Validate first executes the trace's Data calls in a V without running the
    # function. When each returns what the trace has, V commits with what the
    # function returned outside V: from the same results it makes the same
    # requests, and what it chose by itself there (a time, a random value)
    # stands. Otherwise that V is rolled back and Validate
    # runs the function in a new one, as Algorithm 1 has it. V is then mostly
    # open for its SQL only, not for the function's own time. What the function
    # does in V alone goes into Dory.execute's finish. Not in Algorithm 1: it is
    # the validation of the paper's Section 11.1.
    skip_unchanged_run: bool = False

    # --- running parameters: when things run, not what runs -------------------

    # How many workflows of this process may have a V open at once; the others
    # wait for their turn. With one, the process's Vs never conflict or
    # deadlock with each other. More can pay off when Vs are long, or many, and
    # touch different rows. None for no limit.
    max_concurrent_validates: Optional[int] = 1
    # The wait before a V that the DBMS aborted is run again: this long after
    # the first, twice as long after each further one, up to the maximum, at a
    # random time in the second half of that. 0 for no wait.
    conflict_backoff_seconds: float = 0.05
    conflict_backoff_max_seconds: float = 1.0
    # A private execution holds real locks while it runs: keep it short.
    outside_v_lock_timeout_ms: int = 2_000
    outside_v_statement_timeout_ms: int = 10_000
    # The wait before a private execution that met a conflict or a timeout is
    # run again, growing the same way over the whole run. Without it many
    # workflows that want one row keep the one that has it from finishing.
    outside_v_lock_backoff_seconds: float = 0.2
    outside_v_lock_backoff_max_seconds: float = 4.0
    # How long to try to find out whether a V whose connection was lost at
    # COMMIT has committed, before UNKNOWN_OUTCOME.
    resolve_timeout_seconds: float = 30.0
    # Size limits for canonical inputs and results.
    max_input_bytes: int = 1 << 20
    max_result_bytes: int = 1 << 20

    def __post_init__(self) -> None:
        if self.K < 1:
            raise ValueError(f"dory K must be at least 1, not {self.K!r}")
        if self.max_concurrent_validates is not None and self.max_concurrent_validates < 1:
            raise ValueError(
                "dory max_concurrent_validates must be at least 1, or None for no limit,"
                f" not {self.max_concurrent_validates!r}"
            )
        for name, value, allowed in (
            ("repair_mode", self.repair_mode, REPAIR_MODES),
            ("early_validation", self.early_validation, EARLY_VALIDATION),
        ):
            if value not in allowed:
                raise ValueError(f"dory {name} must be one of {', '.join(allowed)}, not {value!r}")

    @staticmethod
    def from_settings(settings: Mapping[str, Any]) -> DoryConfig:
        unknown = set(settings) - {f.name for f in fields(DoryConfig)}
        if unknown:
            raise ValueError(f"unknown dory settings: {', '.join(sorted(unknown))}")
        return DoryConfig(**settings)
