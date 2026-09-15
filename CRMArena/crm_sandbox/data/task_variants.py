"""Task variant derivations.

For experiments that need different reward semantics or different agent
instructions over the same underlying task data, this module derives
variant task instances at runtime from the original HF-dataset entries.
Avoids forking the upstream dataset; keeps the variant logic in code so
we can iterate quickly.

Currently supported variant:
  wrong_stage_rectification_update - same data as wrong_stage_rectification,
    but the agent MUST apply the correction via SQL UPDATE, and reward
    is determined by checking database state (reward_metric =
    db_state_match) rather than parsing the agent's response.
"""
import re
from typing import Any, Dict, List, Optional


WRONG_STAGE_RECTIFICATION_UPDATE = "wrong_stage_rectification_update"

# Append this to the original task query. The original query already
# identifies the opportunity and provides context; we just add an
# explicit instruction that UPDATE is required.
_UPDATE_VARIANT_QUERY_APPEND = (
    "\n\nIMPORTANT: This is a database update task. After you determine "
    "the correct stage, you MUST apply it by issuing a SQL UPDATE "
    "statement on the opportunity table:\n"
    "    UPDATE opportunity SET stagename='<correct_stage>' "
    "WHERE id='{opp_id}'\n"
    "Your task is not complete until the database row for opportunity "
    "'{opp_id}' has its stagename updated to the correct value. Verify "
    "the update succeeded by re-reading the row."
)

# Salesforce Opportunity IDs are 18-char alphanumeric starting with '006'.
# Used as a fallback to extract the opp id from task text when metadata
# doesn't provide it explicitly.
_OPP_ID_PATTERN = re.compile(r"\b(006[A-Za-z0-9]{15})\b")


def _extract_opp_id(task: Dict[str, Any]) -> Optional[str]:
    """Best-effort opportunity-id extraction from a wrong_stage task.

    Order of attempts:
      1. metadata['required'] (Salesforce-formatted context strings often
         include the row id)
      2. query text (the user's prompt typically names the opportunity)
    """
    metadata = task.get("metadata") or {}
    required = metadata.get("required", "")
    if isinstance(required, str):
        m = _OPP_ID_PATTERN.search(required)
        if m:
            return m.group(1)
    query = task.get("query") or ""
    m = _OPP_ID_PATTERN.search(query)
    if m:
        return m.group(1)
    return None


def derive_update_variants(
    tasks: List[Dict[str, Any]],
    connector,
    *,
    only_changed: bool = True,
    skip_none_answer: bool = True,
    verbose: bool = True,
) -> List[Dict[str, Any]]:
    """Derive wrong_stage_rectification_update task instances from the
    original wrong_stage_rectification entries.

    Args:
        tasks: Iterable of task dicts (typically TASKS_B2B or a filtered
            subset). Only entries with task == 'wrong_stage_rectification'
            are considered; others are silently ignored.
        connector: Any connector exposing run_query(sql) -> (rows, status).
            Used to look up each opportunity's current stagename.
        only_changed: If True (default), skip instances where the current
            stagename already equals the ground-truth answer. For these,
            no UPDATE would be required, making the reward ambiguous
            (correct behavior could be "no UPDATE" or "redundant UPDATE
            to same value"). Skipping them keeps reward semantics clean.
        skip_none_answer: If True (default), skip instances where the
            ground-truth answer is None or ['None'] (meaning the original
            task expected the agent to say "no change needed").
        verbose: If True, print a summary line listing how many tasks
            were filtered for each reason.

    Returns:
        List of derived task dicts. Each derived task:
          - task             = "wrong_stage_rectification_update"
          - reward_metric    = "db_state_match"
          - query            = original query + UPDATE instruction appendix
          - metadata         = original metadata + {"opp_id": <extracted id>}
          - All other fields (idx, answer, persona, etc.) carry over from
            the original.
    """
    derived = []
    skipped_wrong_task = 0
    skipped_none = 0
    skipped_no_opp_id = 0
    skipped_no_change = 0
    skipped_read_error = 0

    for task in tasks:
        if task.get("task") != "wrong_stage_rectification":
            skipped_wrong_task += 1
            continue

        gt = task.get("answer") or []
        gt_first = gt[0] if gt else None

        if skip_none_answer and (gt_first is None or gt_first == "None"):
            skipped_none += 1
            continue

        opp_id = _extract_opp_id(task)
        if opp_id is None:
            skipped_no_opp_id += 1
            continue

        if only_changed:
            try:
                rows, status = connector.run_query(
                    f"SELECT stagename FROM opportunity WHERE id = '{opp_id}'"
                )
                if status != 1 or not rows:
                    skipped_read_error += 1
                    continue
                current_stage = rows[0].get("stagename")
                if current_stage == gt_first:
                    skipped_no_change += 1
                    continue
            except Exception:
                skipped_read_error += 1
                continue

        new_task = dict(task)
        new_task["task"] = WRONG_STAGE_RECTIFICATION_UPDATE
        new_task["reward_metric"] = "db_state_match"
        new_task["query"] = (task.get("query") or "") + \
            _UPDATE_VARIANT_QUERY_APPEND.format(opp_id=opp_id)
        new_metadata = dict(task.get("metadata") or {})
        new_metadata["opp_id"] = opp_id
        new_task["metadata"] = new_metadata
        derived.append(new_task)

    if verbose:
        total_in = sum([
            len(derived), skipped_wrong_task, skipped_none,
            skipped_no_opp_id, skipped_no_change, skipped_read_error,
        ])
        print(f"derive_update_variants: {len(derived)} derived from {total_in} input tasks")
        if skipped_none:
            print(f"  skipped {skipped_none} (gt_answer is None/'None')")
        if skipped_no_opp_id:
            print(f"  skipped {skipped_no_opp_id} (no opportunity id found)")
        if skipped_no_change:
            print(f"  skipped {skipped_no_change} (current stage already matches gt; no UPDATE needed)")
        if skipped_read_error:
            print(f"  skipped {skipped_read_error} (couldn't read current stage from DB)")
        if skipped_wrong_task:
            print(f"  ignored {skipped_wrong_task} (different task category)")

    return derived
