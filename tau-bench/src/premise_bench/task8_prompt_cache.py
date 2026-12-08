"""
A prompt cache for task 8's reasoning calls, in front of the model: a call
whose whole prompt was answered before in this process gets that answer at
once, without a model call; any other call goes to the model and its answer
is kept. The prompt is what the model is sent: the stage, the chat messages
(task8_common.prompt_messages: the stage's rules and the inputs the view
lets it see) and the reasoning version (the backend, and with a model its
name, settings and prompts). Answers are kept whether or not the
transaction they were asked in commits.

This module imports neither DBOS nor a method module; task8_long_cache uses
it in its long transaction, with the calls on dory-facts' facts.
"""

from __future__ import annotations

import copy
import hashlib
import json
import threading
from collections import Counter
from typing import Any, Callable

from premise_bench import task8_common as common


def prompt_key(stage: str, inputs: list[list[Any]]) -> str:
    """The digest of what the model is sent for this call."""

    prompt = {
        "version": common.reasoning_version(),
        "stage": stage,
        "messages": common.prompt_messages(stage, inputs),
    }
    return hashlib.sha256(
        json.dumps(prompt, sort_keys=True, separators=(",", ":"), default=str).encode()
    ).hexdigest()


class PromptCache:
    """The parsed answers by prompt, and each request's hits and misses by stage."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._answers: dict[str, dict[str, Any]] = {}
        self._counts: Counter[tuple[str, str, str]] = Counter()

    def clear(self) -> None:
        with self._lock:
            self._answers.clear()
            self._counts.clear()

    def __len__(self) -> int:
        with self._lock:
            return len(self._answers)

    def reason(
        self,
        request_id: str,
        stage: str,
        inputs: list[list[Any]],
        call: Callable[[str, list[list[Any]]], dict[str, Any]],
    ) -> dict[str, Any]:
        """
        The answer to this prompt: the kept one (a hit, traced as
        prompt_cache_hit), else call(stage, inputs) (a miss, which counts
        as a reasoning call where call counts it), kept for the next time.
        """

        key = prompt_key(stage, inputs)
        with self._lock:
            kept = self._answers.get(key)
            self._counts[(request_id, stage, "misses" if kept is None else "hits")] += 1
        if kept is not None:
            common.trace("prompt_cache_hit", stage=stage)
            return copy.deepcopy(kept)
        answer = call(stage, inputs)
        with self._lock:
            self._answers.setdefault(key, copy.deepcopy(answer))
        return answer

    def counts(self, request_id: str) -> dict[str, dict[str, int]]:
        """The request's hits and misses, each by stage (every stage listed)."""

        with self._lock:
            return {
                kind: {stage: self._counts[(request_id, stage, kind)] for stage in common.STAGES}
                for kind in ("hits", "misses")
            }
