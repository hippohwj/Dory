from __future__ import annotations

from dataclasses import dataclass

from .benchmark import GOLD_ACTION, MUTATIONS, valid_action
from .db import eval_premise, fresh_db

@dataclass(frozen=True)
class CaseResult:
    mutation: str
    category: str
    premise_accepts: bool
    action_valid: bool


def evaluate_premise(premise_sql: str) -> list[CaseResult]:
    out: list[CaseResult] = []
    for mutation in MUTATIONS:
        with fresh_db() as conn:
            conn.executescript(mutation.sql)
            accepts = eval_premise(conn, premise_sql)
            valid = valid_action(conn, GOLD_ACTION)
            out.append(CaseResult(mutation.name, mutation.category, accepts, valid))
    return out


def metrics(results: list[CaseResult]) -> dict[str, float | int]:
    invalid = [r for r in results if not r.action_valid]
    valid = [r for r in results if r.action_valid]
    unsafe = [r for r in invalid if r.premise_accepts]
    false_reject = [r for r in valid if not r.premise_accepts]
    return {
        'unsafe_accepts': len(unsafe),
        'invalidating_cases': len(invalid),
        'unsafe_accept_rate': len(unsafe) / len(invalid) if invalid else 0.0,
        'false_rejects': len(false_reject),
        'valid_cases': len(valid),
        'false_reject_rate': len(false_reject) / len(valid) if valid else 0.0,
    }
